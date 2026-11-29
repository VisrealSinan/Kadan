"""Cross-platform timezone resolution, schedule calculation, and formatting for routines."""

from __future__ import annotations

import calendar
import os
import re
import secrets
import sys
from datetime import UTC, date, datetime, timedelta, timezone, tzinfo
from pathlib import Path
from typing import TYPE_CHECKING, Protocol
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

if TYPE_CHECKING:
    from .pydantic_models.routines import (
        RecurringFixedSchedule,
        RecurringFuzzySchedule,
        RoutineSchedule,
    )

_FIXED_OFFSET_RE = re.compile(r"^([+-])(\d{2}):(\d{2})$")
_TIME_OF_DAY_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
_LOCAL_DATETIME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2})?$")

WEEKDAY_NAMES = (
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
)

# Common Windows Registry TimeZoneKeyName -> IANA zone mapping for DST-aware parity.
_WINDOWS_TZ_TO_IANA: dict[str, str] = {
    "UTC": "UTC",
    "Coordinated Universal Time": "UTC",
    "GMT Standard Time": "Europe/London",
    "Greenwich Standard Time": "Atlantic/Reykjavik",
    "W. Europe Standard Time": "Europe/Berlin",
    "Central Europe Standard Time": "Europe/Budapest",
    "Romance Standard Time": "Europe/Paris",
    "Central European Standard Time": "Europe/Warsaw",
    "E. Europe Standard Time": "Europe/Chisinau",
    "FLE Standard Time": "Europe/Kyiv",
    "GTB Standard Time": "Europe/Bucharest",
    "Eastern Standard Time": "America/New_York",
    "US Eastern Standard Time": "America/Indianapolis",
    "Central Standard Time": "America/Chicago",
    "Mountain Standard Time": "America/Denver",
    "US Mountain Standard Time": "America/Phoenix",
    "Pacific Standard Time": "America/Los_Angeles",
    "Alaskan Standard Time": "America/Anchorage",
    "Hawaiian Standard Time": "Pacific/Honolulu",
    "Atlantic Standard Time": "America/Halifax",
    "Newfoundland Standard Time": "America/St_Johns",
    "Central Standard Time (Mexico)": "America/Mexico_City",
    "E. South America Standard Time": "America/Sao_Paulo",
    "Argentina Standard Time": "America/Buenos_Aires",
    "SA Pacific Standard Time": "America/Bogota",
    "India Standard Time": "Asia/Kolkata",
    "China Standard Time": "Asia/Shanghai",
    "Singapore Standard Time": "Asia/Singapore",
    "Taipei Standard Time": "Asia/Taipei",
    "Tokyo Standard Time": "Asia/Tokyo",
    "Korea Standard Time": "Asia/Seoul",
    "AUS Eastern Standard Time": "Australia/Sydney",
    "E. Australia Standard Time": "Australia/Brisbane",
    "Cen. Australia Standard Time": "Australia/Adelaide",
    "W. Australia Standard Time": "Australia/Perth",
    "New Zealand Standard Time": "Pacific/Auckland",
    "Arabian Standard Time": "Asia/Dubai",
    "Israel Standard Time": "Asia/Jerusalem",
    "South Africa Standard Time": "Africa/Johannesburg",
}


class _RandIntSource(Protocol):
    def randint(self, a: int, b: int) -> int: ...


_SYSTEM_RNG = secrets.SystemRandom()


def _valid_iana_zone(candidate: str | None) -> str | None:
    if not candidate:
        return None
    cleaned = candidate.strip().lstrip(":")
    if not cleaned:
        return None
    if cleaned in {"UTC", "Etc/UTC", "Z"}:
        return "UTC"
    try:
        ZoneInfo(cleaned)
        return cleaned
    except ZoneInfoNotFoundError:
        return None


def _windows_local_iana_zone() -> str | None:
    if sys.platform != "win32":
        return None
    try:
        import winreg  # type: ignore[import-not-found]

        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"SYSTEM\CurrentControlSet\Control\TimeZoneInformation",
        ) as key:
            tz_name, _ = winreg.QueryValueEx(key, "TimeZoneKeyName")
        if isinstance(tz_name, str):
            mapped = _WINDOWS_TZ_TO_IANA.get(tz_name.strip())
            return _valid_iana_zone(mapped)
    except OSError:
        return None
    return None


def _posix_local_iana_zone() -> str | None:
    if sys.platform == "win32":
        return None
    localtime = Path("/etc/localtime")
    try:
        resolved = os.path.realpath(localtime)
        if "zoneinfo/" in resolved:
            candidate = resolved.split("zoneinfo/", 1)[1]
            valid = _valid_iana_zone(candidate)
            if valid:
                return valid
    except OSError:
        pass
    etc_timezone = Path("/etc/timezone")
    try:
        if etc_timezone.is_file():
            valid = _valid_iana_zone(etc_timezone.read_text(encoding="utf-8"))
            if valid:
                return valid
    except OSError:
        pass
    return None


def format_utc_offset(offset: timedelta | None) -> str:
    if offset is None:
        return "UTC"
    total_minutes = round(offset.total_seconds() / 60)
    if total_minutes == 0:
        return "UTC"
    sign = "+" if total_minutes >= 0 else "-"
    abs_minutes = abs(total_minutes)
    hours, minutes = divmod(abs_minutes, 60)
    return f"{sign}{hours:02d}:{minutes:02d}"


def local_timezone_name() -> str:
    """Resolve the host's local timezone as an IANA name or fixed ±HH:MM offset."""
    env_tz = _valid_iana_zone(os.environ.get("TZ"))
    if env_tz:
        return env_tz

    local_now = datetime.now().astimezone()
    tz_obj = local_now.tzinfo
    key = getattr(tz_obj, "key", None)
    if isinstance(key, str):
        valid = _valid_iana_zone(key)
        if valid:
            return valid

    if sys.platform == "win32":
        win_zone = _windows_local_iana_zone()
        if win_zone:
            return win_zone
    else:
        posix_zone = _posix_local_iana_zone()
        if posix_zone:
            return posix_zone

    return format_utc_offset(local_now.utcoffset())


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
        raise ValueError(f"Unknown timezone: {stripped}") from None


def resolve_timezone(value: str | None) -> tzinfo:
    if value is None:
        return resolve_timezone(local_timezone_name())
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
        raise ValueError(f"Unknown timezone: {value}") from None


def host_local_timezone() -> tzinfo:
    """Resolve the host's local tzinfo object."""
    return resolve_timezone(local_timezone_name())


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
            reference = max(
                current,
                previous_scheduled_for.astimezone(UTC)
                + timedelta(minutes=schedule.jitter_minutes),
            )
        base = _next_recurring_base(schedule, reference)
        offset = random_source.randint(-jitter_seconds, jitter_seconds)
        candidate = base + timedelta(seconds=offset)
        if candidate <= current:
            return max(base, current + timedelta(seconds=1))
        return candidate

    raise ValueError(f"Unsupported schedule kind: {schedule.kind}")


def recurring_grace_window(
    schedule: RecurringFixedSchedule | RecurringFuzzySchedule,
) -> timedelta:
    """Relevance grace window for catching up a missed recurring run once after wake."""
    if schedule.cadence == "interval":
        assert schedule.interval_minutes is not None
        return min(
            timedelta(hours=2),
            timedelta(seconds=(schedule.interval_minutes * 60) / 2),
        )
    return timedelta(hours=2)


def format_lateness_trigger_reason(lateness: timedelta) -> str:
    """Build trigger_reason including lateness when delayed by 2 minutes or more."""
    total_seconds = max(0.0, lateness.total_seconds())
    if total_seconds < 120:
        return "scheduled"
    minutes = max(2, int(total_seconds // 60))
    return f"late_catchup:{minutes}m"


def parse_late_catchup_minutes(trigger_reason: str) -> int | None:
    match = re.fullmatch(r"late_catchup:(\d+)m", trigger_reason.strip())
    if not match:
        return None
    return int(match.group(1))


def auto_routine_title(instructions: str, max_chars: int = 60) -> str:
    """Derive a concise readable title from routine instructions when omitted."""
    for raw_line in instructions.splitlines():
        line = " ".join(raw_line.strip().lstrip("#*-•> ").split())
        if not line:
            continue
        if len(line) <= max_chars:
            return line
        cut = line[:max_chars].rsplit(" ", 1)[0].rstrip(" ,;:-")
        return f"{cut or line[:max_chars]}…"
    return "Scheduled routine"


def _format_clock_12h(time_of_day: str) -> str:
    hour_str, minute_str = time_of_day.split(":")
    hour = int(hour_str)
    suffix = "AM" if hour < 12 else "PM"
    hour_12 = hour % 12 or 12
    return f"{hour_12}:{minute_str} {suffix}"


def format_schedule_summary(schedule: RoutineSchedule) -> str:
    """Return a concise, human-readable summary of a routine schedule."""
    if schedule.kind == "once_exact":
        tz_label = f" ({schedule.timezone})" if schedule.timezone else ""
        return f"Once at {schedule.local_datetime}{tz_label}"

    if schedule.kind == "once_timer":
        seconds = schedule.duration_seconds
        if seconds % 3600 == 0 and seconds >= 3600:
            hours = seconds // 3600
            return f"Timer ({hours} hour{'s' if hours != 1 else ''})"
        if seconds % 60 == 0 and seconds >= 60:
            minutes = seconds // 60
            return f"Timer ({minutes} minute{'s' if minutes != 1 else ''})"
        return f"Timer ({seconds} second{'s' if seconds != 1 else ''})"

    fuzzy_suffix = (
        f" (±{schedule.jitter_minutes}m)" if schedule.kind == "recurring_fuzzy" else ""
    )
    if schedule.cadence == "interval":
        assert schedule.interval_minutes is not None
        mins = schedule.interval_minutes
        if mins % 60 == 0 and mins >= 60:
            hours = mins // 60
            base = f"Every {hours} hour{'s' if hours != 1 else ''}"
        else:
            base = f"Every {mins} minute{'s' if mins != 1 else ''}"
        return f"{base}{fuzzy_suffix}"

    assert schedule.time_of_day is not None
    clock = _format_clock_12h(schedule.time_of_day)
    tz_label = f" {schedule.timezone}" if schedule.timezone else ""
    if schedule.cadence == "daily":
        return f"Daily at {clock}{fuzzy_suffix}{tz_label}"
    if schedule.cadence == "weekdays":
        return f"Weekdays at {clock}{fuzzy_suffix}{tz_label}"
    if schedule.cadence == "weekly":
        assert schedule.weekdays
        days = ", ".join(WEEKDAY_NAMES[day] for day in schedule.weekdays)
        return f"Weekly ({days}) at {clock}{fuzzy_suffix}{tz_label}"
    if schedule.cadence == "monthly":
        assert schedule.day_of_month is not None
        return (
            f"Monthly (day {schedule.day_of_month}) at {clock}{fuzzy_suffix}{tz_label}"
        )
    return schedule.kind


def format_next_run_local(next_run_at: datetime, tz_name: str | None = None) -> str:
    """Format a UTC timestamp in the schedule's or host's local timezone."""
    tz = resolve_timezone(tz_name)
    return next_run_at.astimezone(tz).isoformat(timespec="seconds")
