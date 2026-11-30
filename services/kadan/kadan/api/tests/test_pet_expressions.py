import asyncio
import json
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest

from kadan.api.pydantic_models.agent_runs import AgentRun, RunMessage
from kadan.runner.agent_inference import AgentInference
from kadan.runner.pet_expressions import PetExpressions, parse_expression


def answers(emotion="happy", score=2):
    return [
        {"key": "emotion", "type": "Choice", "value": emotion},
        {"key": "intensity", "type": "Score", "value": score},
    ]


def run():
    now = datetime.now(UTC)
    return AgentRun(
        id=uuid4(),
        agent_key="nova",
        conversation_id=uuid4(),
        transcript=[RunMessage(role="user", content="u" * 10000)],
        version=1,
        created_at=now,
        updated_at=now,
    )


def services():
    return SimpleNamespace(
        routines=SimpleNamespace(put_pet_expression=AsyncMock()),
        agent_persona=AsyncMock(return_value=SimpleNamespace(markdown="p" * 10000)),
    )


@pytest.mark.parametrize(
    ("response", "expected"),
    [
        (answers("neutral"), None),
        (answers(score=0), None),
        (answers(score=0.49), None),
        (answers(score=1.5), ("happy", 2)),
        (answers("invented"), None),
        (answers(score=True), None),
        (answers(score=4), None),
        (answers(score=float("nan")), None),
        (answers()[:1], None),
        ([*answers()[:1], {"key": "intensity", "type": "Choice", "value": 2}], None),
    ],
)
def test_decision_parsing(response, expected):
    assert parse_expression(response) == expected


@pytest.mark.parametrize(("score", "seconds"), [(1, 2.5), (2, 7), (3, 15)])
def test_one_decision_request_and_intensity_ttl(score, seconds):
    calls = []

    def respond(request):
        calls.append(request)
        return httpx.Response(200, json={"answers": answers(score=score)})

    async def evaluate():
        boundary = services()
        turn = run()
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            engine = PetExpressions(boundary, AgentInference(client, "http://hikari"))
            engine.after_reply(turn, "a" * 10000)
            boundary.routines.put_pet_expression.assert_not_called()
            await engine.decisions[turn.agent_key]
            await engine.close()
        assert len(calls) == 1
        assert calls[0].method == "POST"
        assert calls[0].url.path == "/v1/decisions"
        body = json.loads(calls[0].content)
        assert len(body["state"]) < 3000
        assert body["state"].startswith("Persona: p")
        assert "\nUser: u" in body["state"]
        assert "\nAssistant: a" in body["state"]
        choice, intensity = body["questions"]
        assert (choice["key"], choice["type"], len(choice["options"])) == (
            "emotion",
            "Choice",
            13,
        )
        assert (intensity["key"], intensity["type"], len(intensity["levels"])) == (
            "intensity",
            "Score",
            4,
        )
        key, expression = boundary.routines.put_pet_expression.await_args.args
        assert key == turn.agent_key
        assert expression.conversation_id == turn.conversation_id
        assert expression.source == "decision"
        assert expression.state == "happy"
        assert expression.intensity == score
        assert (expression.expires_at - expression.set_at).total_seconds() == seconds

    asyncio.run(evaluate())


@pytest.mark.parametrize("status", [429, 503, None])
def test_busy_and_disconnect_skip_expression(status):
    def respond(request):
        if status is None:
            raise httpx.ReadTimeout("timed out", request=request)
        return httpx.Response(status)

    async def evaluate():
        boundary = services()
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            engine = PetExpressions(boundary, AgentInference(client, "http://hikari"))
            turn = run()
            engine.after_reply(turn, "Hello")
            await engine.decisions[turn.agent_key]
            await engine.close()
        boundary.routines.put_pet_expression.assert_not_called()

    asyncio.run(evaluate())


def test_preemption_rejects_a_result_even_if_inference_returns_after_cancellation():
    async def evaluate():
        started = asyncio.Event()
        cancelled = asyncio.Event()
        boundary = services()

        async def decide(*args):
            started.set()
            try:
                await asyncio.Future()
            except asyncio.CancelledError:
                cancelled.set()
                return answers()

        engine = PetExpressions(boundary, SimpleNamespace(decision_answers=decide))
        turn = run()
        engine.after_reply(turn, "Old reply")
        old_task = engine.decisions[turn.agent_key]
        await started.wait()
        engine.preempt(turn.agent_key)
        await old_task
        assert cancelled.is_set()
        boundary.routines.put_pet_expression.assert_not_called()
        await engine.close()

    asyncio.run(evaluate())


@pytest.mark.parametrize(
    ("tool", "state"),
    [
        ("read_conversation_history", "reading"),
        ("read_memory", "reading"),
        ("read_workspace_file", "reading"),
        ("web_fetch", "reading"),
        ("update_memory", "writing"),
        ("update_persona", "writing"),
        ("save_note", "writing"),
        ("send_message", None),
    ],
)
def test_activity_uses_no_decisions(tool, state):
    async def evaluate():
        boundary = services()
        inference = SimpleNamespace(decision_answers=AsyncMock())
        engine = PetExpressions(boundary, inference)
        engine.activity("nova", tool)
        await asyncio.gather(*engine.tasks)
        inference.decision_answers.assert_not_called()
        if state is None:
            boundary.routines.put_pet_expression.assert_not_called()
        else:
            key, value = boundary.routines.put_pet_expression.await_args.args
            assert (key, value.state, value.source) == ("nova", state, "activity")
        await engine.close()

    asyncio.run(evaluate())
