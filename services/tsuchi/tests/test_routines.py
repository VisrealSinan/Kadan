"""Unit tests for durable agent routines, routine runs, audit logs, and heartbeat state."""

from __future__ import annotations

import json
import sqlite3
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from tsuchi.config import Settings, StorageError
from tsuchi.main import create_app
from tsuchi.models import (
    AgentInput,
    AgentRoutineInput,
    ExportManifest,
    OnceExactSchedule,
    OnceTimerSchedule,
    RecurringFixedSchedule,
    RecurringFuzzySchedule,
    utc_now,
)
from tsuchi.repository import Repository
from tsuchi.routine_schedules import compute_next_run_at


class _FixedRng:
    def __init__(self, value: int):
        self.value = value

    def randint(self, a: int, b: int) -> int:
        return max(a, min(b, self.value))


@pytest.fixture
def client(tmp_path):
    app = create_app(Settings(data_dir=tmp_path))
    with TestClient(app) as test_client:
        yield test_client, tmp_path


def _register_and_assign(
    test_client: TestClient,
    agents: list[tuple[str, str]],
    *,
    runner_id: str = "runner-1",
    worker_id: str | None = None,
) -> str:
    worker = worker_id or str(uuid4())
    for key, name in agents:
        res = test_client.post("/api/agents", json={"key": key, "name": name})
        assert res.status_code == 201
    reg = test_client.put(
        f"/api/runners/{runner_id}", json={"worker_id": worker, "capacity": 10}
    )
    assert reg.status_code == 200
    assigned = test_client.post(
        f"/api/runners/{runner_id}/assign", json={"worker_id": worker}
    )
    assert assigned.status_code == 200
    return worker


# ── Schedule Validation & Next-Run Computation ───────────────────────────────


def test_schedule_models_validate_all_four_types_and_reject_invalid_configs():
    exact = OnceExactSchedule(local_datetime="2026-12-01T09:00", timezone="UTC")
    assert exact.local_datetime == "2026-12-01T09:00"
    assert exact.timezone == "UTC"

    # Rejects offset embedded in local_datetime, bare date, and invalid calendar date.
    for bad in ("2026-12-01", "2026-12-01T09:00Z", "2026-02-30T09:00", "tomorrow"):
        with pytest.raises(ValidationError):
            OnceExactSchedule(local_datetime=bad)

    with pytest.raises(ValidationError):
        OnceExactSchedule(local_datetime="2026-12-01T09:00", timezone="Invalid Zone")

    # Fixed offsets are accepted across all platforms (Linux and Windows).
    offset_sched = OnceExactSchedule(
        local_datetime="2026-12-01T09:00", timezone="-05:00"
    )
    assert compute_next_run_at(offset_sched) == datetime(2026, 12, 1, 14, 0, tzinfo=UTC)

    # once_timer validation.
    timer = OnceTimerSchedule(duration_seconds=3000)
    assert timer.run_at is None
    for bad_dur in (0, -10, True, 1.5, 40_000_000):
        with pytest.raises(ValidationError):
            OnceTimerSchedule(duration_seconds=bad_dur)

    # recurring_fixed cadences.
    interval = RecurringFixedSchedule(cadence="interval", interval_minutes=15)
    assert interval.interval_minutes == 15
    with pytest.raises(ValidationError):
        RecurringFixedSchedule(cadence="interval")
    with pytest.raises(ValidationError):
        RecurringFixedSchedule(
            cadence="interval", interval_minutes=15, time_of_day="08:00"
        )

    daily = RecurringFixedSchedule(cadence="daily", time_of_day="08:00", timezone="UTC")
    assert daily.time_of_day == "08:00"
    with pytest.raises(ValidationError):
        RecurringFixedSchedule(cadence="daily", time_of_day="8:00")
    with pytest.raises(ValidationError):
        RecurringFixedSchedule(cadence="daily", time_of_day="24:00")
    with pytest.raises(ValidationError):
        RecurringFixedSchedule(cadence="daily", time_of_day="08:00", weekdays=[0, 1])

    weekdays = RecurringFixedSchedule(
        cadence="weekdays", time_of_day="09:30", timezone="UTC"
    )
    assert weekdays.weekdays is None
    with pytest.raises(ValidationError):
        RecurringFixedSchedule(cadence="weekdays", time_of_day="09:30", weekdays=[0])

    weekly = RecurringFixedSchedule(
        cadence="weekly", time_of_day="10:00", weekdays=[4, 1, 4], timezone="UTC"
    )
    assert weekly.weekdays == [1, 4]
    with pytest.raises(ValidationError):
        RecurringFixedSchedule(cadence="weekly", time_of_day="10:00")
    with pytest.raises(ValidationError):
        RecurringFixedSchedule(cadence="weekly", time_of_day="10:00", weekdays=[7])

    monthly = RecurringFixedSchedule(
        cadence="monthly", time_of_day="07:00", day_of_month=31, timezone="UTC"
    )
    assert monthly.day_of_month == 31
    with pytest.raises(ValidationError):
        RecurringFixedSchedule(cadence="monthly", time_of_day="07:00")
    with pytest.raises(ValidationError):
        RecurringFixedSchedule(cadence="monthly", time_of_day="07:00", day_of_month=32)

    # recurring_fuzzy defaults jitter_minutes=10 and enforces 1..180.
    fuzzy = RecurringFuzzySchedule(cadence="daily", time_of_day="21:00", timezone="UTC")
    assert fuzzy.jitter_minutes == 10
    with pytest.raises(ValidationError):
        RecurringFuzzySchedule(cadence="daily", time_of_day="21:00", jitter_minutes=0)
    with pytest.raises(ValidationError):
        RecurringFuzzySchedule(cadence="daily", time_of_day="21:00", jitter_minutes=181)

    # No paused state exists on routine inputs.
    with pytest.raises(ValidationError):
        AgentRoutineInput(
            title="No pause",
            instructions="Check status",
            schedule=daily,
            paused=True,
        )


def test_compute_next_run_at_cadences_and_fuzzy_no_double_fire():
    # Weekdays skips Saturday (5) and Sunday (6): Friday 2026-11-27 10:00 UTC -> Monday 2026-11-30 09:00 UTC.
    weekdays = RecurringFixedSchedule(
        cadence="weekdays", time_of_day="09:00", timezone="UTC"
    )
    friday_after = datetime(2026, 11, 27, 10, 0, tzinfo=UTC)
    assert compute_next_run_at(weekdays, now=friday_after) == datetime(
        2026, 11, 30, 9, 0, tzinfo=UTC
    )

    # Monthly day 31 clamps cleanly to Feb 28 in non-leap year 2027.
    monthly = RecurringFixedSchedule(
        cadence="monthly", time_of_day="08:30", day_of_month=31, timezone="UTC"
    )
    jan_end = datetime(2027, 1, 31, 9, 0, tzinfo=UTC)
    assert compute_next_run_at(monthly, now=jan_end) == datetime(
        2027, 2, 28, 8, 30, tzinfo=UTC
    )

    # Recurring fuzzy: daily 21:00 ± 10m fired early at 20:52 must advance to TOMORROW, not today 21:00!
    fuzzy = RecurringFuzzySchedule(
        cadence="daily", time_of_day="21:00", jitter_minutes=10, timezone="UTC"
    )
    early_fire = datetime(2026, 11, 29, 20, 52, tzinfo=UTC)
    next_fire = compute_next_run_at(
        fuzzy,
        now=early_fire,
        previous_scheduled_for=early_fire,
        rng=_FixedRng(-300),
    )
    assert next_fire == datetime(2026, 11, 30, 20, 55, tzinfo=UTC)

    # Recurring fuzzy late catch-up: daily 21:00 ± 120m catching up on Day 2 at 19:30
    # must NOT shift `now` forward by 120m and skip Day 2!
    wide_fuzzy = RecurringFuzzySchedule(
        cadence="daily", time_of_day="21:00", jitter_minutes=120, timezone="UTC"
    )
    day1_missed = datetime(2026, 11, 28, 21, 0, tzinfo=UTC)
    day2_catchup = datetime(2026, 11, 29, 19, 30, tzinfo=UTC)
    catchup_next = compute_next_run_at(
        wide_fuzzy,
        now=day2_catchup,
        previous_scheduled_for=day1_missed,
        rng=_FixedRng(0),
    )
    assert catchup_next == datetime(2026, 11, 29, 21, 0, tzinfo=UTC)


def test_timezone_validation_rejects_unresolvable_iana_zones_without_silent_utc_fallback(
    monkeypatch,
):
    from zoneinfo import ZoneInfoNotFoundError

    from tsuchi import routine_schedules

    # Real IANA zones resolve accurately with DST offset (not UTC).
    assert routine_schedules.validate_timezone("America/New_York") == "America/New_York"
    winter_ny = OnceExactSchedule(
        local_datetime="2026-12-01T09:00", timezone="America/New_York"
    )
    assert compute_next_run_at(winter_ny) == datetime(2026, 12, 1, 14, 0, tzinfo=UTC)

    def missing_zone(key: str):
        raise ZoneInfoNotFoundError(key)

    monkeypatch.setattr(routine_schedules, "ZoneInfo", missing_zone)

    assert routine_schedules.validate_timezone("UTC") == "UTC"
    assert routine_schedules.validate_timezone("+05:30") == "+05:30"
    assert routine_schedules.resolve_timezone("+05:30").utcoffset(None) == timedelta(
        hours=5, minutes=30
    )

    with pytest.raises(ValueError, match="Unknown timezone"):
        routine_schedules.validate_timezone("America/New_York")
    with pytest.raises(ValueError, match="Unknown timezone"):
        routine_schedules.resolve_timezone("America/New_York")
    with pytest.raises(ValueError, match="Unknown timezone"):
        routine_schedules.validate_timezone("NotATimezone")


def test_dst_spring_forward_and_fall_back_schedules():
    # Spring-forward in America/New_York: 2026-03-08 jumps from 01:59 EST (-05:00) to 03:00 EDT (-04:00).
    # 02:30 is a non-existent wall time; scheduling must advance cleanly without crashing or looping.
    spring_sched = RecurringFixedSchedule(
        cadence="daily", time_of_day="02:30", timezone="America/New_York"
    )
    before_gap = datetime(2026, 3, 8, 6, 30, tzinfo=UTC)  # 01:30 EST
    spring_fire = compute_next_run_at(spring_sched, now=before_gap)
    assert spring_fire == datetime(2026, 3, 8, 7, 30, tzinfo=UTC)  # 03:30 EDT
    next_day_after_spring = compute_next_run_at(spring_sched, now=spring_fire)
    assert next_day_after_spring == datetime(2026, 3, 9, 6, 30, tzinfo=UTC)  # 02:30 EDT

    # Fall-back in America/New_York: 2026-11-01 repeats 01:00..01:59 (01:30 EDT = 05:30 UTC, 01:30 EST = 06:30 UTC).
    # Must fire on the first occurrence (05:30 UTC) and advance to 2026-11-02 without double-firing!
    fall_sched = RecurringFixedSchedule(
        cadence="daily", time_of_day="01:30", timezone="America/New_York"
    )
    before_ambiguous = datetime(2026, 11, 1, 5, 0, tzinfo=UTC)  # 01:00 EDT
    first_fire = compute_next_run_at(fall_sched, now=before_ambiguous)
    assert first_fire == datetime(2026, 11, 1, 5, 30, tzinfo=UTC)  # 01:30 EDT

    after_first_fire = compute_next_run_at(fall_sched, now=first_fire)
    assert after_first_fire == datetime(2026, 11, 2, 6, 30, tzinfo=UTC)  # 01:30 EST

    # Even if checked during the repeated 01:00 EST hour (06:00 UTC), it must not double-fire on 2026-11-01!
    during_second_hour = datetime(2026, 11, 1, 6, 0, tzinfo=UTC)  # 01:00 EST
    assert compute_next_run_at(fall_sched, now=during_second_hour) == datetime(
        2026, 11, 2, 6, 30, tzinfo=UTC
    )


# ── Routine CRUD, Optimistic Locking, Due Query, and Deletion ────────────────


def test_routine_crud_optimistic_locking_due_query_and_delete_preserves_settled_runs(
    client,
):
    test_client, _ = client
    worker_id = _register_and_assign(
        test_client, [("alpha", "Alpha"), ("beta", "Beta")]
    )

    # Missing agent is rejected.
    missing = test_client.post(
        "/api/agents/missing/routines",
        json={
            "title": "Morning",
            "instructions": "Send update",
            "schedule": {
                "kind": "recurring_fixed",
                "cadence": "daily",
                "time_of_day": "08:00",
                "timezone": "UTC",
            },
        },
    )
    assert missing.status_code == 404

    past_time = (utc_now() - timedelta(minutes=5)).isoformat()
    future_time = (utc_now() + timedelta(hours=4)).isoformat()

    created = test_client.post(
        "/api/agents/alpha/routines",
        json={
            "title": "  Morning update  ",
            "instructions": "Summarize overnight notes and message primary chat.",
            "schedule": {
                "kind": "recurring_fixed",
                "cadence": "daily",
                "time_of_day": "08:00",
                "timezone": "UTC",
            },
            "only_when_idle": True,
            "next_run_at": past_time,
        },
    )
    assert created.status_code == 201
    routine = created.json()
    assert routine["title"] == "Morning update"
    assert routine["only_when_idle"] is True
    assert routine["version"] == 1
    assert routine["last_run_at"] is None

    # Create a timer routine whose schedule.run_at is auto-computed, plus a future beta routine.
    timer_res = test_client.post(
        "/api/agents/alpha/routines",
        json={
            "title": "Tea timer",
            "instructions": "Tell user the tea is ready.",
            "schedule": {"kind": "once_timer", "duration_seconds": 300},
        },
    )
    assert timer_res.status_code == 201
    timer_routine = timer_res.json()
    assert timer_routine["schedule"]["run_at"] == timer_routine["next_run_at"]

    beta_res = test_client.post(
        "/api/agents/beta/routines",
        json={
            "title": "Beta later",
            "instructions": "Wait until later",
            "schedule": {
                "kind": "recurring_fuzzy",
                "cadence": "daily",
                "time_of_day": "21:00",
                "jitter_minutes": 15,
                "timezone": "UTC",
            },
            "next_run_at": future_time,
        },
    )
    assert beta_res.status_code == 201

    # List routines ordered soonest-first, with due_before and q filtering.
    all_alpha = test_client.get("/api/agents/alpha/routines").json()
    assert [item["id"] for item in all_alpha] == [routine["id"], timer_routine["id"]]

    due_alpha = test_client.get(
        "/api/agents/alpha/routines", params={"due_before": utc_now().isoformat()}
    ).json()
    assert [item["id"] for item in due_alpha] == [routine["id"]]

    searched = test_client.get("/api/agents/alpha/routines", params={"q": "tea"}).json()
    assert [item["id"] for item in searched] == [timer_routine["id"]]

    # Runner-facing due-routines returns only due routines across assigned agents.
    runner_due = test_client.get("/api/runners/runner-1/due-routines").json()
    assert [item["id"] for item in runner_due] == [routine["id"]]

    # Update with optimistic locking preserves next_run_at when schedule is unchanged.
    updated = test_client.put(
        f"/api/agents/alpha/routines/{routine['id']}",
        json={
            "title": "Morning briefing",
            "instructions": "Updated instructions",
            "schedule": routine["schedule"],
            "only_when_idle": False,
            "expected_version": 1,
        },
    )
    assert updated.status_code == 200
    assert updated.json()["version"] == 2
    assert updated.json()["next_run_at"] == routine["next_run_at"]
    assert updated.json()["only_when_idle"] is False

    # Stale expected_version fails with 409.
    stale = test_client.put(
        f"/api/agents/alpha/routines/{routine['id']}",
        json={
            "title": "Stale",
            "instructions": "Stale",
            "schedule": routine["schedule"],
            "expected_version": 1,
        },
    )
    assert stale.status_code == 409

    # Trigger once and complete the run so it lives in Settled.
    triggered = test_client.post(
        f"/api/agents/alpha/routines/{routine['id']}/trigger",
        json={"trigger_reason": "scheduled"},
    )
    assert triggered.status_code == 200
    run_id = triggered.json()["run"]["id"]
    claimed = test_client.post(
        "/api/runners/runner-1/routine-runs/claim", json={"worker_id": worker_id}
    ).json()
    assert claimed["id"] == run_id
    done = test_client.put(
        f"/api/agents/alpha/routine-runs/{run_id}",
        json={
            "status": "completed",
            "worker_id": worker_id,
            "expected_version": claimed["version"],
        },
    )
    assert done.status_code == 200

    # Delete routine with stale expected_version fails, then succeeds with current version.
    cur_version = triggered.json()["routine"]["version"]
    assert (
        test_client.delete(
            f"/api/agents/alpha/routines/{routine['id']}",
            params={"expected_version": cur_version - 1},
        ).status_code
        == 409
    )
    deleted = test_client.delete(
        f"/api/agents/alpha/routines/{routine['id']}",
        params={"expected_version": cur_version},
    )
    assert deleted.status_code == 204
    assert (
        test_client.get(f"/api/agents/alpha/routines/{routine['id']}").status_code
        == 404
    )

    # Past Settled run is preserved with routine_title_snapshot intact!
    settled_run = test_client.get(f"/api/agents/alpha/routine-runs/{run_id}")
    assert settled_run.status_code == 200
    assert settled_run.json()["routine_title_snapshot"] == "Morning briefing"
    assert settled_run.json()["routine_id"] == routine["id"]


# ── Atomic Trigger, No Self-Overlap, and One-Time Anti-Double-Fire ───────────


def test_atomic_trigger_prevents_self_overlap_and_one_time_double_fire(client):
    test_client, _ = client
    worker_id = _register_and_assign(test_client, [("alpha", "Alpha")])

    # 1) Recurring routine: first trigger queues run and advances next_run_at.
    past = (utc_now() - timedelta(minutes=20)).isoformat()
    recurring = test_client.post(
        "/api/agents/alpha/routines",
        json={
            "title": "Hourly check",
            "instructions": "Check tasks",
            "schedule": {
                "kind": "recurring_fixed",
                "cadence": "interval",
                "interval_minutes": 10,
            },
            "next_run_at": past,
        },
    ).json()

    first = test_client.post(
        f"/api/agents/alpha/routines/{recurring['id']}/trigger",
        json={"idempotency_key": "tick-1", "trigger_reason": "late_catchup:20m"},
    )
    assert first.status_code == 200
    first_body = first.json()
    assert first_body["triggered"] is True
    assert first_body["run"]["status"] == "queued"
    assert first_body["run"]["trigger_reason"] == "late_catchup:20m"
    assert first_body["routine"]["last_run_at"] is not None
    assert datetime.fromisoformat(first_body["routine"]["next_run_at"]) > utc_now()

    # Only-if-due guard skips when next_run_at is now in the future.
    not_due = test_client.post(
        f"/api/agents/alpha/routines/{recurring['id']}/trigger",
        json={"only_if_due": True},
    )
    assert not_due.status_code == 200
    assert not_due.json()["triggered"] is False
    assert not_due.json()["skipped_reason"] == "not_due"

    # Force overdue again while previous run is still active -> skips cleanly without overlap!
    moved = test_client.put(
        f"/api/agents/alpha/routines/{recurring['id']}",
        json={
            "title": recurring["title"],
            "instructions": recurring["instructions"],
            "schedule": recurring["schedule"],
            "next_run_at": (utc_now() - timedelta(minutes=2)).isoformat(),
            "expected_version": first_body["routine"]["version"],
        },
    ).json()
    overlap = test_client.post(
        f"/api/agents/alpha/routines/{recurring['id']}/trigger",
        json={"trigger_reason": "scheduled"},
    )
    assert overlap.status_code == 200
    overlap_body = overlap.json()
    assert overlap_body["triggered"] is False
    assert overlap_body["skipped_reason"] == "already_running"
    assert overlap_body["run"]["id"] == first_body["run"]["id"]
    # Overdue recurring routine advances past now on skip so scheduler won't hot-loop.
    assert datetime.fromisoformat(overlap_body["routine"]["next_run_at"]) > utc_now()
    assert overlap_body["routine"]["version"] == moved["version"] + 1

    # 2) One-time routine: atomic trigger creates run AND removes routine definition so restart cannot double-fire.
    one_shot = test_client.post(
        "/api/agents/alpha/routines",
        json={
            "title": "Turkey reminder",
            "instructions": "Remind user to move the turkey.",
            "schedule": {
                "kind": "once_exact",
                "local_datetime": "2026-11-29T09:00",
                "timezone": "UTC",
            },
        },
    ).json()
    fired = test_client.post(
        f"/api/agents/alpha/routines/{one_shot['id']}/trigger",
        json={
            "idempotency_key": f"once-{one_shot['id']}",
            "trigger_reason": "scheduled",
        },
    )
    assert fired.status_code == 200
    assert fired.json()["triggered"] is True
    assert fired.json()["routine"] is None
    assert fired.json()["run"]["routine_id"] == one_shot["id"]
    assert fired.json()["run"]["routine_title_snapshot"] == "Turkey reminder"

    # Routine definition is gone from Upcoming/Later and cannot be triggered again without the same idempotency key.
    assert (
        test_client.get(f"/api/agents/alpha/routines/{one_shot['id']}").status_code
        == 404
    )
    assert (
        test_client.post(
            f"/api/agents/alpha/routines/{one_shot['id']}/trigger",
            json={"trigger_reason": "duplicate-after-restart"},
        ).status_code
        == 404
    )

    # Retrying with the SAME idempotency_key returns the exact same run idempotently!
    replay = test_client.post(
        f"/api/agents/alpha/routines/{one_shot['id']}/trigger",
        json={
            "idempotency_key": f"once-{one_shot['id']}",
            "trigger_reason": "scheduled",
        },
    )
    assert replay.status_code == 200
    assert replay.json()["triggered"] is True
    assert replay.json()["run"]["id"] == fired.json()["run"]["id"]

    # Claiming processes both queued runs without error.
    c1 = test_client.post(
        "/api/runners/runner-1/routine-runs/claim", json={"worker_id": worker_id}
    ).json()
    c2 = test_client.post(
        "/api/runners/runner-1/routine-runs/claim", json={"worker_id": worker_id}
    ).json()
    assert {c1["id"], c2["id"]} == {first_body["run"]["id"], fired.json()["run"]["id"]}


# ── Isolation, Claiming, Lease Fencing, Transcript, Delivery, and Stop ───────


def test_routine_runs_are_isolated_from_primary_chat_and_enforce_lease_fencing(client):
    test_client, _ = client
    worker_1 = _register_and_assign(test_client, [("alpha", "Alpha")])

    # Create primary conversation so we can verify routine runs never pollute it.
    convo = test_client.post(
        "/api/agents/alpha/resources",
        json={"kind": "conversation", "title": "Primary chat"},
    ).json()

    # Create a heartbeat run directly with idempotency_key.
    hb_payload = {
        "idempotency_key": "hb-2026-11-29T12:00Z",
        "source": "heartbeat",
        "routine_title_snapshot": "Heartbeat wake-up",
        "trigger_reason": "heartbeat:standing_check",
        "instructions_snapshot": "Check for any urgent items.",
    }
    hb1 = test_client.post("/api/agents/alpha/routine-runs", json=hb_payload)
    assert hb1.status_code == 201
    hb2 = test_client.post("/api/agents/alpha/routine-runs", json=hb_payload)
    assert hb2.status_code == 201
    assert hb1.json()["id"] == hb2.json()["id"]
    run_id = hb1.json()["id"]

    # Conflicting idempotency_key is rejected.
    bad_hb = test_client.post(
        "/api/agents/alpha/routine-runs",
        json={**hb_payload, "trigger_reason": "heartbeat:different"},
    )
    assert bad_hb.status_code == 409

    # Heartbeat run cannot specify routine_id.
    bad_routine_id = test_client.post(
        "/api/agents/alpha/routine-runs",
        json={**hb_payload, "idempotency_key": "hb-bad", "routine_id": str(uuid4())},
    )
    assert bad_routine_id.status_code == 422

    # Isolation guarantee: primary chat resources and agent_runs remain untouched!
    convos = test_client.get(
        "/api/agents/alpha/resources", params={"kind": "conversation"}
    ).json()
    assert [c["id"] for c in convos] == [convo["id"]]
    assert convos[0]["messages"] == []
    assert test_client.get("/api/agent-runs").json() == []

    # Wrong worker cannot claim.
    wrong_claim = test_client.post(
        "/api/runners/runner-1/routine-runs/claim", json={"worker_id": str(uuid4())}
    )
    assert wrong_claim.status_code == 409

    # Valid worker claims the run.
    claimed = test_client.post(
        "/api/runners/runner-1/routine-runs/claim",
        json={"worker_id": worker_1, "lease_seconds": 60},
    )
    assert claimed.status_code == 200
    run = claimed.json()
    assert run["id"] == run_id
    assert run["status"] == "running"
    assert run["runner_id"] == "runner-1"
    assert run["worker_id"] == worker_1
    assert run["started_at"] is not None
    assert run["version"] == 2

    # Nothing left to claim returns null.
    empty = test_client.post(
        "/api/runners/runner-1/routine-runs/claim", json={"worker_id": worker_1}
    )
    assert empty.status_code == 200
    assert empty.json() is None

    # Append transcript entries (call, result, assistant message) and renew lease.
    lease = (utc_now() + timedelta(seconds=90)).isoformat()
    progressed = test_client.put(
        f"/api/agents/alpha/routine-runs/{run_id}",
        json={
            "status": "running",
            "worker_id": worker_1,
            "lease_expires_at": lease,
            "append_transcript": [
                {
                    "role": "call",
                    "call_id": "call-1",
                    "command": {"tool": "read_primary_chat", "arguments": {"limit": 5}},
                },
                {
                    "role": "result",
                    "call_id": "call-1",
                    "data": {"messages": []},
                },
                {
                    "role": "assistant",
                    "content": "Checked recent messages and prepared update.",
                },
            ],
            "expected_version": 2,
        },
    )
    assert progressed.status_code == 200
    progressed_run = progressed.json()
    assert len(progressed_run["transcript"]) == 3
    assert all(entry["created_at"] for entry in progressed_run["transcript"])
    assert progressed_run["version"] == 3

    # Attempting to rewrite/truncate persisted transcript is rejected with 409.
    rewrite = test_client.put(
        f"/api/agents/alpha/routine-runs/{run_id}",
        json={
            "status": "running",
            "worker_id": worker_1,
            "lease_expires_at": lease,
            "transcript": [],
            "expected_version": 3,
        },
    )
    assert rewrite.status_code == 409

    # Record primary-chat delivery receipt (idempotent).
    msg_id = str(uuid4())
    delivered = test_client.post(
        f"/api/agents/alpha/routine-runs/{run_id}/primary-chat-deliveries",
        json={"worker_id": worker_1, "message_id": msg_id},
    )
    assert delivered.status_code == 200
    assert delivered.json()["posted_to_primary_chat"] is True
    assert delivered.json()["primary_chat_message_ids"] == [msg_id]
    version_after_delivery = delivered.json()["version"]

    # Replay is idempotent without incrementing version.
    delivered_again = test_client.post(
        f"/api/agents/alpha/routine-runs/{run_id}/primary-chat-deliveries",
        json={"worker_id": worker_1, "message_id": msg_id},
    )
    assert delivered_again.status_code == 200
    assert delivered_again.json()["version"] == version_after_delivery

    # Replacing the runner worker expires the running routine run's lease while preserving transcript!
    worker_2 = str(uuid4())
    replaced = test_client.put(
        "/api/runners/runner-1",
        json={"worker_id": worker_2, "capacity": 10, "expected_worker_id": worker_1},
    )
    assert replaced.status_code == 200

    # Old worker_1 is now fenced from updates and deliveries.
    fenced_update = test_client.put(
        f"/api/agents/alpha/routine-runs/{run_id}",
        json={
            "status": "completed",
            "worker_id": worker_1,
            "expected_version": version_after_delivery + 1,
        },
    )
    assert fenced_update.status_code == 409
    fenced_delivery = test_client.post(
        f"/api/agents/alpha/routine-runs/{run_id}/primary-chat-deliveries",
        json={"worker_id": worker_1, "message_id": str(uuid4())},
    )
    assert fenced_delivery.status_code == 409

    # New worker_2 recovers the expired run cleanly with transcript preserved!
    recovered = test_client.post(
        "/api/runners/runner-1/routine-runs/claim", json={"worker_id": worker_2}
    )
    assert recovered.status_code == 200
    rec_run = recovered.json()
    assert rec_run["id"] == run_id
    assert rec_run["worker_id"] == worker_2
    assert len(rec_run["transcript"]) == 3

    # Stopping the run cancels it immediately and fences worker_2.
    stopped = test_client.post(f"/api/agents/alpha/routine-runs/{run_id}/stop")
    assert stopped.status_code == 200
    assert stopped.json()["status"] == "cancelled"
    assert stopped.json()["worker_id"] is None
    assert stopped.json()["finished_at"] is not None

    # Stopping again is idempotent.
    stopped_again = test_client.post(f"/api/agents/alpha/routine-runs/{run_id}/stop")
    assert stopped_again.status_code == 200
    assert stopped_again.json()["version"] == stopped.json()["version"]

    # Worker_2 can no longer update the cancelled run.
    stale_finish = test_client.put(
        f"/api/agents/alpha/routine-runs/{run_id}",
        json={
            "status": "completed",
            "worker_id": worker_2,
            "expected_version": rec_run["version"],
        },
    )
    assert stale_finish.status_code == 409


# ── Follow-up Async Event Routing onto Routine Runs ──────────────────────────


def test_routine_run_followup_events_wake_completed_run_and_deduplicate(client):
    test_client, _ = client
    worker_id = _register_and_assign(test_client, [("alpha", "Alpha")])

    created = test_client.post(
        "/api/agents/alpha/routine-runs",
        json={
            "source": "routine",
            "routine_title_snapshot": "Update machine",
            "trigger_reason": "scheduled",
            "instructions_snapshot": "Run update check via Work thread.",
        },
    ).json()
    run_id = created["id"]

    claimed = test_client.post(
        "/api/runners/runner-1/routine-runs/claim", json={"worker_id": worker_id}
    ).json()
    completed = test_client.put(
        f"/api/agents/alpha/routine-runs/{run_id}",
        json={
            "status": "completed",
            "worker_id": worker_id,
            "expected_version": claimed["version"],
        },
    ).json()
    assert completed["status"] == "completed"
    assert completed["finished_at"] is not None

    # Async Work thread completion event routes back to this routine run and wakes it!
    event_payload = {
        "idempotency_key": "work-thread-42-settled",
        "kind": "work",
        "content": "Work thread completed with 0 updates needed.",
        "data": {"thread_id": "thread-42", "exit_code": 0},
    }
    woken = test_client.post(
        f"/api/agents/alpha/routine-runs/{run_id}/events", json=event_payload
    )
    assert woken.status_code == 200
    woken_run = woken.json()
    assert woken_run["status"] == "queued"
    assert woken_run["finished_at"] is None
    assert len(woken_run["events"]) == 1
    assert woken_run["events"][0]["consumed_at"] is None
    assert woken_run["transcript"][-1]["role"] == "event"
    assert woken_run["transcript"][-1]["name"] == "work_event"

    # Replaying the same idempotency_key is idempotent.
    replay = test_client.post(
        f"/api/agents/alpha/routine-runs/{run_id}/events", json=event_payload
    )
    assert replay.status_code == 200
    assert replay.json()["version"] == woken_run["version"]
    assert len(replay.json()["events"]) == 1

    # Conflicting payload with same idempotency_key is rejected with 409.
    conflict = test_client.post(
        f"/api/agents/alpha/routine-runs/{run_id}/events",
        json={**event_payload, "content": "Different content"},
    )
    assert conflict.status_code == 409

    # Runner claims the woken run, consumes the event, and completes cleanly.
    reclaimed = test_client.post(
        "/api/runners/runner-1/routine-runs/claim", json={"worker_id": worker_id}
    ).json()
    assert reclaimed["id"] == run_id
    event_id = reclaimed["events"][0]["id"]
    finished = test_client.put(
        f"/api/agents/alpha/routine-runs/{run_id}",
        json={
            "status": "completed",
            "worker_id": worker_id,
            "consume_event_ids": [event_id],
            "append_transcript": [
                {"role": "assistant", "content": "All packages are already current."}
            ],
            "expected_version": reclaimed["version"],
        },
    ).json()
    assert finished["status"] == "completed"
    assert finished["events"][0]["consumed_at"] is not None

    # Cancelled runs reject new follow-up events.
    cancelled_run = test_client.post(
        "/api/agents/alpha/routine-runs",
        json={
            "source": "heartbeat",
            "routine_title_snapshot": "Cancelled HB",
            "trigger_reason": "heartbeat:test",
            "instructions_snapshot": "Check",
        },
    ).json()
    test_client.post(f"/api/agents/alpha/routine-runs/{cancelled_run['id']}/stop")
    rejected = test_client.post(
        f"/api/agents/alpha/routine-runs/{cancelled_run['id']}/events",
        json={"kind": "t3", "content": "Late callback"},
    )
    assert rejected.status_code == 409


# ── Pagination, Filtering, and Unread Failure Acknowledgement ────────────────


def test_routine_runs_pagination_filtering_and_unread_failed_badge(client):
    test_client, _ = client
    worker_id = _register_and_assign(test_client, [("alpha", "Alpha")])

    r_a = test_client.post(
        "/api/agents/alpha/routines",
        json={
            "title": "Routine A",
            "instructions": "Run A",
            "schedule": {
                "kind": "recurring_fixed",
                "cadence": "interval",
                "interval_minutes": 30,
            },
        },
    ).json()

    created_ids = []
    # Create 4 runs: 1 running, 1 completed, 2 failed.
    for idx, (source, routine_id, title, target_status) in enumerate(
        [
            ("routine", r_a["id"], "Routine A", "completed"),
            ("routine", r_a["id"], "Routine A", "failed"),
            ("heartbeat", None, "Heartbeat wake-up", "failed"),
            ("heartbeat", None, "Heartbeat active", "running"),
        ]
    ):
        run = test_client.post(
            "/api/agents/alpha/routine-runs",
            json={
                "source": source,
                "routine_id": routine_id,
                "routine_title_snapshot": title,
                "trigger_reason": f"reason-{idx}",
                "instructions_snapshot": f"Do task {idx}",
            },
        ).json()
        created_ids.append(run["id"])
        claimed = test_client.post(
            "/api/runners/runner-1/routine-runs/claim", json={"worker_id": worker_id}
        ).json()
        assert claimed["id"] == run["id"]
        if target_status != "running":
            updated = test_client.put(
                f"/api/agents/alpha/routine-runs/{run['id']}",
                json={
                    "status": target_status,
                    "worker_id": worker_id,
                    "error": f"boom-{idx}" if target_status == "failed" else None,
                    "expected_version": claimed["version"],
                },
            )
            assert updated.status_code == 200

    # Bucket = running returns only the active run, while unread_failed_count is still 2.
    running_page = test_client.get(
        "/api/agents/alpha/routine-runs", params={"bucket": "running"}
    ).json()
    assert [item["id"] for item in running_page["items"]] == [created_ids[3]]
    assert running_page["total"] == 1
    assert running_page["has_more"] is False
    assert running_page["unread_failed_count"] == 2

    # Bucket = settled is ordered newest-first with opaque keyset cursor pagination.
    page1 = test_client.get(
        "/api/agents/alpha/routine-runs", params={"bucket": "settled", "limit": 2}
    ).json()
    assert page1["total"] == 3
    assert page1["has_more"] is True
    assert isinstance(page1["next_cursor"], str) and page1["next_cursor"]
    assert page1["unread_failed_count"] == 2
    assert [item["id"] for item in page1["items"]] == [created_ids[2], created_ids[1]]

    page2 = test_client.get(
        "/api/agents/alpha/routine-runs",
        params={"bucket": "settled", "limit": 2, "cursor": page1["next_cursor"]},
    ).json()
    assert page2["total"] == 3
    assert page2["has_more"] is False
    assert page2["next_cursor"] is None
    assert [item["id"] for item in page2["items"]] == [created_ids[0]]

    # Filter by routine_id, status, source, and q.
    by_routine = test_client.get(
        "/api/agents/alpha/routine-runs", params={"routine_id": r_a["id"]}
    ).json()
    assert {item["id"] for item in by_routine["items"]} == {
        created_ids[0],
        created_ids[1],
    }

    by_failed_hb = test_client.get(
        "/api/agents/alpha/routine-runs",
        params={"status": "failed", "source": "heartbeat"},
    ).json()
    assert [item["id"] for item in by_failed_hb["items"]] == [created_ids[2]]

    by_query = test_client.get(
        "/api/agents/alpha/routine-runs", params={"q": "boom-1"}
    ).json()
    assert [item["id"] for item in by_query["items"]] == [created_ids[1]]

    # Invalid cursor returns 422.
    bad_cursor = test_client.get(
        "/api/agents/alpha/routine-runs", params={"cursor": "not-an-int"}
    )
    assert bad_cursor.status_code == 422

    # Acknowledge one failed run decrements unread_failed_count; non-failed rejects 409.
    assert (
        test_client.post(
            f"/api/agents/alpha/routine-runs/{created_ids[0]}/acknowledge"
        ).status_code
        == 409
    )
    ack = test_client.post(
        f"/api/agents/alpha/routine-runs/{created_ids[1]}/acknowledge"
    )
    assert ack.status_code == 200
    assert ack.json()["error_seen_at"] is not None
    # Idempotent replay keeps same version.
    ack2 = test_client.post(
        f"/api/agents/alpha/routine-runs/{created_ids[1]}/acknowledge"
    )
    assert ack2.status_code == 200
    assert ack2.json()["version"] == ack.json()["version"]

    after_ack = test_client.get("/api/agents/alpha/routine-runs").json()
    assert after_ack["unread_failed_count"] == 1


# ── Heartbeat State (Durable + Ephemeral Pulse) ──────────────────────────────


def test_heartbeat_durable_state_and_ephemeral_pulse_without_sqlite_writes(client):
    test_client, data_dir = client
    _register_and_assign(test_client, [("alpha", "Alpha")])

    # Missing agent -> 404.
    assert test_client.get("/api/agents/missing/heartbeat").status_code == 404

    initial = test_client.get("/api/agents/alpha/heartbeat")
    assert initial.status_code == 200
    assert initial.json() == {
        "agent_key": "alpha",
        "last_heartbeat_at": None,
        "last_wake_at": None,
        "last_decision_reason": None,
        "updated_at": None,
        "pulsing": False,
        "pulse_until": None,
        "pet_expression": None,
    }

    # Ephemeral pulse updates memory ONLY — zero SQLite writes!
    pulsed = test_client.put(
        "/api/agents/alpha/heartbeat/pulse", json={"pulsing": True, "ttl_seconds": 15}
    )
    assert pulsed.status_code == 200
    assert pulsed.json()["pulsing"] is True
    assert pulsed.json()["pulse_until"] is not None

    with sqlite3.connect(data_dir / "tsuchi.sqlite3") as db:
        row_count = db.execute(
            "SELECT count(*) FROM agent_heartbeat_state WHERE agent_key = ?",
            ("alpha",),
        ).fetchone()[0]
    assert row_count == 0

    # GET exposes active ephemeral pulse.
    reading = test_client.get("/api/agents/alpha/heartbeat").json()
    assert reading["pulsing"] is True
    assert reading["pulse_until"] is not None

    # Clearing pulse via PUT /heartbeat/pulse turns it off immediately.
    cleared = test_client.put(
        "/api/agents/alpha/heartbeat/pulse", json={"pulsing": False}
    )
    assert cleared.status_code == 200
    assert cleared.json()["pulsing"] is False
    assert cleared.json()["pulse_until"] is None

    # Durable heartbeat state updates partially and persists across reloads.
    t1 = utc_now()
    t2 = t1 + timedelta(minutes=1)
    saved1 = test_client.put(
        "/api/agents/alpha/heartbeat",
        json={
            "last_heartbeat_at": t1.isoformat(),
            "last_wake_at": t1.isoformat(),
            "last_decision_reason": "woke_for_followup",
        },
    )
    assert saved1.status_code == 200
    assert saved1.json()["last_decision_reason"] == "woke_for_followup"

    # Second update touches only last_heartbeat_at and preserves last_wake_at!
    test_client.put(
        "/api/agents/alpha/heartbeat/pulse", json={"pulsing": True, "ttl_seconds": 15}
    )
    saved2 = test_client.put(
        "/api/agents/alpha/heartbeat",
        json={
            "last_heartbeat_at": t2.isoformat(),
            "clear_pulse": True,
        },
    )
    assert saved2.status_code == 200
    assert saved2.json()["last_wake_at"] == saved1.json()["last_wake_at"]
    assert saved2.json()["last_decision_reason"] == "woke_for_followup"
    assert saved2.json()["pulsing"] is False

    # Reload from SQLite in a fresh Repository instance.
    reloaded = Repository(data_dir)
    reloaded.initialize()
    persisted = reloaded.get_heartbeat_state("alpha")
    assert persisted.last_decision_reason == "woke_for_followup"
    assert persisted.last_wake_at == t1
    assert persisted.last_heartbeat_at == t2
    assert persisted.pulsing is False


# ── Migration Safety, Export Manifest, and SQLite Backup / Restore ───────────


def test_legacy_database_upgrades_cleanly_on_initialize(tmp_path: Path):
    db_path = tmp_path / "tsuchi.sqlite3"
    with sqlite3.connect(db_path) as db:
        db.executescript("""
            CREATE TABLE agents (
                key TEXT PRIMARY KEY, name TEXT NOT NULL, created_at TEXT NOT NULL
            );
            INSERT INTO agents VALUES ('legacy', 'Legacy Agent', '2026-01-01T00:00:00+00:00');
        """)

    repo = Repository(tmp_path)
    repo.initialize()

    assert repo.get_agent("legacy").name == "Legacy Agent"
    routine = repo.create_routine(
        "legacy",
        AgentRoutineInput(
            title="Migrated routine",
            instructions="Works right after upgrade.",
            schedule=OnceTimerSchedule(duration_seconds=60),
        ),
    )
    assert repo.list_routines("legacy") == [routine]
    assert repo.get_heartbeat_state("legacy").agent_key == "legacy"


def test_export_and_sqlite_backup_restore_preserve_routines_runs_and_heartbeat(
    client, tmp_path: Path
):
    test_client, data_dir = client
    worker_id = _register_and_assign(
        test_client, [("alpha", "Alpha"), ("beta", "Beta")]
    )

    routine = test_client.post(
        "/api/agents/alpha/routines",
        json={
            "title": "Daily summary",
            "instructions": "Summarize the day.",
            "schedule": {
                "kind": "recurring_fixed",
                "cadence": "daily",
                "time_of_day": "18:00",
                "timezone": "UTC",
            },
        },
    ).json()
    test_client.post(
        "/api/agents/beta/routines",
        json={
            "title": "Beta only",
            "instructions": "Never exported with alpha.",
            "schedule": {"kind": "once_timer", "duration_seconds": 600},
        },
    )

    trig = test_client.post(
        f"/api/agents/alpha/routines/{routine['id']}/trigger"
    ).json()
    run_id = trig["run"]["id"]
    claimed = test_client.post(
        "/api/runners/runner-1/routine-runs/claim", json={"worker_id": worker_id}
    ).json()
    test_client.put(
        f"/api/agents/alpha/routine-runs/{run_id}",
        json={
            "status": "completed",
            "worker_id": worker_id,
            "append_transcript": [
                {"role": "assistant", "content": "Summary recorded."}
            ],
            "expected_version": claimed["version"],
        },
    )
    test_client.put(
        "/api/agents/alpha/heartbeat",
        json={
            "last_heartbeat_at": utc_now().isoformat(),
            "last_decision_reason": "quiet",
        },
    )

    # 1) Export ZIP manifest contains alpha's routines, runs, and heartbeat state (not beta's).
    exported = test_client.get("/api/agents/alpha/export")
    assert exported.status_code == 200
    zip_path = tmp_path / "alpha-export.zip"
    zip_path.write_bytes(exported.content)
    with zipfile.ZipFile(zip_path) as archive:
        manifest = ExportManifest.model_validate_json(archive.read("manifest.json"))
    assert [str(item.id) for item in manifest.agent_routines] == [routine["id"]]
    assert [str(item.id) for item in manifest.agent_routine_runs] == [run_id]
    assert manifest.agent_routine_runs[0].transcript[0].content == "Summary recorded."
    assert manifest.heartbeat_state is not None
    assert manifest.heartbeat_state.last_decision_reason == "quiet"
    assert all(item.agent_key == "alpha" for item in manifest.agent_routines)

    # 2) SQLite backup + restore into a fresh data directory preserves everything.
    restored_dir = tmp_path / "restored"
    restored_dir.mkdir()
    with (
        sqlite3.connect(data_dir / "tsuchi.sqlite3") as src,
        sqlite3.connect(restored_dir / "tsuchi.sqlite3") as dst,
    ):
        src.backup(dst)

    restored_repo = Repository(restored_dir)
    restored_repo.initialize()
    restored_routines = restored_repo.list_routines("alpha")
    assert [str(r.id) for r in restored_routines] == [routine["id"]]
    restored_page = restored_repo.list_routine_runs("alpha", bucket="settled")
    assert [str(r.id) for r in restored_page.items] == [run_id]
    assert restored_page.items[0].transcript[0].content == "Summary recorded."
    assert restored_repo.get_heartbeat_state("alpha").last_decision_reason == "quiet"
    # Verify JSON round-trip of exported manifest as well.
    parsed_json = json.loads(manifest.model_dump_json())
    assert ExportManifest.model_validate(parsed_json) == manifest


# ── Review Regression Tests (Fencing, Event Race, Keyset Pagination, Early Trigger) ──


def test_early_manual_trigger_does_not_skip_upcoming_fuzzy_cycle(client):
    test_client, _ = client
    _register_and_assign(test_client, [("alpha", "Alpha")])

    # Schedule a recurring_fuzzy routine targeting 2 hours from now.
    now = utc_now()
    target_time = (now + timedelta(hours=2)).replace(second=0, microsecond=0)
    routine = test_client.post(
        "/api/agents/alpha/routines",
        json={
            "title": "Evening reminder",
            "instructions": "Remind user in the evening.",
            "schedule": {
                "kind": "recurring_fuzzy",
                "cadence": "daily",
                "time_of_day": target_time.strftime("%H:%M"),
                "jitter_minutes": 10,
                "timezone": "UTC",
            },
            "next_run_at": target_time.isoformat(),
        },
    ).json()

    # Manually trigger BEFORE next_run_at; the upcoming occurrence ~2h from now must NOT be skipped to tomorrow!
    triggered = test_client.post(
        f"/api/agents/alpha/routines/{routine['id']}/trigger",
        json={"trigger_reason": "manual"},
    )
    assert triggered.status_code == 200
    next_run_at = datetime.fromisoformat(triggered.json()["routine"]["next_run_at"])
    assert abs((next_run_at - target_time).total_seconds()) <= 10 * 60 + 60


def test_claim_routine_run_refuses_expired_recovery_while_sibling_lease_is_live(client):
    test_client, data_dir = client
    worker_id = _register_and_assign(test_client, [("alpha", "Alpha")])

    routine = test_client.post(
        "/api/agents/alpha/routines",
        json={
            "title": "No overlap routine",
            "instructions": "Run safely.",
            "schedule": {
                "kind": "recurring_fixed",
                "cadence": "interval",
                "interval_minutes": 10,
            },
        },
    ).json()

    # Create two runs referencing the same routine_id (simulating an expired older run alongside a live run).
    r1 = test_client.post(
        "/api/agents/alpha/routine-runs",
        json={
            "source": "routine",
            "routine_id": routine["id"],
            "routine_title_snapshot": "No overlap routine",
            "trigger_reason": "scheduled",
            "instructions_snapshot": "Run 1",
        },
    ).json()
    r2 = test_client.post(
        "/api/agents/alpha/routine-runs",
        json={
            "source": "routine",
            "routine_id": routine["id"],
            "routine_title_snapshot": "No overlap routine",
            "trigger_reason": "scheduled",
            "instructions_snapshot": "Run 2",
        },
    ).json()

    # Claim r1, expire its lease in SQLite, then give r2 a live lease.
    claimed_r1 = test_client.post(
        "/api/runners/runner-1/routine-runs/claim", json={"worker_id": worker_id}
    ).json()
    assert claimed_r1["id"] == r1["id"]

    repo = Repository(data_dir)
    with repo.connect(write=True) as db:
        expired_r1 = repo._routine_run(db, "alpha", claimed_r1["id"]).model_copy(
            update={"lease_expires_at": utc_now() - timedelta(seconds=5)}
        )
        repo._save_routine_run(db, expired_r1)
        live_r2 = repo._routine_run(db, "alpha", UUID(r2["id"])).model_copy(
            update={
                "status": "running",
                "runner_id": "runner-1",
                "worker_id": UUID(worker_id),
                "lease_expires_at": utc_now() + timedelta(minutes=2),
                "started_at": utc_now(),
                "version": 2,
            }
        )
        repo._save_routine_run(db, live_r2)

    # While r2 holds a live lease for the same routine_id, claim_routine_run must NOT reclaim expired r1!
    attempt = test_client.post(
        "/api/runners/runner-1/routine-runs/claim", json={"worker_id": worker_id}
    )
    assert attempt.status_code == 200
    assert attempt.json() is None

    # Once r2 completes, expired r1 becomes claimable cleanly.
    done_r2 = test_client.put(
        f"/api/agents/alpha/routine-runs/{r2['id']}",
        json={
            "status": "completed",
            "worker_id": worker_id,
            "expected_version": 2,
        },
    )
    assert done_r2.status_code == 200
    reclaimed_r1 = test_client.post(
        "/api/runners/runner-1/routine-runs/claim", json={"worker_id": worker_id}
    )
    assert reclaimed_r1.status_code == 200
    assert reclaimed_r1.json()["id"] == r1["id"]


def test_completing_running_routine_with_unconsumed_event_requeues_instead_of_stranding(
    client,
):
    test_client, _ = client
    worker_id = _register_and_assign(test_client, [("alpha", "Alpha")])

    created = test_client.post(
        "/api/agents/alpha/routine-runs",
        json={
            "source": "routine",
            "routine_title_snapshot": "Async handoff",
            "trigger_reason": "scheduled",
            "instructions_snapshot": "Launch work thread and monitor.",
        },
    ).json()
    run_id = created["id"]

    claimed = test_client.post(
        "/api/runners/runner-1/routine-runs/claim", json={"worker_id": worker_id}
    ).json()
    assert claimed["status"] == "running"

    # Follow-up event arrives while the run is actively running.
    ev_resp = test_client.post(
        f"/api/agents/alpha/routine-runs/{run_id}/events",
        json={
            "idempotency_key": "mid-run-event",
            "kind": "work",
            "content": "Work thread asked a clarifying question.",
        },
    )
    assert ev_resp.status_code == 200
    after_ev = ev_resp.json()
    assert after_ev["status"] == "running"
    event_id = after_ev["events"][0]["id"]

    # Active worker reloads latest version and finishes its current turn WITHOUT consuming event_id.
    # Instead of stranding the event in `completed`, Tsuchi must re-queue the run immediately!
    requeued = test_client.put(
        f"/api/agents/alpha/routine-runs/{run_id}",
        json={
            "status": "completed",
            "worker_id": worker_id,
            "expected_version": after_ev["version"],
        },
    )
    assert requeued.status_code == 200
    requeued_body = requeued.json()
    assert requeued_body["status"] == "queued"
    assert requeued_body["worker_id"] is None
    assert requeued_body["runner_id"] is None
    assert requeued_body["lease_expires_at"] is None
    assert requeued_body["finished_at"] is None
    assert requeued_body["events"][0]["consumed_at"] is None

    # Runner claims the re-queued run, consumes event_id, and now completes cleanly!
    reclaimed = test_client.post(
        "/api/runners/runner-1/routine-runs/claim", json={"worker_id": worker_id}
    ).json()
    assert reclaimed["id"] == run_id
    final = test_client.put(
        f"/api/agents/alpha/routine-runs/{run_id}",
        json={
            "status": "completed",
            "worker_id": worker_id,
            "consume_event_ids": [event_id],
            "expected_version": reclaimed["version"],
        },
    ).json()
    assert final["status"] == "completed"
    assert final["finished_at"] is not None
    assert final["events"][0]["consumed_at"] is not None


def test_routine_runs_keyset_pagination_is_stable_under_concurrent_writes_and_rejects_bad_bounds(
    client,
):
    test_client, _ = client
    worker_id = _register_and_assign(test_client, [("alpha", "Alpha")])

    def _complete_run(label: str) -> str:
        r = test_client.post(
            "/api/agents/alpha/routine-runs",
            json={
                "source": "heartbeat",
                "routine_title_snapshot": label,
                "trigger_reason": "heartbeat:test",
                "instructions_snapshot": label,
            },
        ).json()
        c = test_client.post(
            "/api/runners/runner-1/routine-runs/claim", json={"worker_id": worker_id}
        ).json()
        assert c["id"] == r["id"]
        test_client.put(
            f"/api/agents/alpha/routine-runs/{r['id']}",
            json={
                "status": "completed",
                "worker_id": worker_id,
                "expected_version": c["version"],
            },
        )
        return r["id"]

    ids = [_complete_run(f"Run {i}") for i in range(4)]

    # Page 1 returns newest two: [ids[3], ids[2]].
    p1 = test_client.get(
        "/api/agents/alpha/routine-runs", params={"bucket": "settled", "limit": 2}
    ).json()
    assert [item["id"] for item in p1["items"]] == [ids[3], ids[2]]
    assert p1["has_more"] is True
    cursor = p1["next_cursor"]

    # Concurrently settle a brand-new run at the top of Settled before fetching Page 2!
    newest_id = _complete_run("Run 4 concurrent")
    assert newest_id not in ids

    # Keyset cursor returns [ids[1], ids[0]] with ZERO duplicates and ZERO skipped items!
    p2 = test_client.get(
        "/api/agents/alpha/routine-runs",
        params={"bucket": "settled", "limit": 2, "cursor": cursor},
    ).json()
    assert [item["id"] for item in p2["items"]] == [ids[1], ids[0]]
    assert p2["has_more"] is False
    assert p2["next_cursor"] is None
    assert p2["total"] == 5

    # Wrong-direction cursor (settled DESC cursor passed to running ASC bucket) -> 422.
    wrong_dir = test_client.get(
        "/api/agents/alpha/routine-runs",
        params={"bucket": "running", "cursor": cursor},
    )
    assert wrong_dir.status_code == 422

    # Combining cursor with non-zero offset -> 422.
    both = test_client.get(
        "/api/agents/alpha/routine-runs",
        params={"bucket": "settled", "cursor": cursor, "offset": 2},
    )
    assert both.status_code == 422

    # Oversized offset values return 422 instead of SQLite OverflowError (500).
    for bad_offset in (1_000_001, 10**20):
        resp = test_client.get(
            "/api/agents/alpha/routine-runs", params={"offset": bad_offset}
        )
        assert resp.status_code == 422


def test_assigned_runner_worker_check_parses_datetime_with_non_utc_offset(
    tmp_path: Path,
):
    repo = Repository(tmp_path)
    repo.initialize()
    repo.create_agent(AgentInput(key="alpha", name="Alpha"))
    worker_id = uuid4()
    repo.register_runner("runner-1", worker_id)
    repo.assign_runner("runner-1", worker_id)

    # Store lease_expires_at using a +02:00 offset that is still in the future (lexicographically
    # different from UTC string, verifying true parsed datetime comparison).
    future_plus_two = (utc_now() + timedelta(minutes=5)).astimezone(UTC) + timedelta(
        hours=2
    )
    iso_plus_two = future_plus_two.strftime("%Y-%m-%dT%H:%M:%S+02:00")
    with repo.connect(write=True) as db:
        db.execute(
            "UPDATE runners SET lease_expires_at = ? WHERE runner_id = ?",
            (iso_plus_two, "runner-1"),
        )
        assert repo._assigned_runner_for_worker(db, "alpha", worker_id) == "runner-1"

        # Now store an expired timestamp formatted with -05:00 offset (even if wall clock differs).
        past_minus_five = (utc_now() - timedelta(minutes=5)).astimezone(
            UTC
        ) - timedelta(hours=5)
        iso_minus_five = past_minus_five.strftime("%Y-%m-%dT%H:%M:%S-05:00")
        db.execute(
            "UPDATE runners SET lease_expires_at = ? WHERE runner_id = ?",
            (iso_minus_five, "runner-1"),
        )
        with pytest.raises(StorageError, match="not owned"):
            repo._assigned_runner_for_worker(db, "alpha", worker_id)
