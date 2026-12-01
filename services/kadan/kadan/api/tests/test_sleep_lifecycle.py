"""Model-free unit tests for Sleep & Dreaming v1 lifecycle, wind-down, queuing, and wake-up."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

from kadan.api.pydantic_models.agent_runs import AgentRun
from kadan.api.pydantic_models.dreaming import (
    AgentDreamRun,
    AgentDreamRunCreate,
    AgentDreamRunInterrupt,
    AgentDreamRunPage,
    AgentDreamSettings,
    AgentDreamSettingsUpdate,
)
from kadan.api.pydantic_models.resources import Message
from kadan.api.pydantic_models.routines import AgentHeartbeatState, RoutineRun
from kadan.api.sleep_schedule import (
    compute_deferred_bedtime,
    detect_missed_sleep_window,
    evaluate_sleep_state,
    is_morning_framed_message,
    was_created_during_sleep,
)
from kadan.runner.heartbeat import AgentHeartbeat
from kadan.runner.routine_runs import EXCLUDED_ROUTINE_TOOL_NAMES, RoutineRuns
from kadan.runner.service import AgentRunner
from kadan.runner.sleep_lifecycle import (
    SleepLifecycleManager,
    build_drowsy_wind_down_cue,
    build_wake_up_greeting_cue,
)
from kadan.runner.tools import ALL_TOOLS, GROUP_CHAT_TOOLS_BY_NAME, SLEEP_TOOLS_BY_NAME
from kadan.runner.tools.sleep import (
    AdjustSleepScheduleArguments,
    DeferBedtimeTonightArguments,
    adjust_sleep_schedule,
    defer_bedtime_tonight,
)


def _settings(
    *,
    enabled: bool = True,
    sleep_time: str = "23:00",
    wake_time: str = "07:00",
    timezone: str | None = "UTC",
    deferred_until: datetime | None = None,
    woken_early_until: datetime | None = None,
    created_at: datetime | None = None,
    version: int = 1,
) -> AgentDreamSettings:
    ts = created_at or datetime(2026, 1, 1, 0, 0, tzinfo=UTC)
    return AgentDreamSettings(
        agent_key="kadan",
        enabled=enabled,
        sleep_time=sleep_time,
        wake_time=wake_time,
        timezone=timezone,
        deferred_until=deferred_until,
        woken_early_until=woken_early_until,
        version=version,
        created_at=ts,
        updated_at=ts,
    )


# ── Sleep Window, Midnight Wraparound, DST & Cutoff Math ─────────────────────


def test_sleep_window_midnight_spanning_and_hard_cutoff():
    settings = _settings(sleep_time="23:00", wake_time="07:00", timezone="UTC")

    # Disabled always returns awake.
    assert (
        evaluate_sleep_state(
            _settings(enabled=False), now=datetime(2026, 12, 1, 2, 0, tzinfo=UTC)
        ).phase
        == "awake"
    )

    # 22:00 -> awake (60 min before 23:00).
    st_awake = evaluate_sleep_state(
        settings, now=datetime(2026, 12, 1, 22, 0, tzinfo=UTC)
    )
    assert st_awake.phase == "awake"
    assert st_awake.next_bedtime_at == datetime(2026, 12, 1, 23, 0, tzinfo=UTC)

    # 22:30 -> drowsy (30 min before 23:00, within 40-min lead).
    st_drowsy = evaluate_sleep_state(
        settings, now=datetime(2026, 12, 1, 22, 30, tzinfo=UTC)
    )
    assert st_drowsy.phase == "drowsy"
    assert st_drowsy.minutes_until_bedtime == 30

    # 23:00 -> sleeping, cutoff at 06:58 next day.
    st_sleep_start = evaluate_sleep_state(
        settings, now=datetime(2026, 12, 1, 23, 0, tzinfo=UTC)
    )
    assert st_sleep_start.phase == "sleeping"
    assert st_sleep_start.sleep_window_start == datetime(2026, 12, 1, 23, 0, tzinfo=UTC)
    assert st_sleep_start.sleep_window_end == datetime(2026, 12, 2, 7, 0, tzinfo=UTC)
    assert st_sleep_start.dream_cutoff_at == datetime(2026, 12, 2, 6, 58, tzinfo=UTC)
    assert st_sleep_start.past_dream_cutoff is False

    # 03:15 after midnight -> still sleeping in the same window.
    st_mid = evaluate_sleep_state(
        settings, now=datetime(2026, 12, 2, 3, 15, tzinfo=UTC)
    )
    assert st_mid.phase == "sleeping"
    assert st_mid.sleep_window_start == datetime(2026, 12, 1, 23, 0, tzinfo=UTC)

    # 06:58:30 -> still sleeping for chat, but past hard dreaming cutoff.
    st_cutoff = evaluate_sleep_state(
        settings, now=datetime(2026, 12, 2, 6, 58, 30, tzinfo=UTC)
    )
    assert st_cutoff.phase == "sleeping"
    assert st_cutoff.past_dream_cutoff is True

    # 07:00 sharp -> awake cleanly.
    st_wake = evaluate_sleep_state(
        settings, now=datetime(2026, 12, 2, 7, 0, tzinfo=UTC)
    )
    assert st_wake.phase == "awake"
    assert st_wake.next_bedtime_at == datetime(2026, 12, 2, 23, 0, tzinfo=UTC)


def test_sleep_window_dst_spring_forward_fall_back_and_fixed_offsets():
    # Spring forward in America/New_York: 2026-03-08 02:00 EST -> 03:00 EDT.
    ny = _settings(sleep_time="23:00", wake_time="07:00", timezone="America/New_York")
    # 2026-03-07 23:00 EST == 2026-03-08 04:00 UTC; 2026-03-08 07:00 EDT == 2026-03-08 11:00 UTC (7h).
    spring_state = evaluate_sleep_state(ny, now=datetime(2026, 3, 8, 6, 30, tzinfo=UTC))
    assert spring_state.phase == "sleeping"
    assert spring_state.sleep_window_start == datetime(2026, 3, 8, 4, 0, tzinfo=UTC)
    assert spring_state.sleep_window_end == datetime(2026, 3, 8, 11, 0, tzinfo=UTC)
    assert spring_state.sleep_window_end - spring_state.sleep_window_start == timedelta(
        hours=7
    )

    # Fall back in America/New_York: 2026-11-01 02:00 EDT -> 01:00 EST.
    # 2026-10-31 23:00 EDT == 2026-11-01 03:00 UTC; 2026-11-01 07:00 EST == 2026-11-01 12:00 UTC (9h).
    fall_state = evaluate_sleep_state(ny, now=datetime(2026, 11, 1, 6, 30, tzinfo=UTC))
    assert fall_state.phase == "sleeping"
    assert fall_state.sleep_window_start == datetime(2026, 11, 1, 3, 0, tzinfo=UTC)
    assert fall_state.sleep_window_end == datetime(2026, 11, 1, 12, 0, tzinfo=UTC)
    assert fall_state.sleep_window_end - fall_state.sleep_window_start == timedelta(
        hours=9
    )

    # Fixed offset (-05:00) and same-day window (13:00 -> 15:00).
    daytime = _settings(sleep_time="13:00", wake_time="15:00", timezone="-05:00")
    nap = evaluate_sleep_state(daytime, now=datetime(2026, 6, 1, 19, 0, tzinfo=UTC))
    assert nap.phase == "sleeping"
    assert nap.sleep_window_start == datetime(2026, 6, 1, 18, 0, tzinfo=UTC)
    assert nap.sleep_window_end == datetime(2026, 6, 1, 20, 0, tzinfo=UTC)


def test_deferred_bedtime_and_early_wake_window_math():
    # Deferring 20 minutes at 22:50 shifts tonight's bedtime to 23:20.
    base = _settings(sleep_time="23:00", wake_time="07:00", timezone="UTC")
    defer_target = compute_deferred_bedtime(
        base, minutes=20, now=datetime(2026, 12, 1, 22, 50, tzinfo=UTC)
    )
    assert defer_target == datetime(2026, 12, 1, 23, 20, tzinfo=UTC)

    deferred = _settings(
        sleep_time="23:00",
        wake_time="07:00",
        timezone="UTC",
        deferred_until=defer_target,
    )
    # At 23:05, still drowsy (not sleeping yet).
    st_2305 = evaluate_sleep_state(
        deferred, now=datetime(2026, 12, 1, 23, 5, tzinfo=UTC)
    )
    assert st_2305.phase == "drowsy"
    assert st_2305.deferred is True
    assert st_2305.minutes_until_bedtime == 15

    # At 23:20, now sleeping!
    st_2320 = evaluate_sleep_state(
        deferred, now=datetime(2026, 12, 1, 23, 20, tzinfo=UTC)
    )
    assert st_2320.phase == "sleeping"
    assert st_2320.deferred is True
    assert st_2320.sleep_window_start == datetime(2026, 12, 1, 23, 0, tzinfo=UTC)
    assert st_2320.effective_sleep_start == datetime(2026, 12, 1, 23, 20, tzinfo=UTC)

    # Early wake suppresses the remainder of this window only.
    woken = _settings(
        sleep_time="23:00",
        wake_time="07:00",
        timezone="UTC",
        woken_early_until=datetime(2026, 12, 2, 7, 0, tzinfo=UTC),
    )
    assert (
        evaluate_sleep_state(woken, now=datetime(2026, 12, 2, 3, 0, tzinfo=UTC)).phase
        == "awake"
    )
    assert (
        evaluate_sleep_state(
            woken, now=datetime(2026, 12, 2, 3, 0, tzinfo=UTC)
        ).woken_early
        is True
    )
    # Next night sleeps normally again.
    assert (
        evaluate_sleep_state(woken, now=datetime(2026, 12, 2, 23, 15, tzinfo=UTC)).phase
        == "sleeping"
    )


# ── Offline Missed Night & No Daytime Catch-Up ───────────────────────────────


def test_offline_missed_night_detection_and_recording():
    settings = _settings(
        sleep_time="23:00",
        wake_time="07:00",
        timezone="UTC",
        created_at=datetime(2026, 12, 1, 10, 0, tzinfo=UTC),
    )
    morning = datetime(2026, 12, 2, 9, 30, tzinfo=UTC)

    # Computer was off all night (23:00-07:00) -> detected as missed window, phase stays awake.
    assert evaluate_sleep_state(settings, now=morning).phase == "awake"
    missed = detect_missed_sleep_window(settings, [], now=morning)
    assert missed == (
        datetime(2026, 12, 1, 23, 0, tzinfo=UTC),
        datetime(2026, 12, 2, 7, 0, tzinfo=UTC),
    )

    # Once recorded (skipped or completed), it is not reported again.
    existing = AgentDreamRun(
        id=uuid4(),
        agent_key="kadan",
        sleep_window_start=missed[0],
        sleep_window_end=missed[1],
        status="skipped",
        skip_reason="computer_offline",
        version=1,
        created_at=morning,
        updated_at=morning,
    )
    assert detect_missed_sleep_window(settings, [existing], now=morning) is None

    # Settings created AFTER the previous window ended must not fabricate an offline skip.
    newly_enabled = _settings(
        sleep_time="23:00",
        wake_time="07:00",
        timezone="UTC",
        created_at=datetime(2026, 12, 2, 9, 0, tzinfo=UTC),
    )
    assert detect_missed_sleep_window(newly_enabled, [], now=morning) is None

    # SleepLifecycleManager records the skipped run via DreamingClient.
    created_payloads: list[AgentDreamRunCreate] = []

    class FakeDreaming:
        async def get_settings(self, key: str):
            return settings

        async def list_runs(self, key: str, **kwargs):
            return AgentDreamRunPage(items=[], total=0)

        async def create_run(self, key: str, payload: AgentDreamRunCreate):
            created_payloads.append(payload)
            return existing

    services = SimpleNamespace(dreaming=FakeDreaming())
    manager = SleepLifecycleManager(services)  # type: ignore[arg-type]
    recorded = asyncio.run(manager.record_missed_night_if_needed("kadan", now=morning))
    assert recorded is not None
    assert len(created_payloads) == 1
    assert created_payloads[0].status == "skipped"
    assert created_payloads[0].skip_reason == "computer_offline"


# ── Drowsy Cue & Natural Wake-Up Greeting Framing ────────────────────────────


def test_morning_framing_detection_and_wake_up_cues():
    assert is_morning_framed_message("When you wake up could you summarize this?")
    assert is_morning_framed_message("No rush, check this tomorrow morning!")
    assert is_morning_framed_message("Once you're awake let's review the PR.")
    assert not is_morning_framed_message("Hey, can you check my deploy right now?")

    drowsy_state = evaluate_sleep_state(
        _settings(sleep_time="23:00", wake_time="07:00", timezone="UTC"),
        now=datetime(2026, 12, 1, 22, 40, tzinfo=UTC),
    )
    drowsy_cue = build_drowsy_wind_down_cue(drowsy_state)
    assert drowsy_cue is not None
    assert "20 minutes" in drowsy_cue
    assert "defer_bedtime_tonight" in drowsy_cue
    assert "adjust_sleep_schedule" in drowsy_cue

    # Ordinary overnight message -> natural apology/acknowledgment cue.
    normal_msg = Message(
        id=uuid4(),
        role="user",
        content="Hey are you there?",
        created_at=datetime(2026, 12, 2, 1, 0, tzinfo=UTC),
    )
    normal_cue = build_wake_up_greeting_cue(
        [normal_msg], woken_early=False, wake_time_local="7:00 AM"
    )
    assert "just woke up" in normal_cue.lower()
    assert "skip any apology" not in normal_cue.lower()

    # Morning-framed message -> explicitly skip apology.
    morning_msg = Message(
        id=uuid4(),
        role="user",
        content="When you wake up, could you check my notes?",
        created_at=datetime(2026, 12, 2, 1, 0, tzinfo=UTC),
    )
    morning_cue = build_wake_up_greeting_cue(
        [morning_msg], woken_early=False, wake_time_local="7:00 AM"
    )
    assert "skip any apology" in morning_cue.lower()

    # Early wake -> acknowledges being woken early.
    early_cue = build_wake_up_greeting_cue([normal_msg], woken_early=True)
    assert "woke you up early" in early_cue.lower()

    # was_created_during_sleep detects overnight queued message even after morning wake.
    settings = _settings(sleep_time="23:00", wake_time="07:00", timezone="UTC")
    assert was_created_during_sleep(
        settings,
        datetime(2026, 12, 2, 2, 0, tzinfo=UTC),
        now=datetime(2026, 12, 2, 7, 1, tzinfo=UTC),
    )
    assert not was_created_during_sleep(
        settings,
        datetime(2026, 12, 2, 10, 0, tzinfo=UTC),
        now=datetime(2026, 12, 2, 10, 1, tzinfo=UTC),
    )


# ── Chat Tools: defer_bedtime_tonight & adjust_sleep_schedule ────────────────


def test_sleep_chat_tools_defer_and_adjust_schedule():
    assert set(SLEEP_TOOLS_BY_NAME) == {
        "defer_bedtime_tonight",
        "adjust_sleep_schedule",
    }
    assert set(SLEEP_TOOLS_BY_NAME).issubset({tool.name for tool in ALL_TOOLS})
    assert set(SLEEP_TOOLS_BY_NAME).isdisjoint(GROUP_CHAT_TOOLS_BY_NAME)
    assert set(SLEEP_TOOLS_BY_NAME).issubset(EXCLUDED_ROUTINE_TOOL_NAMES)

    state_box = {
        "settings": _settings(sleep_time="23:00", wake_time="07:00", timezone="UTC")
    }

    class FakeDreaming:
        async def get_settings(self, key: str):
            return state_box["settings"]

        async def update_settings(self, key: str, patch: AgentDreamSettingsUpdate):
            cur = state_box["settings"]
            data = cur.model_dump()
            for field in patch.model_fields_set - {"expected_version"}:
                data[field] = getattr(patch, field)
            data["version"] = cur.version + 1
            data["updated_at"] = datetime.now(UTC)
            updated = AgentDreamSettings.model_validate(data)
            state_box["settings"] = updated
            return updated

    conv = SimpleNamespace(
        runs=SimpleNamespace(services=SimpleNamespace(dreaming=FakeDreaming())),
        run=SimpleNamespace(agent_key="kadan"),
    )

    defer_res = asyncio.run(
        defer_bedtime_tonight.ainvoke(
            DeferBedtimeTonightArguments(minutes=25).model_dump(),
            config={"configurable": {"conversation": conv}},
        )
    )
    assert defer_res["updated"] is True
    assert state_box["settings"].deferred_until is not None
    assert state_box["settings"].sleep_time == "23:00"

    adj_res = asyncio.run(
        adjust_sleep_schedule.ainvoke(
            AdjustSleepScheduleArguments(
                sleep_time="01:00", wake_time="08:30", clear_deferral=True
            ).model_dump(),
            config={"configurable": {"conversation": conv}},
        )
    )
    assert adj_res["updated"] is True
    assert state_box["settings"].sleep_time == "01:00"
    assert state_box["settings"].wake_time == "08:30"
    assert state_box["settings"].deferred_until is None


# ── Queued Overnight Chat, Early Wake Preemption & Routine Coexistence ───────


def test_runner_holds_queued_chat_while_sleeping_and_releases_on_early_wake():
    now_sleep = datetime(2026, 12, 2, 2, 0, tzinfo=UTC)
    sleep_start = datetime(2026, 12, 1, 23, 0, tzinfo=UTC)
    sleep_end = datetime(2026, 12, 2, 7, 0, tzinfo=UTC)
    state_box = {
        "settings": _settings(
            sleep_time="23:00", wake_time="07:00", timezone="UTC", version=1
        ),
        "dream_run": AgentDreamRun(
            id=uuid4(),
            agent_key="kadan",
            sleep_window_start=sleep_start,
            sleep_window_end=sleep_end,
            status="running",
            current_stage="web_research",
            worker_id=uuid4(),
            lease_expires_at=now_sleep + timedelta(seconds=60),
            version=1,
            created_at=sleep_start,
            updated_at=now_sleep,
        ),
        "expressions": [],
        "preempted_dream": [],
    }

    class FakeDreaming:
        async def get_settings(self, key: str):
            return state_box["settings"]

        async def update_settings(self, key: str, patch: AgentDreamSettingsUpdate):
            cur = state_box["settings"]
            data = cur.model_dump()
            for field in patch.model_fields_set - {"expected_version"}:
                data[field] = getattr(patch, field)
            data["version"] = cur.version + 1
            updated = AgentDreamSettings.model_validate(data)
            state_box["settings"] = updated
            return updated

        async def list_runs(self, key: str, status=None, limit=50, cursor=None):
            dr = state_box["dream_run"]
            items = [dr] if (status is None or dr.status == status) else []
            return AgentDreamRunPage(items=items, total=len(items))

        async def interrupt_run(
            self, key: str, run_id, value: AgentDreamRunInterrupt | None = None
        ):
            dr = state_box["dream_run"]
            updated = dr.model_copy(
                update={
                    "status": "interrupted",
                    "worker_id": None,
                    "lease_expires_at": None,
                    "version": dr.version + 1,
                }
            )
            state_box["dream_run"] = updated
            return updated

    class FakeRoutines:
        async def put_pet_expression(self, key: str, expr):
            state_box["expressions"].append((key, expr.state, expr.source))

    queued_run = AgentRun(
        id=uuid4(),
        agent_key="kadan",
        conversation_id=uuid4(),
        trigger_message_id=uuid4(),
        status="queued",
        version=1,
        created_at=now_sleep,
        updated_at=now_sleep,
    )

    services = SimpleNamespace(
        dreaming=FakeDreaming(),
        routines=FakeRoutines(),
    )
    sleep_mgr = SleepLifecycleManager(
        services,  # type: ignore[arg-type]
        on_wake_early=lambda key: state_box["preempted_dream"].append(key),
    )

    # While sleeping, queued primary-chat run is held cleanly.
    assert (
        asyncio.run(sleep_mgr.should_hold_chat_run(queued_run, now=now_sleep)) is True
    )

    # Clicking "Wake up early" interrupts active dream run, sets woken_early_until,
    # emits "startled" pet expression, and immediately unblocks the queued chat run.
    after_wake = asyncio.run(sleep_mgr.wake_up_early("kadan", now=now_sleep))
    assert after_wake.phase == "awake"
    assert after_wake.woken_early is True
    assert state_box["preempted_dream"] == ["kadan"]
    assert state_box["dream_run"].status == "interrupted"
    assert state_box["settings"].woken_early_until == sleep_end
    assert ("kadan", "startled", "sleep") in state_box["expressions"]
    assert (
        asyncio.run(sleep_mgr.should_hold_chat_run(queued_run, now=now_sleep)) is False
    )

    # Confirm AgentRunner.reconcile() holds queued chat runs when sleep_mgr returns True.
    processed: list[str] = []
    owner = uuid4()

    async def fake_process(run: AgentRun):
        processed.append(str(run.id))

    runner_services = SimpleNamespace(
        runs=SimpleNamespace(owner=owner, process=fake_process),
        sleep=SimpleNamespace(
            should_hold_chat_run=AsyncMock(return_value=True),
            reconcile_agents=AsyncMock(),
        ),
        json_request=AsyncMock(
            side_effect=[
                {},
                {
                    "runner_id": "runner-1",
                    "worker_id": str(owner),
                    "capacity": 5,
                    "lease_expires_at": (
                        datetime.now(UTC) + timedelta(seconds=60)
                    ).isoformat(),
                    "agent_keys": ["kadan"],
                },
                [queued_run.model_dump(mode="json")],
            ]
        ),
    )
    runner = AgentRunner(
        runner_services,  # type: ignore[arg-type]
        SimpleNamespace(id="runner-1", capacity=5),  # type: ignore[arg-type]
    )
    asyncio.run(runner.reconcile())
    assert runner.work == {}
    assert processed == []


def test_heartbeat_pauses_while_sleeping_and_routines_preempt_dreaming():
    # 1. AgentHeartbeat skips sleeping agents without calling Hikari Decisions.
    now_sleep = datetime(2026, 12, 2, 2, 0, tzinfo=UTC)
    sleep_settings = _settings(sleep_time="23:00", wake_time="07:00", timezone="UTC")

    hb_services = SimpleNamespace(
        client=MagicMock(),
        settings=SimpleNamespace(hikari_url="http://hikari.local"),
        inference_status=AsyncMock(return_value=SimpleNamespace(state="ready")),
        json_request=AsyncMock(return_value=[]),
        routines=SimpleNamespace(
            get_heartbeat_state=AsyncMock(
                return_value=AgentHeartbeatState(agent_key="kadan")
            ),
        ),
        dreaming=SimpleNamespace(get_settings=AsyncMock(return_value=sleep_settings)),
    )
    hb_services.sleep = SleepLifecycleManager(hb_services)  # type: ignore[arg-type]
    heartbeat = AgentHeartbeat(hb_services)  # type: ignore[arg-type]
    heartbeat.set_agent_keys_provider(lambda: ("kadan",))
    heartbeat.inference.evaluate_decisions = AsyncMock(
        side_effect=AssertionError("Heartbeat must not evaluate while sleeping")
    )

    evaluated = asyncio.run(heartbeat.tick(now=now_sleep))
    assert evaluated == 0
    heartbeat.inference.evaluate_decisions.assert_not_called()

    # 2. Scheduled RoutineRuns execute during sleep and preempt active Dreaming.
    preempted = []
    owner = uuid4()
    routine_run = RoutineRun(
        id=uuid4(),
        agent_key="kadan",
        source="routine",
        routine_id=uuid4(),
        routine_title_snapshot="Nightly Backup Check",
        trigger_reason="scheduled",
        instructions_snapshot="Check backup.",
        status="running",
        runner_id="runner-1",
        worker_id=owner,
        lease_expires_at=datetime.now(UTC) + timedelta(seconds=60),
        version=1,
        created_at=now_sleep,
        updated_at=now_sleep,
    )
    rt_services = SimpleNamespace(
        client=MagicMock(),
        settings=SimpleNamespace(hikari_url="http://hikari.local"),
        routines=SimpleNamespace(
            update_routine_run=AsyncMock(return_value=routine_run)
        ),
        dreaming_runner=SimpleNamespace(preempt=lambda: preempted.append("preempted")),
    )
    routine_runs = RoutineRuns(rt_services, owner=owner)  # type: ignore[arg-type]
    routine_runs.advance = AsyncMock(return_value=None)  # type: ignore[method-assign]

    async def _stay_alive(_run):
        await asyncio.sleep(60)

    routine_runs.renew_lease = _stay_alive  # type: ignore[method-assign]
    asyncio.run(routine_runs.process(routine_run))
    assert preempted == ["preempted"]
    routine_runs.advance.assert_awaited_once()


def test_build_turn_sleep_cue_for_drowsy_and_waking_turns():
    settings = _settings(sleep_time="23:00", wake_time="07:00", timezone="UTC")
    services = SimpleNamespace(
        dreaming=SimpleNamespace(get_settings=AsyncMock(return_value=settings))
    )
    manager = SleepLifecycleManager(services)  # type: ignore[arg-type]

    # 1. Drowsy turn receives wind-down cue.
    drowsy_now = datetime(2026, 12, 1, 22, 35, tzinfo=UTC)
    drowsy_msg = Message(
        id=uuid4(), role="user", content="What's up?", created_at=drowsy_now
    )
    drowsy_run = AgentRun(
        id=uuid4(),
        agent_key="kadan",
        conversation_id=uuid4(),
        trigger_message_id=drowsy_msg.id,
        status="running",
        owner_id=uuid4(),
        lease_expires_at=drowsy_now + timedelta(seconds=60),
        version=1,
        created_at=drowsy_now,
        updated_at=drowsy_now,
    )
    cue = asyncio.run(
        manager.build_turn_sleep_cue("kadan", drowsy_run, [drowsy_msg], now=drowsy_now)
    )
    assert cue is not None
    assert "Sleep wind-down context" in cue

    # 2. Morning wake turn for message sent at 02:00 with "When you wake up" skips apology.
    night_ts = datetime(2026, 12, 2, 2, 0, tzinfo=UTC)
    wake_now = datetime(2026, 12, 2, 7, 1, tzinfo=UTC)
    queued_msg = Message(
        id=uuid4(),
        role="user",
        content="When you wake up, remind me to call Mom.",
        created_at=night_ts,
    )
    wake_run = AgentRun(
        id=uuid4(),
        agent_key="kadan",
        conversation_id=uuid4(),
        trigger_message_id=queued_msg.id,
        status="running",
        owner_id=uuid4(),
        lease_expires_at=wake_now + timedelta(seconds=60),
        version=1,
        created_at=night_ts,
        updated_at=wake_now,
    )
    wake_cue = asyncio.run(
        manager.build_turn_sleep_cue("kadan", wake_run, [queued_msg], now=wake_now)
    )
    assert wake_cue is not None
    assert "skip any apology" in wake_cue.lower()
