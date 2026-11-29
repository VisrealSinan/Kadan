"""Routine management, Settled audit, and primary-chat bridge tools."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any, Protocol
from uuid import UUID, uuid5

from pydantic import Field, JsonValue, TypeAdapter, ValidationError

from ...api.config import ServiceError
from ...api.pydantic_models.routines import (
    AgentRoutine,
    AgentRoutineInput,
    AgentRoutineUpdate,
    OnceExactSchedule,
    RecurringFixedSchedule,
    RecurringFuzzySchedule,
    RoutineCallEntry,
    RoutineMessageEntry,
    RoutineObservationEntry,
    RoutineResultEntry,
    RoutineRun,
    RoutineRunBucket,
    RoutineRunSource,
    RoutineRunStatus,
    RoutineSchedule,
)
from ...api.routine_schedules import (
    auto_routine_title,
    format_next_run_local,
    format_schedule_summary,
    local_timezone_name,
)
from ..conversation_history import ReadHistoryArguments, SearchHistoryArguments
from .base import Arguments, conversation_tool

_SCHEDULE_ADAPTER: TypeAdapter[RoutineSchedule] = TypeAdapter(RoutineSchedule)


class ListRoutinesArguments(Arguments):
    query: str = Field(default="", max_length=200)


class CreateRoutineArguments(Arguments):
    instructions: str = Field(min_length=1, max_length=32000, pattern=r"\S")
    schedule: dict[str, JsonValue] = Field(
        description=(
            "Schedule object with 'kind': "
            "'once_exact' ({local_datetime, timezone?}), "
            "'once_timer' ({duration_seconds}), "
            "'recurring_fixed' ({cadence, interval_minutes|time_of_day, weekdays?, day_of_month?, timezone?}), "
            "or 'recurring_fuzzy' (same + jitter_minutes?, default 10)."
        )
    )
    title: str | None = Field(default=None, max_length=200)
    only_when_idle: bool = Field(default=False, strict=True)


class UpdateRoutineArguments(Arguments):
    routine_id: UUID
    title: str | None = Field(default=None, max_length=200)
    instructions: str | None = Field(default=None, max_length=32000)
    schedule: dict[str, JsonValue] | None = Field(default=None)
    only_when_idle: bool | None = Field(default=None, strict=True)
    expected_version: int | None = Field(default=None, ge=1, strict=True)


class CancelRoutineArguments(Arguments):
    routine_id: UUID
    expected_version: int | None = Field(default=None, ge=1, strict=True)


class ListRoutineRunsArguments(Arguments):
    bucket: RoutineRunBucket | None = Field(default=None)
    routine_id: UUID | None = Field(default=None)
    status: RoutineRunStatus | None = Field(default=None)
    source: RoutineRunSource | None = Field(default=None)
    query: str = Field(default="", max_length=200)
    limit: int = Field(default=20, ge=1, le=50)
    cursor: str | None = Field(default=None, max_length=512)


class ReadRoutineRunArguments(Arguments):
    run_id: UUID
    max_entries: int = Field(default=60, ge=1, le=200)


class SendToPrimaryChatArguments(Arguments):
    content: str = Field(
        min_length=1,
        max_length=16000,
        pattern=r"\S",
        description="Message to post in the user's primary chat.",
    )
    attachment_ids: list[UUID] = Field(default_factory=list, max_length=10)
    end_run: bool = Field(default=False, strict=True)


class ReadPrimaryChatRecentArguments(Arguments):
    limit: int = Field(default=15, ge=1, le=50)
    max_characters: int = Field(default=8000, ge=1, le=16000)


class RoutineBridgeConversation(Protocol):
    async def send_to_primary_chat(self, args: SendToPrimaryChatArguments) -> dict: ...

    async def read_primary_chat_recent(
        self, args: ReadPrimaryChatRecentArguments
    ) -> dict: ...

    async def primary_chat_history(
        self, args: ReadHistoryArguments | SearchHistoryArguments
    ) -> dict: ...


def _is_lease_lost(error: ServiceError) -> bool:
    return error.status == 409 and error.code == "lease_lost"


def _schedule_timezone(schedule: RoutineSchedule) -> str | None:
    return getattr(schedule, "timezone", None)


def _format_routine_item(
    routine: AgentRoutine, *, now: datetime | None = None
) -> dict[str, Any]:
    reference = (now or datetime.now(UTC)).astimezone(UTC)
    tz_name = _schedule_timezone(routine.schedule)
    horizon = reference + timedelta(hours=24)
    return {
        "id": str(routine.id),
        "title": routine.title,
        "instructions": routine.instructions,
        "schedule": routine.schedule.model_dump(mode="json", exclude_none=True),
        "schedule_summary": format_schedule_summary(routine.schedule),
        "only_when_idle": routine.only_when_idle,
        "next_run_at": routine.next_run_at.isoformat(),
        "next_run_local": format_next_run_local(routine.next_run_at, tz_name),
        "last_run_at": routine.last_run_at.isoformat() if routine.last_run_at else None,
        "group": "upcoming" if routine.next_run_at <= horizon else "later",
        "version": routine.version,
    }


def _format_run_summary(run: RoutineRun) -> dict[str, Any]:
    return {
        "id": str(run.id),
        "source": run.source,
        "routine_id": str(run.routine_id) if run.routine_id else None,
        "title": run.routine_title_snapshot,
        "trigger_reason": run.trigger_reason,
        "status": run.status,
        "scheduled_for": run.scheduled_for.isoformat() if run.scheduled_for else None,
        "started_at": run.started_at.isoformat() if run.started_at else None,
        "finished_at": run.finished_at.isoformat() if run.finished_at else None,
        "posted_to_primary_chat": run.posted_to_primary_chat,
        "primary_chat_message_ids": [str(mid) for mid in run.primary_chat_message_ids],
        "error": run.error,
        "transcript_entries": len(run.transcript),
        "pending_events": sum(1 for ev in run.events if ev.consumed_at is None),
    }


def _format_transcript_entry(entry: Any) -> dict[str, Any]:
    if isinstance(entry, RoutineMessageEntry):
        return {
            "role": entry.role,
            "content": entry.content[:4000],
            "attachment_ids": [str(aid) for aid in entry.attachment_ids],
            "created_at": entry.created_at.isoformat(),
        }
    if isinstance(entry, RoutineCallEntry):
        return {
            "role": "call",
            "call_id": entry.call_id,
            "tool": entry.command.tool,
            "arguments": entry.command.arguments,
            "created_at": entry.created_at.isoformat(),
        }
    if isinstance(entry, RoutineResultEntry):
        return {
            "role": "result",
            "call_id": entry.call_id,
            "data": entry.data,
            "created_at": entry.created_at.isoformat(),
        }
    if isinstance(entry, RoutineObservationEntry):
        return {
            "role": entry.role,
            "name": entry.name,
            "data": entry.data,
            "created_at": entry.created_at.isoformat(),
        }
    return {"role": "unknown"}


def _parse_schedule_dict(
    raw: dict[str, JsonValue],
    *,
    existing: RoutineSchedule | None = None,
) -> RoutineSchedule:
    data: dict[str, Any] = dict(raw)
    kind = data.get("kind") or (existing.kind if existing is not None else None)
    if kind is None:
        raise ValueError(
            "schedule.kind is required (once_exact, once_timer, recurring_fixed, or recurring_fuzzy)."
        )
    if not isinstance(kind, str):
        raise TypeError("schedule.kind must be a string.")
    data["kind"] = kind

    if kind == "once_exact":
        if not data.get("timezone"):
            existing_tz = (
                existing.timezone if isinstance(existing, OnceExactSchedule) else None
            )
            data["timezone"] = existing_tz or local_timezone_name()
        return _SCHEDULE_ADAPTER.validate_python(data)

    if kind == "once_timer":
        return _SCHEDULE_ADAPTER.validate_python(data)

    if kind in {"recurring_fixed", "recurring_fuzzy"}:
        existing_rec = (
            existing
            if isinstance(existing, (RecurringFixedSchedule, RecurringFuzzySchedule))
            else None
        )
        cadence = data.get("cadence") or (
            existing_rec.cadence if existing_rec is not None else None
        )
        if cadence is not None:
            data["cadence"] = cadence
        if cadence == "interval":
            data.pop("timezone", None)
        elif not data.get("timezone"):
            existing_tz = existing_rec.timezone if existing_rec is not None else None
            data["timezone"] = existing_tz or local_timezone_name()
        if kind == "recurring_fuzzy" and "jitter_minutes" not in data:
            data["jitter_minutes"] = (
                existing.jitter_minutes
                if isinstance(existing, RecurringFuzzySchedule)
                else 10
            )
        return _SCHEDULE_ADAPTER.validate_python(data)

    raise ValueError(f"Unsupported schedule kind: {kind}")


def _wake_scheduler(services: Any) -> None:
    scheduler = getattr(services, "routine_scheduler", None)
    if scheduler is not None and hasattr(scheduler, "wakeup"):
        scheduler.wakeup.set()


# ── Shared Routine & Audit Tools (Primary Chat + Routine Runs) ───────────────


@conversation_tool
async def list_routines(args: ListRoutinesArguments, conversation) -> dict:
    """List scheduled routines (upcoming and later) with schedules and next run times."""
    routines_client = getattr(conversation.runs.services, "routines", None)
    if routines_client is None:
        return {"tool": "list_routines", "error": "Routines are unavailable."}
    try:
        items = await routines_client.list_routines(
            conversation.run.agent_key, q=args.query
        )
    except ServiceError as error:
        if _is_lease_lost(error):
            raise
        return {"tool": "list_routines", "error": str(error)}
    now = datetime.now(UTC)
    formatted = [_format_routine_item(item, now=now) for item in items]
    return {
        "tool": "list_routines",
        "timezone": local_timezone_name(),
        "upcoming": [item for item in formatted if item["group"] == "upcoming"],
        "later": [item for item in formatted if item["group"] == "later"],
        "routines": formatted,
    }


@conversation_tool
async def create_routine(args: CreateRoutineArguments, conversation) -> dict:
    """Create a reminder, timer, or recurring routine. Timezone defaults to host local; title auto-generates if omitted."""
    routines_client = getattr(conversation.runs.services, "routines", None)
    if routines_client is None:
        return {"tool": "create_routine", "error": "Routines are unavailable."}
    await conversation.runs.owned(conversation.run)
    try:
        schedule = _parse_schedule_dict(args.schedule)
        title = (args.title or "").strip() or auto_routine_title(args.instructions)
        routine_id = uuid5(conversation.action_id, "routine")
        payload = AgentRoutineInput(
            id=routine_id,
            title=title,
            instructions=args.instructions,
            schedule=schedule,
            only_when_idle=args.only_when_idle,
        )
    except (ValidationError, ValueError, TypeError) as error:
        return {"tool": "create_routine", "error": str(error)}

    try:
        created = await routines_client.create_routine(
            conversation.run.agent_key, payload
        )
    except ServiceError as error:
        if _is_lease_lost(error):
            raise
        if error.status == 409:
            try:
                created = await routines_client.get_routine(
                    conversation.run.agent_key, routine_id
                )
            except ServiceError:
                return {"tool": "create_routine", "error": str(error)}
        else:
            return {"tool": "create_routine", "error": str(error)}
    _wake_scheduler(conversation.runs.services)
    return {
        "tool": "create_routine",
        "created": True,
        "routine": _format_routine_item(created),
    }


@conversation_tool
async def update_routine(args: UpdateRoutineArguments, conversation) -> dict:
    """Edit a routine's title, instructions, schedule, or only_when_idle flag."""
    routines_client = getattr(conversation.runs.services, "routines", None)
    if routines_client is None:
        return {"tool": "update_routine", "error": "Routines are unavailable."}
    await conversation.runs.owned(conversation.run)
    try:
        current = await routines_client.get_routine(
            conversation.run.agent_key, args.routine_id
        )
        next_schedule = (
            _parse_schedule_dict(args.schedule, existing=current.schedule)
            if args.schedule is not None
            else current.schedule
        )
        title = (
            args.title.strip()
            if args.title is not None and args.title.strip()
            else current.title
        )
        instructions = (
            args.instructions
            if args.instructions is not None and args.instructions.strip()
            else current.instructions
        )
        only_when_idle = (
            args.only_when_idle
            if args.only_when_idle is not None
            else current.only_when_idle
        )
        expected_version = (
            args.expected_version
            if args.expected_version is not None
            else current.version
        )
        payload = AgentRoutineUpdate(
            title=title,
            instructions=instructions,
            schedule=next_schedule,
            only_when_idle=only_when_idle,
            expected_version=expected_version,
        )
        updated = await routines_client.update_routine(
            conversation.run.agent_key, args.routine_id, payload
        )
    except (ValidationError, ValueError, TypeError) as error:
        return {"tool": "update_routine", "error": str(error)}
    except ServiceError as error:
        if _is_lease_lost(error):
            raise
        return {"tool": "update_routine", "error": str(error)}
    _wake_scheduler(conversation.runs.services)
    return {
        "tool": "update_routine",
        "updated": True,
        "routine": _format_routine_item(updated),
    }


@conversation_tool
async def cancel_routine(args: CancelRoutineArguments, conversation) -> dict:
    """Cancel and delete a routine (no paused state; Settled run history stays intact)."""
    routines_client = getattr(conversation.runs.services, "routines", None)
    if routines_client is None:
        return {"tool": "cancel_routine", "error": "Routines are unavailable."}
    await conversation.runs.owned(conversation.run)
    try:
        await routines_client.delete_routine(
            conversation.run.agent_key,
            args.routine_id,
            expected_version=args.expected_version,
        )
    except ServiceError as error:
        if _is_lease_lost(error):
            raise
        if error.status == 404 and getattr(conversation, "replayed", False):
            return {
                "tool": "cancel_routine",
                "routine_id": str(args.routine_id),
                "cancelled": True,
            }
        return {"tool": "cancel_routine", "error": str(error)}
    return {
        "tool": "cancel_routine",
        "routine_id": str(args.routine_id),
        "cancelled": True,
    }


@conversation_tool
async def list_routine_runs(args: ListRoutineRunsArguments, conversation) -> dict:
    """List Running or Settled routine runs to inspect prior work or failures."""
    routines_client = getattr(conversation.runs.services, "routines", None)
    if routines_client is None:
        return {"tool": "list_routine_runs", "error": "Routines are unavailable."}
    try:
        page = await routines_client.list_routine_runs(
            conversation.run.agent_key,
            bucket=args.bucket,
            routine_id=args.routine_id,
            status=args.status,
            source=args.source,
            q=args.query,
            limit=args.limit,
            cursor=args.cursor,
        )
    except ServiceError as error:
        if _is_lease_lost(error):
            raise
        return {"tool": "list_routine_runs", "error": str(error)}
    return {
        "tool": "list_routine_runs",
        "runs": [_format_run_summary(item) for item in page.items],
        "total": page.total,
        "has_more": page.has_more,
        "next_cursor": page.next_cursor,
        "unread_failed_count": page.unread_failed_count,
    }


@conversation_tool
async def read_routine_run(args: ReadRoutineRunArguments, conversation) -> dict:
    """Read a routine run's full audit transcript, events, and error details."""
    routines_client = getattr(conversation.runs.services, "routines", None)
    if routines_client is None:
        return {"tool": "read_routine_run", "error": "Routines are unavailable."}
    try:
        run = await routines_client.get_routine_run(
            conversation.run.agent_key, args.run_id
        )
    except ServiceError as error:
        if _is_lease_lost(error):
            raise
        return {"tool": "read_routine_run", "error": str(error)}
    entries = run.transcript[-args.max_entries :]
    return {
        "tool": "read_routine_run",
        "run": {
            **_format_run_summary(run),
            "instructions_snapshot": run.instructions_snapshot,
            "events": [
                {
                    "id": str(ev.id),
                    "kind": ev.kind,
                    "content": ev.content[:2000],
                    "created_at": ev.created_at.isoformat(),
                    "consumed_at": ev.consumed_at.isoformat()
                    if ev.consumed_at
                    else None,
                }
                for ev in run.events
            ],
        },
        "transcript": [_format_transcript_entry(item) for item in entries],
        "transcript_truncated": len(run.transcript) > len(entries),
    }


# ── Routine-Run-Only Primary-Chat Bridge Tools ───────────────────────────────


@conversation_tool
async def send_to_primary_chat(
    args: SendToPrimaryChatArguments, conversation: RoutineBridgeConversation
) -> dict:
    """Post a message directly into the user's primary persistent chat."""
    return await conversation.send_to_primary_chat(args)


@conversation_tool
async def read_primary_chat_recent(
    args: ReadPrimaryChatRecentArguments, conversation: RoutineBridgeConversation
) -> dict:
    """Read recent delivered messages from the user's primary persistent chat."""
    return await conversation.read_primary_chat_recent(args)


@conversation_tool
async def read_primary_chat_history(
    args: ReadHistoryArguments, conversation: RoutineBridgeConversation
) -> dict:
    """Read older delivered messages from the user's primary persistent chat."""
    return await conversation.primary_chat_history(args)


@conversation_tool
async def search_primary_chat_history(
    args: SearchHistoryArguments, conversation: RoutineBridgeConversation
) -> dict:
    """Search older delivered messages in the user's primary persistent chat."""
    return await conversation.primary_chat_history(args)


SHARED_TOOLS = [
    list_routines,
    create_routine,
    update_routine,
    cancel_routine,
    list_routine_runs,
    read_routine_run,
]

ROUTINE_ONLY_TOOLS = [
    send_to_primary_chat,
    read_primary_chat_recent,
    read_primary_chat_history,
    search_primary_chat_history,
]
