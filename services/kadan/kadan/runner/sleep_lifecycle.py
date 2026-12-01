"""Sleep lifecycle manager: wind-down cues, queued overnight chat, offline skips, and wake-up."""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from pydantic import ValidationError

from ..api.config import ServiceError
from ..api.pydantic_models.agent_runs import AgentRun
from ..api.pydantic_models.dreaming import (
    AgentDreamRun,
    AgentDreamRunCreate,
    AgentDreamRunInterrupt,
    AgentDreamSettings,
    AgentDreamSettingsUpdate,
    SleepLifecycleState,
    SleepPhase,
)
from ..api.pydantic_models.pet_expression import PetExpressionName, PetExpressionState
from ..api.pydantic_models.resources import Message
from ..api.sleep_schedule import (
    DREAM_CUTOFF_LEAD_MINUTES,
    DROWSY_LEAD_MINUTES,
    detect_missed_sleep_window,
    evaluate_sleep_state,
    format_local_clock,
    is_morning_framed_message,
    was_created_during_sleep,
)

if TYPE_CHECKING:
    from ..api.services import LocalServices

logger = logging.getLogger(__name__)

SLEEP_EXPRESSION_TTL_SECONDS = 30.0
WAKE_EXPRESSION_TTL_SECONDS = 8.0


def build_drowsy_wind_down_cue(state: SleepLifecycleState) -> str | None:
    """Return a concise, natural wind-down cue during the pre-bedtime drowsy phase."""
    if state.phase != "drowsy" or state.next_bedtime_at is None:
        return None
    bedtime_label = format_local_clock(state.next_bedtime_at, state.timezone)
    minutes = state.minutes_until_bedtime
    time_hint = (
        f"in about {minutes} {'minute' if minutes == 1 else 'minutes'} (around {bedtime_label})"
        if minutes is not None
        else f"around {bedtime_label}"
    )
    return (
        "## Sleep wind-down context\n"
        f"Your scheduled bedtime is coming up {time_hint}. "
        "You are starting to feel a little sleepy and winding down for the night. "
        "When it fits naturally in your own voice, you may lightly mention heading to bed soon—"
        "keep it casual and brief, never robotic or repetitive. "
        "If the user asks you to stay up a bit longer tonight, call `defer_bedtime_tonight`; "
        "if they want to change your regular bedtime or wake time, call `adjust_sleep_schedule`."
    )


def build_wake_up_greeting_cue(
    queued_messages: Sequence[Message],
    *,
    woken_early: bool = False,
    wake_time_local: str | None = None,
) -> str:
    """Return natural wake-up framing for queued overnight primary-chat messages."""
    morning_framed = any(
        msg.role == "user" and is_morning_framed_message(msg.content)
        for msg in queued_messages
    )
    if morning_framed:
        return (
            "## Morning wake-up context\n"
            "The user left this message while you were sleeping and explicitly framed it for when you wake up. "
            "You just woke up and are reading it now—reply warmly and naturally in your own voice, "
            "and skip any apology since they intentionally left it for morning."
        )
    if woken_early:
        return (
            "## Early wake-up context\n"
            "You were asleep and the user just woke you up early to answer their message(s). "
            "Briefly and naturally acknowledge just waking up in your own voice (without sounding canned or robotic), "
            "then help them right away."
        )
    wake_hint = f" (around {wake_time_local})" if wake_time_local else ""
    return (
        "## Morning wake-up context\n"
        f"The user sent this while you were sleeping and you just woke up{wake_hint} to read it. "
        "Briefly acknowledge in your own natural voice that you were asleep and just woke up "
        "(for example, a casual 'oh sorry, just woke up' in your own style—never robotic), "
        "then answer their message."
    )


class SleepLifecycleManager:
    """Tracks per-agent sleep phases, offline skips, early wake, and pet sleep states."""

    def __init__(
        self,
        services: LocalServices,
        *,
        on_wake_early: Callable[[str], None] | None = None,
        drowsy_lead_minutes: int = DROWSY_LEAD_MINUTES,
        cutoff_lead_minutes: int = DREAM_CUTOFF_LEAD_MINUTES,
    ):
        self.services = services
        self.on_wake_early = on_wake_early
        self.drowsy_lead_minutes = drowsy_lead_minutes
        self.cutoff_lead_minutes = cutoff_lead_minutes
        self._last_phase: dict[str, SleepPhase] = {}
        self._last_expression_at: dict[str, datetime] = {}

    async def get_settings_safe(self, agent_key: str) -> AgentDreamSettings | None:
        dreaming = getattr(self.services, "dreaming", None)
        if dreaming is None or not hasattr(dreaming, "get_settings"):
            return None
        try:
            return await dreaming.get_settings(agent_key)
        except (ServiceError, ValidationError) as error:
            if isinstance(error, ServiceError) and error.status == 404:
                return None
            logger.debug(
                "Could not read dream settings for agent=%s: %s", agent_key, error
            )
            return None

    async def evaluate_agent_sleep(
        self, agent_key: str, *, now: datetime | None = None
    ) -> SleepLifecycleState:
        settings = await self.get_settings_safe(agent_key)
        if settings is None:
            return SleepLifecycleState(enabled=False, phase="awake")
        return evaluate_sleep_state(
            settings,
            now=now,
            drowsy_lead_minutes=self.drowsy_lead_minutes,
            cutoff_lead_minutes=self.cutoff_lead_minutes,
        )

    async def is_sleeping(self, agent_key: str, *, now: datetime | None = None) -> bool:
        state = await self.evaluate_agent_sleep(agent_key, now=now)
        return state.phase == "sleeping"

    async def should_hold_chat_run(
        self, run: AgentRun, *, now: datetime | None = None
    ) -> bool:
        """Return True when a queued primary-chat run should wait until wake-up."""
        if run.status != "queued":
            return False
        if run.trigger_message_id is None:
            return False
        if (
            run.trigger_event is not None
            and getattr(run.trigger_event, "kind", None) == "group_chat"
        ):
            return False
        return await self.is_sleeping(run.agent_key, now=now)

    async def record_missed_night_if_needed(
        self, agent_key: str, *, now: datetime | None = None
    ) -> AgentDreamRun | None:
        """Record a skipped ('computer_offline') Dream Journal entry for a missed night."""
        settings = await self.get_settings_safe(agent_key)
        if settings is None or not settings.enabled:
            return None
        dreaming = getattr(self.services, "dreaming", None)
        if dreaming is None:
            return None
        try:
            recent_page = await dreaming.list_runs(agent_key, limit=10)
        except (ServiceError, ValidationError) as error:
            logger.debug(
                "Could not check recent dream runs for %s: %s", agent_key, error
            )
            return None
        missed = detect_missed_sleep_window(settings, recent_page.items, now=now)
        if missed is None:
            return None
        window_start, window_end = missed
        try:
            return await dreaming.create_run(
                agent_key,
                AgentDreamRunCreate(
                    sleep_window_start=window_start,
                    sleep_window_end=window_end,
                    status="skipped",
                    current_stage=None,
                    skip_reason="computer_offline",
                    journal_summary=(
                        "Skipped overnight dreaming because the computer was offline "
                        "during the sleep window."
                    ),
                    journal_highlights={
                        "notices": [
                            "Computer was offline during the sleep window — skipped without daytime catch-up."
                        ]
                    },
                ),
            )
        except ServiceError as error:
            if error.status == 409:
                return None
            logger.warning(
                "Failed to record offline skipped dream run for %s: %s",
                agent_key,
                error,
            )
            return None

    async def wake_up_early(
        self, agent_key: str, *, now: datetime | None = None
    ) -> SleepLifecycleState:
        """Preempt active dreaming, mark awake for the rest of this window, and emit startled."""
        current = (now or datetime.now(UTC)).astimezone(UTC)
        settings = await self.get_settings_safe(agent_key)
        if settings is None:
            return SleepLifecycleState(enabled=False, phase="awake")
        state = evaluate_sleep_state(
            settings,
            now=current,
            drowsy_lead_minutes=self.drowsy_lead_minutes,
            cutoff_lead_minutes=self.cutoff_lead_minutes,
        )
        dreaming = self.services.dreaming
        if self.on_wake_early is not None:
            self.on_wake_early(agent_key)

        # Interrupt any active or paused dream run cleanly.
        try:
            for status_filter in ("running", "paused"):
                page = await dreaming.list_runs(
                    agent_key, status=status_filter, limit=5
                )
                for dream_run in page.items:
                    await dreaming.interrupt_run(
                        agent_key,
                        dream_run.id,
                        AgentDreamRunInterrupt(
                            reason="wake_early",
                            journal_summary=dream_run.journal_summary
                            or "Woke up early at your request.",
                        ),
                    )
        except ServiceError as error:
            logger.warning(
                "Could not interrupt active dream run for %s on early wake: %s",
                agent_key,
                error,
            )

        updated_settings = settings
        if state.phase == "sleeping" and state.sleep_window_end is not None:
            updated_settings = await dreaming.update_settings(
                agent_key,
                AgentDreamSettingsUpdate(
                    woken_early_until=state.sleep_window_end,
                    expected_version=settings.version,
                ),
            )
        self._last_phase[agent_key] = "awake"
        await self._publish_sleep_expression(
            agent_key,
            "startled",
            ttl_seconds=WAKE_EXPRESSION_TTL_SECONDS,
            now=current,
        )
        return evaluate_sleep_state(
            updated_settings,
            now=current,
            drowsy_lead_minutes=self.drowsy_lead_minutes,
            cutoff_lead_minutes=self.cutoff_lead_minutes,
        )

    async def build_turn_sleep_cue(
        self,
        agent_key: str,
        run: AgentRun,
        messages: Sequence[Message],
        *,
        now: datetime | None = None,
    ) -> str | None:
        """Return drowsy wind-down or wake-up greeting context for a primary-chat turn."""
        if (
            run.trigger_event is not None
            and getattr(run.trigger_event, "kind", None) == "group_chat"
        ):
            return None
        settings = await self.get_settings_safe(agent_key)
        if settings is None or not settings.enabled:
            return None
        current = (now or datetime.now(UTC)).astimezone(UTC)
        state = evaluate_sleep_state(
            settings,
            now=current,
            drowsy_lead_minutes=self.drowsy_lead_minutes,
            cutoff_lead_minutes=self.cutoff_lead_minutes,
        )
        if run.trigger_message_id is not None and was_created_during_sleep(
            settings, run.created_at, now=current
        ):
            queued = [
                msg
                for msg in messages
                if msg.role == "user"
                and (
                    msg.id == run.trigger_message_id
                    or was_created_during_sleep(settings, msg.created_at, now=current)
                )
            ]
            wake_label = (
                format_local_clock(state.sleep_window_end, state.timezone)
                if state.sleep_window_end is not None
                else format_local_clock(current, state.timezone)
            )
            return build_wake_up_greeting_cue(
                queued,
                woken_early=state.woken_early,
                wake_time_local=wake_label,
            )
        if state.phase == "drowsy":
            return build_drowsy_wind_down_cue(state)
        return None

    async def reconcile_agents(
        self,
        agent_keys: Sequence[str],
        *,
        active_chat_keys: set[str] | None = None,
        active_dreaming_keys: set[str] | None = None,
        now: datetime | None = None,
    ) -> None:
        """Check offline-missed nights and emit idle sleep/drowsy/wake pet states."""
        current = (now or datetime.now(UTC)).astimezone(UTC)
        busy_chat = active_chat_keys or set()
        busy_dreaming = active_dreaming_keys or set()
        for agent_key in agent_keys:
            await self.record_missed_night_if_needed(agent_key, now=current)
            state = await self.evaluate_agent_sleep(agent_key, now=current)
            prev_phase = self._last_phase.get(agent_key)
            self._last_phase[agent_key] = state.phase

            if prev_phase == "sleeping" and state.phase == "awake":
                wake_expr: PetExpressionName = (
                    "startled" if state.woken_early else "stretching"
                )
                await self._publish_sleep_expression(
                    agent_key,
                    wake_expr,
                    ttl_seconds=WAKE_EXPRESSION_TTL_SECONDS,
                    now=current,
                )
                continue

            if agent_key in busy_chat or agent_key in busy_dreaming:
                continue

            if state.phase in {"drowsy", "sleeping"}:
                last_sent = self._last_expression_at.get(agent_key)
                if (
                    prev_phase != state.phase
                    or last_sent is None
                    or (current - last_sent).total_seconds() >= 15.0
                ):
                    await self._publish_sleep_expression(
                        agent_key,
                        state.phase,
                        ttl_seconds=SLEEP_EXPRESSION_TTL_SECONDS,
                        now=current,
                    )

    async def _publish_sleep_expression(
        self,
        agent_key: str,
        state: PetExpressionName,
        *,
        ttl_seconds: float,
        now: datetime,
    ) -> None:
        routines = getattr(self.services, "routines", None)
        if routines is None or not hasattr(routines, "put_pet_expression"):
            return
        try:
            await routines.put_pet_expression(
                agent_key,
                PetExpressionState(
                    state=state,
                    intensity=1,
                    source="sleep",
                    set_at=now,
                    expires_at=now + timedelta(seconds=ttl_seconds),
                ),
            )
            self._last_expression_at[agent_key] = now
        except Exception:
            logger.debug(
                "Could not publish sleep pet expression %s for %s",
                state,
                agent_key,
                exc_info=True,
            )
