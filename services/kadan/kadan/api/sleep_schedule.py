"""Cross-platform timezone/DST sleep window math and morning-framing detection."""

from __future__ import annotations

import math
import re
from datetime import UTC, date, datetime, timedelta, tzinfo

from .pydantic_models.dreaming import (
    AgentDreamRun,
    AgentDreamSettings,
    SleepLifecycleState,
)
from .routine_schedules import (
    local_timezone_name,
    resolve_timezone,
    validate_time_of_day,
)

DROWSY_LEAD_MINUTES = 40
DREAM_CUTOFF_LEAD_MINUTES = 2
MIN_DEFER_MINUTES = 5
MAX_DEFER_MINUTES = 240

_MORNING_FRAMED_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bwhen\s+you\s+wake\s+up\b", re.IGNORECASE),
    re.compile(r"\bwhenever\s+you\s+wake\b", re.IGNORECASE),
    re.compile(r"\bonce\s+you(?:'re|\s+are)\s+awake\b", re.IGNORECASE),
    re.compile(r"\bfor\s+when\s+you\s+wake\b", re.IGNORECASE),
    re.compile(r"\bin\s+the\s+morning\b", re.IGNORECASE),
    re.compile(r"\btomorrow\s+morning\b", re.IGNORECASE),
    re.compile(r"\bfor\s+tomorrow\b", re.IGNORECASE),
    re.compile(r"\bno\s+rush\b", re.IGNORECASE),
    re.compile(r"\bwhenever\s+you\s+get\s+up\b", re.IGNORECASE),
    re.compile(r"\bsee\s+you\s+in\s+the\s+morning\b", re.IGNORECASE),
    re.compile(r"\bwait\s+until\s+morning\b", re.IGNORECASE),
)


def _parse_hhmm(value: str) -> tuple[int, int]:
    normalized = validate_time_of_day(value)
    hour_s, minute_s = normalized.split(":")
    return int(hour_s), int(minute_s)


def _window_for_start_day(
    start_day: date,
    sleep_hm: tuple[int, int],
    wake_hm: tuple[int, int],
    tz: tzinfo,
) -> tuple[datetime, datetime]:
    sleep_h, sleep_m = sleep_hm
    wake_h, wake_m = wake_hm
    local_start = datetime(
        start_day.year, start_day.month, start_day.day, sleep_h, sleep_m, tzinfo=tz
    )
    end_day = start_day + timedelta(days=1) if wake_hm <= sleep_hm else start_day
    local_end = datetime(
        end_day.year, end_day.month, end_day.day, wake_h, wake_m, tzinfo=tz
    )
    start_utc = local_start.astimezone(UTC)
    end_utc = local_end.astimezone(UTC)
    if end_utc <= start_utc:
        next_day = end_day + timedelta(days=1)
        end_utc = datetime(
            next_day.year, next_day.month, next_day.day, wake_h, wake_m, tzinfo=tz
        ).astimezone(UTC)
    return start_utc, end_utc


def _candidate_windows(
    settings: AgentDreamSettings,
    now_utc: datetime,
) -> tuple[str, list[tuple[datetime, datetime]]]:
    tz_name = settings.timezone or local_timezone_name()
    tz = resolve_timezone(tz_name)
    sleep_hm = _parse_hhmm(settings.sleep_time)
    wake_hm = _parse_hhmm(settings.wake_time)
    local_today = now_utc.astimezone(tz).date()
    windows = [
        _window_for_start_day(
            local_today + timedelta(days=offset), sleep_hm, wake_hm, tz
        )
        for offset in (-2, -1, 0, 1, 2)
    ]
    windows.sort(key=lambda pair: pair[0])
    return tz_name, windows


def format_local_clock(dt: datetime, tz_name: str | None = None) -> str:
    """Format a UTC datetime as a clean 12-hour local clock label (e.g. '7:00 AM')."""
    tz = resolve_timezone(tz_name)
    local_dt = dt.astimezone(tz)
    hour12 = local_dt.hour % 12 or 12
    meridiem = "AM" if local_dt.hour < 12 else "PM"
    return f"{hour12}:{local_dt.minute:02d} {meridiem}"


def evaluate_sleep_state(
    settings: AgentDreamSettings,
    *,
    now: datetime | None = None,
    drowsy_lead_minutes: int = DROWSY_LEAD_MINUTES,
    cutoff_lead_minutes: int = DREAM_CUTOFF_LEAD_MINUTES,
) -> SleepLifecycleState:
    """Evaluate exact live sleep phase ('awake', 'drowsy', or 'sleeping')."""
    current = (now or datetime.now(UTC)).astimezone(UTC)
    tz_name = settings.timezone or local_timezone_name()
    if not settings.enabled:
        return SleepLifecycleState(enabled=False, phase="awake", timezone=tz_name)

    tz_name, windows = _candidate_windows(settings, current)
    active_window = next(
        ((w_start, w_end) for w_start, w_end in windows if w_start <= current < w_end),
        None,
    )
    next_window = next(
        ((w_start, w_end) for w_start, w_end in windows if w_start > current),
        None,
    )

    drowsy_delta = timedelta(minutes=max(1, drowsy_lead_minutes))
    cutoff_delta = timedelta(minutes=max(0, cutoff_lead_minutes))

    if active_window is not None:
        w_start, w_end = active_window

        # Early wake suppresses the remainder of the active sleep window.
        if (
            settings.woken_early_until is not None
            and settings.woken_early_until > current
        ):
            next_bedtime = next_window[0] if next_window else None
            next_wake = next_window[1] if next_window else None
            return SleepLifecycleState(
                enabled=True,
                phase="awake",
                timezone=tz_name,
                sleep_window_start=w_start,
                effective_sleep_start=w_start,
                sleep_window_end=w_end,
                next_bedtime_at=next_bedtime,
                next_wake_at=next_wake,
                woken_early=True,
            )

        deferred_until = settings.deferred_until
        if deferred_until is not None and deferred_until > current:
            # One-night deferral extends awake/drowsy time past nominal bedtime.
            if deferred_until >= w_end:
                next_bedtime = next_window[0] if next_window else None
                next_wake = next_window[1] if next_window else None
                return SleepLifecycleState(
                    enabled=True,
                    phase="awake",
                    timezone=tz_name,
                    sleep_window_start=w_start,
                    effective_sleep_start=deferred_until,
                    sleep_window_end=w_end,
                    next_bedtime_at=next_bedtime,
                    next_wake_at=next_wake,
                    deferred=True,
                )
            remaining = deferred_until - current
            is_drowsy = remaining <= drowsy_delta
            minutes_left = max(1, math.ceil(remaining.total_seconds() / 60))
            return SleepLifecycleState(
                enabled=True,
                phase="drowsy" if is_drowsy else "awake",
                timezone=tz_name,
                sleep_window_start=w_start,
                effective_sleep_start=deferred_until,
                sleep_window_end=w_end,
                next_bedtime_at=deferred_until,
                next_wake_at=w_end,
                minutes_until_bedtime=minutes_left,
                deferred=True,
            )

        effective_start = (
            deferred_until
            if deferred_until is not None and w_start < deferred_until < w_end
            else w_start
        )
        dream_cutoff = max(effective_start, w_end - cutoff_delta)
        return SleepLifecycleState(
            enabled=True,
            phase="sleeping",
            timezone=tz_name,
            sleep_window_start=w_start,
            effective_sleep_start=effective_start,
            sleep_window_end=w_end,
            dream_cutoff_at=dream_cutoff,
            past_dream_cutoff=current >= dream_cutoff,
            next_bedtime_at=next_window[0] if next_window else None,
            next_wake_at=w_end,
            deferred=effective_start > w_start,
        )

    # Not currently inside any nominal sleep window.
    if next_window is None:
        return SleepLifecycleState(enabled=True, phase="awake", timezone=tz_name)

    n_start, n_end = next_window
    deferred_until = settings.deferred_until
    deferred = False
    effective_next_start = n_start
    if deferred_until is not None and n_start < deferred_until < n_end:
        effective_next_start = deferred_until
        deferred = True

    remaining = effective_next_start - current
    if timedelta(0) < remaining <= drowsy_delta:
        minutes_left = max(1, math.ceil(remaining.total_seconds() / 60))
        return SleepLifecycleState(
            enabled=True,
            phase="drowsy",
            timezone=tz_name,
            next_bedtime_at=effective_next_start,
            next_wake_at=n_end,
            minutes_until_bedtime=minutes_left,
            deferred=deferred,
        )

    return SleepLifecycleState(
        enabled=True,
        phase="awake",
        timezone=tz_name,
        next_bedtime_at=effective_next_start,
        next_wake_at=n_end,
        deferred=deferred,
    )


def detect_missed_sleep_window(
    settings: AgentDreamSettings,
    recent_runs: list[AgentDreamRun],
    *,
    now: datetime | None = None,
) -> tuple[datetime, datetime] | None:
    """Return the most recently missed overnight sleep window when offline, else None.

    Never returns windows from before dreaming settings existed or windows that
    already have a recorded run (running/completed/skipped/interrupted/failed).
    """
    if not settings.enabled:
        return None
    current = (now or datetime.now(UTC)).astimezone(UTC)
    _, windows = _candidate_windows(settings, current)
    completed_windows = [pair for pair in windows if pair[1] <= current]
    if not completed_windows:
        return None
    prev_start, prev_end = completed_windows[-1]
    # Only consider the most recent window within 24 hours after it ended.
    if current - prev_end > timedelta(hours=24):
        return None
    # Do not fabricate offline skips for nights before dreaming was configured.
    if prev_end <= settings.created_at:
        return None
    if (
        settings.woken_early_until is not None
        and prev_start <= settings.woken_early_until <= prev_end + timedelta(minutes=5)
    ):
        return None
    for run in recent_runs:
        if abs((run.sleep_window_start - prev_start).total_seconds()) <= 60:
            return None
    return prev_start, prev_end


def was_created_during_sleep(
    settings: AgentDreamSettings,
    created_at: datetime,
    *,
    now: datetime | None = None,
) -> bool:
    """Return True if a queued user message was created during a sleep window."""
    if not settings.enabled:
        return False
    ts = created_at.astimezone(UTC)
    # Ignore woken_early_until when checking whether the message arrived while sleeping.
    baseline = settings.model_copy(update={"woken_early_until": None})
    state_at_creation = evaluate_sleep_state(baseline, now=ts)
    if state_at_creation.phase != "sleeping":
        return False
    if now is not None:
        current = now.astimezone(UTC)
        # Only treat messages from the most recent/current sleep window as overnight wakeups.
        if (
            state_at_creation.sleep_window_end is not None
            and current - state_at_creation.sleep_window_end > timedelta(hours=12)
        ):
            return False
    return True


def is_morning_framed_message(text: str) -> bool:
    """Return True when the user explicitly framed their message for morning."""
    if not text or not text.strip():
        return False
    return any(pattern.search(text) for pattern in _MORNING_FRAMED_PATTERNS)


def compute_deferred_bedtime(
    settings: AgentDreamSettings,
    *,
    minutes: int | None = None,
    until_local_time: str | None = None,
    now: datetime | None = None,
) -> datetime:
    """Compute a one-night UTC deferred_until timestamp from minutes or local HH:MM."""
    current = (now or datetime.now(UTC)).astimezone(UTC)
    state = evaluate_sleep_state(settings, now=current)

    if until_local_time is not None:
        target_h, target_m = _parse_hhmm(until_local_time)
        tz = resolve_timezone(settings.timezone or local_timezone_name())
        local_now = current.astimezone(tz)
        candidate = datetime(
            local_now.year,
            local_now.month,
            local_now.day,
            target_h,
            target_m,
            tzinfo=tz,
        ).astimezone(UTC)
        if candidate <= current:
            next_day = local_now.date() + timedelta(days=1)
            candidate = datetime(
                next_day.year,
                next_day.month,
                next_day.day,
                target_h,
                target_m,
                tzinfo=tz,
            ).astimezone(UTC)
        if candidate - current > timedelta(hours=12):
            raise ValueError(
                "One-night bedtime deferral cannot extend more than 12 hours ahead."
            )
        return candidate

    delay_minutes = minutes if minutes is not None else 20
    if delay_minutes < MIN_DEFER_MINUTES or delay_minutes > MAX_DEFER_MINUTES:
        raise ValueError(
            f"Deferral minutes must be between {MIN_DEFER_MINUTES} and {MAX_DEFER_MINUTES}."
        )
    anchor = (
        max(current, state.next_bedtime_at)
        if state.phase == "drowsy" and state.next_bedtime_at is not None
        else current
    )
    return anchor + timedelta(minutes=delay_minutes)
