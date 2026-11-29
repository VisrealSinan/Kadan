"""Validation and next-fire computation for durable agent routine schedules."""

from __future__ import annotations

import calendar
import re
import secrets
from datetime import UTC, date, datetime, timedelta, timezone, tzinfo
from typing import TYPE_CHECKING, Protocol
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

if TYPE_CHECKING:
    from .models import RoutineSchedule

_FIXED_OFFSET_RE = re.compile(r"^([+-])(\d{2}):(\d{2})$")
_IANA_TZ_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_+-]*(?:/[A-Za-z0-9_+-]+)+$")
_TIME_OF_DAY_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
_LOCAL_DATETIME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2})?$")


class _RandIntSource(Protocol):
    def randint(self, a: int, b: int) -> int: ...


_SYSTEM_RNG = secrets.SystemRandom()


def iso_utc(value: datetime) -> str:
    """Format an aware datetime as fixed-width UTC ISO-8601 for exact SQLite ordering."""
    return value.astimezone(UTC).isoformat(timespec="microseconds")


def validate_timezone(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    if not stripped:
        raise ValueError("Timezone cannot be blank")
    if stripped in {"UTC", "Etc/UTC", "Z"}:
        return "UTC" if stripped == "Z" else stripped
    offset_match = _FIXED_OFFSET_RE.match(stripped)
    if offset_match:
        hours = int(offset_match.group(2))
        minutes = int(offset_match.group(3))
        if hours > 14 or minutes > 59 or (hours == 14 and minutes > 0):
            raise ValueError(f"Invalid timezone offset: {stripped}")
        return stripped
    try:
        ZoneInfo(stripped)
        return stripped
    except ZoneInfoNotFoundError:
        if available_timezones():
            raise ValueError(f"Unknown timezone: {stripped}") from None
        # Windows hosts without the optional tzdata package still accept valid
        # IANA area/location identifiers while rejecting arbitrary strings.
        if not _IANA_TZ_RE.match(stripped):
            raise ValueError(f"Unknown timezone: {stripped}") from None
        return stripped


def resolve_timezone(value: str | None) -> tzinfo:
    if value is None:
        return datetime.now().astimezone().tzinfo or UTC
    if value in {"UTC", "Etc/UTC", "Z"}:
        return UTC
    offset_match = _FIXED_OFFSET_RE.match(value)
    if offset_match:
        sign = 1 if offset_match.group(1) == "+" else -1
        hours = int(offset_match.group(2))
        minutes = int(offset_match.group(3))
        return timezone(sign * timedelta(hours=hours, minutes=minutes))
    try:
        return ZoneInfo(value)
    except ZoneInfoNotFoundError:
        return UTC


def validate_local_datetime(value: str) -> str:
    stripped = value.strip()
    if not _LOCAL_DATETIME_RE.match(stripped):
        raise ValueError(
            "local_datetime must be a local date and time in YYYY-MM-DDTHH:MM or YYYY-MM-DDTHH:MM:SS format"
        )
    normalized = stripped.replace(" ", "T")
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError as error:
        raise ValueError(f"Invalid local_datetime: {stripped}") from error
    if parsed.tzinfo is not None:
        raise ValueError("local_datetime must not include a timezone offset")
    return parsed.isoformat(timespec="seconds" if parsed.second else "minutes")


def validate_time_of_day(value: str) -> str:
    stripped = value.strip()
    if not _TIME_OF_DAY_RE.match(stripped):
        raise ValueError("time_of_day must use 24-hour HH:MM format")
    return stripped


def _local_wall_time(day: date, hour: int, minute: int, tz: tzinfo) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=tz)


def _next_recurring_base(
    schedule: RoutineSchedule,
    reference_utc: datetime,
) -> datetime:
    cadence = schedule.cadence
    if cadence == "interval":
        assert schedule.interval_minutes is not None
        return reference_utc + timedelta(minutes=schedule.interval_minutes)

    assert schedule.time_of_day is not None
    hour_str, minute_str = schedule.time_of_day.split(":")
    hour, minute = int(hour_str), int(minute_str)
    tz = resolve_timezone(schedule.timezone)
    local_ref = reference_utc.astimezone(tz)
    today = local_ref.date()

    if cadence == "daily":
        candidate = _local_wall_time(today, hour, minute, tz)
        if candidate.astimezone(UTC) <= reference_utc:
            candidate = _local_wall_time(today + timedelta(days=1), hour, minute, tz)
        return candidate.astimezone(UTC)

    if cadence == "weekdays":
        allowed = {0, 1, 2, 3, 4}
        for offset in range(8):
            day = today + timedelta(days=offset)
            if day.weekday() in allowed:
                candidate = _local_wall_time(day, hour, minute, tz)
                if candidate.astimezone(UTC) > reference_utc:
                    return candidate.astimezone(UTC)

    if cadence == "weekly":
        assert schedule.weekdays
        allowed = set(schedule.weekdays)
        for offset in range(15):
            day = today + timedelta(days=offset)
            if day.weekday() in allowed:
                candidate = _local_wall_time(day, hour, minute, tz)
                if candidate.astimezone(UTC) > reference_utc:
                    return candidate.astimezone(UTC)

    if cadence == "monthly":
        assert schedule.day_of_month is not None
        year, month = today.year, today.month
        for _ in range(14):
            last_day = calendar.monthrange(year, month)[1]
            target_day = date(year, month, min(schedule.day_of_month, last_day))
            candidate = _local_wall_time(target_day, hour, minute, tz)
            if candidate.astimezone(UTC) > reference_utc:
                return candidate.astimezone(UTC)
            if month == 12:
                year += 1
                month = 1
            else:
                month += 1

    raise ValueError(f"Unsupported recurring cadence: {cadence}")


def compute_next_run_at(
    schedule: RoutineSchedule,
    *,
    now: datetime | None = None,
    previous_scheduled_for: datetime | None = None,
    rng: _RandIntSource | None = None,
) -> datetime:
    """Compute the next UTC fire time for any supported routine schedule."""
    current = (now or datetime.now(UTC)).astimezone(UTC)
    if schedule.kind == "once_exact":
        naive = datetime.fromisoformat(schedule.local_datetime)
        tz = resolve_timezone(schedule.timezone)
        return naive.replace(tzinfo=tz).astimezone(UTC)

    if schedule.kind == "once_timer":
        if schedule.run_at is not None:
            return schedule.run_at.astimezone(UTC)
        return current + timedelta(seconds=schedule.duration_seconds)

    if schedule.kind == "recurring_fixed":
        return _next_recurring_base(schedule, current)

    if schedule.kind == "recurring_fuzzy":
        random_source = rng or _SYSTEM_RNG
        jitter_seconds = schedule.jitter_minutes * 60
        if schedule.cadence == "interval":
            base = _next_recurring_base(schedule, current)
            effective_jitter = min(
                jitter_seconds,
                max(0, int((base - current).total_seconds()) - 1),
            )
            offset = (
                random_source.randint(-effective_jitter, effective_jitter)
                if effective_jitter > 0
                else 0
            )
            return base + timedelta(seconds=offset)

        reference = current
        if previous_scheduled_for is not None:
            # Advance past the nominal window of the occurrence that just fired
            # so an early-jittered run never fires twice in the same cycle.
            reference = max(
                current, previous_scheduled_for.astimezone(UTC)
            ) + timedelta(minutes=schedule.jitter_minutes)
        base = _next_recurring_base(schedule, reference)
        offset = random_source.randint(-jitter_seconds, jitter_seconds)
        candidate = base + timedelta(seconds=offset)
        if candidate <= current:
            return max(base, current + timedelta(seconds=1))
        return candidate

    raise ValueError(f"Unsupported schedule kind: {schedule.kind}")
