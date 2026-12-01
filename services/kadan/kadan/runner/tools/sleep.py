"""Primary-chat tools for deferring bedtime tonight or updating the sleep schedule."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from pydantic import Field, ValidationError

from ...api.config import ServiceError
from ...api.pydantic_models.dreaming import AgentDreamSettingsUpdate
from ...api.routine_schedules import validate_time_of_day, validate_timezone
from ...api.sleep_schedule import (
    MAX_DEFER_MINUTES,
    MIN_DEFER_MINUTES,
    compute_deferred_bedtime,
    format_local_clock,
)
from .base import Arguments, conversation_tool


class DeferBedtimeTonightArguments(Arguments):
    minutes: int | None = Field(
        default=None,
        ge=MIN_DEFER_MINUTES,
        le=MAX_DEFER_MINUTES,
        strict=True,
        description="Minutes to delay tonight's bedtime (5-240).",
    )
    until_local_time: str | None = Field(
        default=None,
        description="Optional local HH:MM time to stay awake until tonight.",
    )


class AdjustSleepScheduleArguments(Arguments):
    enabled: bool | None = Field(default=None, strict=True)
    sleep_time: str | None = Field(default=None, description="Local bedtime HH:MM.")
    wake_time: str | None = Field(default=None, description="Local wake time HH:MM.")
    timezone: str | None = Field(default=None, description="IANA timezone or ±HH:MM.")
    web_curiosity_enabled: bool | None = Field(default=None, strict=True)
    clear_deferral: bool = Field(default=False, strict=True)


@conversation_tool
async def defer_bedtime_tonight(
    args: DeferBedtimeTonightArguments,
    conversation: Any,
) -> dict[str, Any]:
    """Delay tonight's bedtime without changing the permanent sleep schedule."""
    services = conversation.runs.services
    agent_key = conversation.run.agent_key
    try:
        current = await services.dreaming.get_settings(agent_key)
        if not current.enabled:
            return {
                "updated": False,
                "message": "Sleep schedule is currently turned off, so there is no bedtime to delay tonight.",
            }
        now = datetime.now(UTC)
        deferred_until = compute_deferred_bedtime(
            current,
            minutes=args.minutes,
            until_local_time=args.until_local_time,
            now=now,
        )
        updated = await services.dreaming.update_settings(
            agent_key,
            AgentDreamSettingsUpdate(
                deferred_until=deferred_until,
                expected_version=current.version,
            ),
        )
    except (ServiceError, ValidationError, ValueError) as error:
        return {"updated": False, "error": str(error)}

    local_label = format_local_clock(deferred_until, updated.timezone)
    return {
        "updated": True,
        "deferred_until": deferred_until.isoformat(),
        "deferred_until_local": local_label,
        "regular_sleep_time": updated.sleep_time,
        "regular_wake_time": updated.wake_time,
        "message": (
            f"Extended bedtime for tonight only until {local_label}. "
            f"Your regular schedule ({updated.sleep_time} to {updated.wake_time}) is unchanged."
        ),
    }


@conversation_tool
async def adjust_sleep_schedule(
    args: AdjustSleepScheduleArguments,
    conversation: Any,
) -> dict[str, Any]:
    """Update the agent's regular nightly sleep and dreaming schedule in Settings."""
    services = conversation.runs.services
    agent_key = conversation.run.agent_key
    try:
        current = await services.dreaming.get_settings(agent_key)
        patch: dict[str, Any] = {"expected_version": current.version}
        if args.enabled is not None:
            patch["enabled"] = args.enabled
        if args.sleep_time is not None:
            patch["sleep_time"] = validate_time_of_day(args.sleep_time)
        if args.wake_time is not None:
            patch["wake_time"] = validate_time_of_day(args.wake_time)
        if args.timezone is not None:
            patch["timezone"] = validate_timezone(args.timezone)
        if args.web_curiosity_enabled is not None:
            patch["web_curiosity_enabled"] = args.web_curiosity_enabled
        if args.clear_deferral:
            patch["deferred_until"] = None
        if len(patch) == 1:
            return {
                "updated": False,
                "error": "Provide at least one sleep schedule setting to update.",
            }
        updated = await services.dreaming.update_settings(
            agent_key, AgentDreamSettingsUpdate(**patch)
        )
    except (ServiceError, ValidationError, ValueError) as error:
        return {"updated": False, "error": str(error)}

    return {
        "updated": True,
        "enabled": updated.enabled,
        "sleep_time": updated.sleep_time,
        "wake_time": updated.wake_time,
        "timezone": updated.timezone,
        "web_curiosity_enabled": updated.web_curiosity_enabled,
        "deferred_until": (
            updated.deferred_until.isoformat() if updated.deferred_until else None
        ),
        "version": updated.version,
    }


TOOLS = [defer_bedtime_tonight, adjust_sleep_schedule]
