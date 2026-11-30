from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

from tsuchi import routes
from tsuchi.models import (
    AgentHeartbeatState,
    AgentHeartbeatStateUpdate,
    AgentRunState,
    WorkPendingRequest,
)
from tsuchi.pet_expression import PetExpressionState


def make_routes(monkeypatch):
    now = Mock(return_value=datetime(2026, 1, 1, tzinfo=UTC))
    monkeypatch.setattr(routes, "utc_now", now)
    # There is no write method on this repository fake for status projection or
    # the expression endpoints to call.
    repo = SimpleNamespace(
        get_agent=Mock(),
        get_heartbeat_state=lambda key: AgentHeartbeatState(agent_key=key),
    )
    endpoints = {
        route.endpoint.__name__: route.endpoint
        for route in routes.create_router(repo, Mock()).routes
    }
    return endpoints, now, repo


def test_precedence_clear_and_expiry_on_snapshot(monkeypatch):
    endpoints, clock, _ = make_routes(monkeypatch)
    key = "nova"
    start = clock()
    conversation = uuid4()

    def put(state, source, set_at=start):
        return endpoints["put_pet_expression"](
            key,
            PetExpressionState(
                state=state,
                source=source,
                intensity=1,
                set_at=set_at,
                expires_at=set_at + timedelta(seconds=3),
                conversation_id=conversation,
            ),
        )

    assert put("startled", "heartbeat").state == "startled"
    assert put("happy", "decision").state == "happy"
    assert put("startled", "heartbeat").state == "happy"
    assert put("reading", "activity").state == "reading"
    assert put("happy", "decision").state == "reading"
    assert put("dreaming", "sleep").state == "dreaming"
    assert put("writing", "activity").state == "dreaming"
    snapshot = endpoints["get_heartbeat_state"](key)
    assert snapshot.pet_expression.state == "dreaming"
    assert snapshot.pet_expression.conversation_id == conversation
    endpoints["delete_pet_expression"](key)
    assert put("happy", "decision").state == "happy"
    assert put("sad", "decision", start - timedelta(seconds=1)).state == "happy"
    clock.return_value = start + timedelta(seconds=3)
    assert endpoints["get_heartbeat_state"](key).pet_expression is None
    assert endpoints["get_pet_expression"](key) is None


def test_lifecycle_hooks_publish_deterministic_expressions(monkeypatch):
    endpoints, clock, repo = make_routes(monkeypatch)
    key = "nova"
    thread_id, run_id, conversation_id = uuid4(), uuid4(), uuid4()
    read = endpoints["get_pet_expression"]

    repo.update_heartbeat_state = lambda key, update: AgentHeartbeatState(
        agent_key=key, last_wake_at=update.last_wake_at
    )
    endpoints["update_heartbeat_state"](
        key, AgentHeartbeatStateUpdate(last_wake_at=clock())
    )
    assert (read(key).state, read(key).source) == ("startled", "heartbeat")

    pending = WorkPendingRequest(id="approval", kind="approval", prompt="Continue?")
    thread = SimpleNamespace(
        origin_agent_key=key,
        origin_conversation_id=conversation_id,
        pending_requests=[pending],
    )
    repo.upsert_work_pending_request = Mock(return_value=thread)
    endpoints["upsert_work_pending_request"](thread_id, pending)
    assert (read(key).state, read(key).source) == ("startled", "activity")
    assert read(key).conversation_id == conversation_id

    repo.get_work_thread = Mock(return_value=thread)
    completed = SimpleNamespace(status="completed", thread_id=thread_id)
    repo.update_work_run = Mock(return_value=completed)
    endpoints["update_work_run"](run_id, completed)
    assert read(key).state == "happy"

    repo.update_routine_run = Mock(return_value=completed)
    endpoints["update_routine_run"](key, run_id, completed)
    assert read(key).state == "proud"


def test_decision_put_rejects_a_superseded_chat_run(monkeypatch):
    endpoints, clock, repo = make_routes(monkeypatch)
    key = "nova"
    old_run, active_run = uuid4(), uuid4()
    claim = AgentRunState(
        status="running",
        owner_id=uuid4(),
        lease_expires_at=clock() + timedelta(minutes=1),
    )
    value = SimpleNamespace(
        model_dump=lambda **_: claim.model_dump(),
        expected_version=1,
        worker_id=claim.owner_id,
    )
    repo.update_run = Mock(
        return_value=SimpleNamespace(
            id=active_run,
            status="running",
            trigger_message_id=uuid4(),
            created_at=clock(),
        )
    )
    endpoints["update_run"](key, active_run, value)
    expression = PetExpressionState(
        state="happy",
        source="decision",
        intensity=2,
        set_at=clock(),
        expires_at=clock() + timedelta(seconds=7),
    )
    assert endpoints["put_pet_expression"](key, expression, old_run) is None
    assert endpoints["put_pet_expression"](key, expression, active_run) == expression
