"""Background routine scheduler in `kadan-runner` with catch-up, idle-guard, and anti-overlap rules."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING
from uuid import UUID

from ..api.config import ServiceError
from ..api.pydantic_models.agent_runs import AgentRun
from ..api.pydantic_models.routines import (
    AgentRoutine,
    AgentRoutineUpdate,
    RoutineTriggerInput,
)
from ..api.pydantic_models.work import WorkRun, WorkThread
from ..api.routine_schedules import (
    compute_next_run_at,
    format_lateness_trigger_reason,
    recurring_grace_window,
)
from .image_jobs import has_active_image_jobs

if TYPE_CHECKING:
    from ..api.services import LocalServices

logger = logging.getLogger(__name__)
SCHEDULER_POLL_SECONDS = 5.0
RECURRING_KINDS = frozenset({"recurring_fixed", "recurring_fuzzy"})
ACTIVE_WORK_STATUSES = frozenset({"queued", "preparing", "running", "waiting"})


class RoutineScheduler:
    """Evaluates due durable routines for runner-owned agents and triggers runs."""

    def __init__(
        self,
        services: LocalServices,
        *,
        runner_id: str,
        worker_id: UUID,
        poll_seconds: float = SCHEDULER_POLL_SECONDS,
        on_triggered: Callable[[], None] | None = None,
    ):
        self.services = services
        self.runner_id = runner_id
        self.worker_id = worker_id
        self.poll_seconds = poll_seconds
        self.on_triggered = on_triggered
        self.wakeup = asyncio.Event()
        self._task: asyncio.Task[None] | None = None
        self._stopping = False

    def start(self) -> None:
        if self._task is None:
            self._stopping = False
            self._task = asyncio.create_task(self.run(), name="kadan-routine-scheduler")

    async def close(self) -> None:
        self._stopping = True
        self.wakeup.set()
        if self._task is not None:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
            self._task = None

    async def run(self) -> None:
        while not self._stopping:
            self.wakeup.clear()
            try:
                await self.tick()
            except asyncio.CancelledError:
                raise
            except ServiceError as error:
                if error.status in {404, 409}:
                    logger.debug("Routine scheduler skipped tick: %s", error)
                else:
                    logger.warning("Routine scheduler tick failed: %s", error)
            except Exception:
                logger.exception("Unexpected error in routine scheduler tick")
            try:
                await asyncio.wait_for(self.wakeup.wait(), timeout=self.poll_seconds)
            except TimeoutError:
                pass

    async def _is_agent_busy(
        self,
        agent_key: str,
        *,
        chat_runs_cache: list[AgentRun] | None,
        work_runs_cache: list[WorkRun] | None,
        work_threads_cache: dict[UUID, WorkThread | None],
        active_image_jobs_cache: bool | None = None,
    ) -> tuple[bool, list[AgentRun] | None, list[WorkRun] | None, bool | None]:
        """Return whether the agent has active/queued chat, image, routine, or Work activity."""
        if active_image_jobs_cache is None:
            active_image_jobs_cache = await has_active_image_jobs(self.services)
        if active_image_jobs_cache:
            return True, chat_runs_cache, work_runs_cache, active_image_jobs_cache

        if chat_runs_cache is None:
            raw_chat = await self.services.json_request(
                "Tsuchi", "GET", "/api/agent-runs"
            )
            chat_runs_cache = [AgentRun.model_validate(item) for item in raw_chat]

        if any(
            run.agent_key == agent_key and run.status in {"queued", "running"}
            for run in chat_runs_cache
        ):
            return True, chat_runs_cache, work_runs_cache, active_image_jobs_cache

        running_page = await self.services.routines.list_routine_runs(
            agent_key, bucket="running", limit=1
        )
        if running_page.total > 0 or running_page.items:
            return True, chat_runs_cache, work_runs_cache, active_image_jobs_cache

        if work_runs_cache is None:
            try:
                raw_work = await self.services.json_request(
                    "Tsuchi", "GET", "/api/work/runs", params={"active_only": "true"}
                )
                work_runs_cache = [WorkRun.model_validate(item) for item in raw_work]
            except ServiceError as error:
                if error.status == 404:
                    work_runs_cache = []
                else:
                    raise

        for work_run in work_runs_cache:
            if work_run.status not in ACTIVE_WORK_STATUSES:
                continue
            if work_run.thread_id not in work_threads_cache:
                try:
                    raw_thread = await self.services.json_request(
                        "Tsuchi", "GET", f"/api/work/threads/{work_run.thread_id}"
                    )
                    work_threads_cache[work_run.thread_id] = WorkThread.model_validate(
                        raw_thread
                    )
                except ServiceError:
                    work_threads_cache[work_run.thread_id] = None
            thread = work_threads_cache[work_run.thread_id]
            # User-launched Work threads (origin_agent_key is None) or threads owned
            # by this agent both count as active Work for the idle guard.
            if thread is None or thread.origin_agent_key in {None, agent_key}:
                return True, chat_runs_cache, work_runs_cache, active_image_jobs_cache

        return False, chat_runs_cache, work_runs_cache, active_image_jobs_cache

    async def _advance_skipped_recurring(
        self, routine: AgentRoutine, *, now: datetime
    ) -> AgentRoutine | None:
        next_time = compute_next_run_at(
            routine.schedule,
            now=now,
            previous_scheduled_for=routine.next_run_at,
        )
        try:
            return await self.services.routines.update_routine(
                routine.agent_key,
                routine.id,
                AgentRoutineUpdate(
                    title=routine.title,
                    instructions=routine.instructions,
                    schedule=routine.schedule,
                    only_when_idle=routine.only_when_idle,
                    next_run_at=next_time,
                    expected_version=routine.version,
                ),
            )
        except ServiceError as error:
            if error.status in {404, 409}:
                logger.debug(
                    "Skipped advancing routine=%s after concurrent change: %s",
                    routine.id,
                    error,
                )
                return None
            raise

    async def tick(self, *, now: datetime | None = None) -> int:
        """Check due routines once and trigger eligible runs. Returns count triggered."""
        explicit_now = now is not None
        current = (now or datetime.now(UTC)).astimezone(UTC)
        due_routines = await self.services.routines.list_runner_due_routines(
            self.runner_id, due_before=current
        )
        if not due_routines:
            return 0

        triggered_count = 0
        busy_by_agent: dict[str, bool] = {}
        chat_runs_cache: list[AgentRun] | None = None
        work_runs_cache: list[WorkRun] | None = None
        work_threads_cache: dict[UUID, WorkThread | None] = {}
        active_image_jobs_cache: bool | None = None

        for routine in due_routines:
            lateness = max(timedelta(0), current - routine.next_run_at.astimezone(UTC))
            is_recurring = routine.schedule.kind in RECURRING_KINDS

            # 1. Missed-run catch-up policy (sleep / closed app / offline):
            #    - One-time routines always catch up once immediately with lateness context.
            #    - Recurring routines catch up at most once within their grace window,
            #      otherwise skip cleanly straight to the next future fire time.
            if is_recurring:
                grace = recurring_grace_window(routine.schedule)
                if lateness > grace:
                    logger.info(
                        "Skipping stale recurring routine=%s agent=%s lateness=%ss grace=%ss",
                        routine.id,
                        routine.agent_key,
                        int(lateness.total_seconds()),
                        int(grace.total_seconds()),
                    )
                    await self._advance_skipped_recurring(routine, now=current)
                    continue

            # 2. Optional idle guard: never stack or run while the agent has active work.
            if routine.only_when_idle:
                if routine.agent_key not in busy_by_agent:
                    (
                        busy,
                        chat_runs_cache,
                        work_runs_cache,
                        active_image_jobs_cache,
                    ) = await self._is_agent_busy(
                        routine.agent_key,
                        chat_runs_cache=chat_runs_cache,
                        work_runs_cache=work_runs_cache,
                        work_threads_cache=work_threads_cache,
                        active_image_jobs_cache=active_image_jobs_cache,
                    )
                    busy_by_agent[routine.agent_key] = busy
                if busy_by_agent[routine.agent_key]:
                    logger.info(
                        "Skipping only_when_idle routine=%s agent=%s because agent is busy",
                        routine.id,
                        routine.agent_key,
                    )
                    if is_recurring:
                        await self._advance_skipped_recurring(routine, now=current)
                    continue

            trigger_reason = format_lateness_trigger_reason(lateness)
            scheduled_for = routine.next_run_at.astimezone(UTC)
            next_time = (
                compute_next_run_at(
                    routine.schedule,
                    now=current,
                    previous_scheduled_for=scheduled_for,
                )
                if is_recurring
                else None
            )
            trigger_payload = RoutineTriggerInput(
                idempotency_key=f"routine:{routine.id}:{scheduled_for.isoformat()}",
                trigger_reason=trigger_reason,
                scheduled_for=scheduled_for,
                next_run_at=next_time,
                expected_version=routine.version,
                advance_on_skip=True,
                only_if_due=not explicit_now,
            )
            try:
                result = await self.services.routines.trigger_routine(
                    routine.agent_key, routine.id, trigger_payload
                )
            except ServiceError as error:
                if error.status in {404, 409}:
                    logger.debug(
                        "Routine trigger skipped after concurrent change routine=%s: %s",
                        routine.id,
                        error,
                    )
                    continue
                raise

            if result.triggered:
                triggered_count += 1
                # Another only_when_idle routine for the same agent in this same tick
                # should see the newly queued routine run as busy.
                busy_by_agent[routine.agent_key] = True
                if self.on_triggered is not None:
                    self.on_triggered()
            else:
                logger.debug(
                    "Routine trigger skipped routine=%s reason=%s",
                    routine.id,
                    result.skipped_reason,
                )

        return triggered_count
