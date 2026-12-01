"""Model-free unit tests for daytime web_search / web_fetch exposure in chat and routines.

Verifies:
1. Tool exposure in primary chat (`ALL_TOOLS` / `CONVERSATION_TOOLS`) and `RoutineRuns`,
   while staying excluded from Group Chat runs.
2. Automatic `base`-only weight routing and hot-swap during web search/fetch turns
   (including both pre-flight Decision privacy checks and follow-up inference steps
   reading fetched web content), seamlessly returning to `abliterated` on subsequent
   ordinary persona turns.
3. Plain-language refusal when only `abliterated` weights are downloaded (never falling
   back to `abliterated` for privacy checks or network calls, and never crashing the
   follow-up assistant turn).
4. Pre-flight deterministic + Decision privacy gating blocking private queries and URLs
   before any outbound network call.
5. Emitting the pet's `"reading"` activity expression when invoking `web_search` or
   `web_fetch` in both primary chat runs and routine runs.
6. Full `RoutineRuns` compatibility with `web_search` and `web_fetch`.
"""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import httpx

from kadan.api.config import Settings
from kadan.api.pydantic_models.agent_runs import (
    AgentRun,
    RunCall,
    RunEvent,
    RunResult,
    ToolCommand,
)
from kadan.api.pydantic_models.resources import Message, Resource, ResourceKind
from kadan.api.pydantic_models.routines import (
    RoutineCallEntry,
    RoutineResultEntry,
    RoutineRun,
)
from kadan.api.services import LocalServices
from kadan.runner.agent_runs import AgentRuns
from kadan.runner.routine_runs import EXCLUDED_ROUTINE_TOOL_NAMES, RoutineRuns
from kadan.runner.tools import (
    ALL_TOOLS,
    CONVERSATION_TOOLS,
    GROUP_CHAT_TOOLS_BY_NAME,
    WEB_TOOLS_BY_NAME,
)
from kadan.runner.tools.web import (
    BASE_MODEL_NOT_DOWNLOADED_MESSAGE,
    DUCKDUCKGO_HTML_URL,
    AsyncRateLimiter,
    WebSearchService,
    transcript_has_web_content,
)


def _dual_weight_catalog() -> dict[str, Any]:
    return {
        "selected_model_id": "inkling-2-mini-abliterated-iq4-nl",
        "models": [
            {
                "id": "inkling-2-mini-abliterated-iq4-nl",
                "kind": "llm",
                "status": "complete",
                "inference_available": True,
                "context_limit": 65536,
            },
            {
                "id": "inkling-2-mini-iq4-nl",
                "kind": "llm",
                "status": "complete",
                "inference_available": True,
                "context_limit": 65536,
            },
        ],
    }


def _abliterated_only_catalog() -> dict[str, Any]:
    return {
        "selected_model_id": "inkling-2-mini-abliterated-iq4-nl",
        "models": [
            {
                "id": "inkling-2-mini-abliterated-iq4-nl",
                "kind": "llm",
                "status": "complete",
                "inference_available": True,
                "context_limit": 65536,
            },
            {
                "id": "inkling-2-mini-iq4-nl",
                "kind": "llm",
                "status": "not_downloaded",
                "inference_available": False,
                "context_limit": 65536,
            },
        ],
    }


async def _public_dns(host: str, port: int) -> list[str]:
    del host, port
    return ["93.184.216.34"]


def _sse_tool_call(name: str, arguments: dict[str, Any], *, call_id: str) -> bytes:
    chunk = {
        "choices": [
            {
                "delta": {
                    "role": "assistant",
                    "tool_calls": [
                        {
                            "index": 0,
                            "id": call_id,
                            "type": "function",
                            "function": {
                                "name": name,
                                "arguments": json.dumps(arguments),
                            },
                        }
                    ],
                },
                "finish_reason": "tool_calls",
            }
        ]
    }
    return f"data: {json.dumps(chunk)}\n\ndata: [DONE]\n\n".encode()


def _sse_plain_reply(text: str) -> bytes:
    chunk = {
        "choices": [
            {
                "delta": {"role": "assistant", "content": text},
                "finish_reason": "stop",
            }
        ]
    }
    return f"data: {json.dumps(chunk)}\n\ndata: [DONE]\n\n".encode()


SAMPLE_DDG_HTML = """
<html><body>
  <div class="result web-result">
    <a class="result__a" href="/l/?uddg=https%3A%2F%2Fdocs.python.org%2F3.13%2Fwhatsnew%2F3.13.html">
      What's New In Python 3.13
    </a>
    <a class="result__snippet">Highlights of Python 3.13 including improved interactive interpreter.</a>
  </div>
</body></html>
"""

SAMPLE_PAGE_HTML = """
<html>
  <head><title>What's New In Python 3.13</title></head>
  <body>
    <h1>Python 3.13 Highlights</h1>
    <p>Python 3.13 introduces an improved interactive interpreter and free-threaded experimental support.</p>
  </body>
</html>
"""


class _ChatHarness:
    """In-memory mock Tsuchi + Hikari + public web harness for AgentRuns."""

    def __init__(
        self,
        tmp_path: Path,
        *,
        catalog: dict[str, Any],
        scripted_completions: list[bytes],
        decision_scores: dict[str, float] | list[dict[str, float]] | None = None,
    ):
        self.agent_key = "kadan"
        self.owner_id = uuid4()
        self.now = datetime(2026, 12, 1, 14, 0, tzinfo=UTC)
        self.instruction_file = tmp_path / "AGENT.md"
        self.instruction_file.write_text("Test agent instructions.", encoding="utf-8")

        self.catalog = catalog
        self.scripted_completions = list(scripted_completions)
        self.decision_queue: list[dict[str, float]] = (
            list(decision_scores)
            if isinstance(decision_scores, list)
            else [
                decision_scores
                if decision_scores is not None
                else {"is_public_topic_only": 0.96, "contains_private_data": 0.02}
            ]
        )

        self.user_message = Message(
            id=uuid4(),
            role="user",
            content="What's new in Python 3.13?",
            created_at=self.now,
        )
        self.conversation = Resource(
            id=uuid4(),
            agent_key=self.agent_key,
            kind=ResourceKind.CONVERSATION,
            title="Chat",
            messages=[self.user_message],
            version=1,
            created_at=self.now,
            updated_at=self.now,
        )
        self.runs_by_id: dict[UUID, dict[str, Any]] = {}
        self.delivered_messages: list[Message] = []
        self.pet_expressions: list[dict[str, Any]] = []
        self.hikari_chat_requests: list[dict[str, Any]] = []
        self.hikari_decision_requests: list[dict[str, Any]] = []
        self.web_requests: list[str] = []

        self.http_client = httpx.AsyncClient(
            transport=httpx.MockTransport(self._handle_local)
        )
        self.web_client = httpx.AsyncClient(
            transport=httpx.MockTransport(self._handle_web)
        )
        settings = Settings(
            tsuchi_url="http://tsuchi.test",
            hikari_url="http://hikari.test",
            agent_instruction_file=str(self.instruction_file),
        )
        self.services = LocalServices(self.http_client, settings)
        self.agent_runs = AgentRuns(self.services, owner=self.owner_id)
        self.agent_runs.web_search_service = WebSearchService(
            inference=self.agent_runs.inference,
            services=self.services,
            http_client=self.web_client,
            resolve_host=_public_dns,
            rate_limiter=AsyncRateLimiter(0.0),
        )

    def create_chat_run(self, user_text: str | None = None) -> AgentRun:
        if user_text is not None:
            msg = Message(
                id=uuid4(),
                role="user",
                content=user_text,
                created_at=self.now
                + timedelta(seconds=len(self.conversation.messages)),
            )
            self.conversation = self.conversation.model_copy(
                update={
                    "messages": [*self.conversation.messages, msg],
                    "version": self.conversation.version + 1,
                }
            )
        else:
            msg = self.user_message
        run = AgentRun(
            id=uuid4(),
            agent_key=self.agent_key,
            conversation_id=self.conversation.id,
            status="queued",
            trigger_message_id=msg.id,
            version=1,
            created_at=self.now,
            updated_at=self.now,
        )
        self.runs_by_id[run.id] = run.model_dump(mode="json")
        return run

    def _handle_web(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.web_requests.append(url)
        if url == DUCKDUCKGO_HTML_URL:
            return httpx.Response(200, text=SAMPLE_DDG_HTML)
        if url == "https://docs.python.org/3.13/whatsnew/3.13.html":
            return httpx.Response(
                200,
                headers={"content-type": "text/html; charset=utf-8"},
                text=SAMPLE_PAGE_HTML,
            )
        return httpx.Response(404, text="Not found")

    def _handle_local(self, request: httpx.Request) -> httpx.Response:
        host = request.url.host
        path = request.url.path
        method = request.method

        if host == "hikari.test":
            if method == "GET" and path == "/v1/models":
                return httpx.Response(200, json=self.catalog)
            if method == "POST" and path == "/v1/decisions":
                body = json.loads(request.content.decode("utf-8"))
                self.hikari_decision_requests.append(body)
                # Pet expression post-reply decisions use emotion/intensity keys.
                keys = {q["key"] for q in body.get("questions", [])}
                if keys == {"emotion", "intensity"}:
                    return httpx.Response(
                        200,
                        json={
                            "answers": [
                                {
                                    "key": "emotion",
                                    "type": "Choice",
                                    "value": "neutral",
                                },
                                {"key": "intensity", "type": "Score", "value": 0},
                            ]
                        },
                    )
                scores = (
                    self.decision_queue.pop(0)
                    if len(self.decision_queue) > 1
                    else self.decision_queue[0]
                )
                return httpx.Response(
                    200,
                    json={
                        "answers": [
                            {"key": k, "type": "Noul", "value": v}
                            for k, v in scores.items()
                        ]
                    },
                )
            if method == "POST" and path == "/v1/chat/completions":
                body = json.loads(request.content.decode("utf-8"))
                self.hikari_chat_requests.append(body)
                assert self.scripted_completions, "Unexpected extra chat completion"
                payload = self.scripted_completions.pop(0)
                return httpx.Response(
                    200,
                    headers={"content-type": "text/event-stream"},
                    content=payload,
                )
            return httpx.Response(
                404, json={"detail": f"Unhandled Hikari {method} {path}"}
            )

        # Tsuchi mock routes
        if method == "GET" and path == f"/api/agents/{self.agent_key}":
            return httpx.Response(200, json={"key": self.agent_key, "name": "Kadan"})
        if method == "GET" and path == f"/api/agents/{self.agent_key}/persona":
            return httpx.Response(
                200,
                content=b"null",
                headers={"content-type": "application/json"},
            )
        if method == "GET" and path == "/api/mcp-servers":
            return httpx.Response(200, json=[])
        if method == "GET" and path == f"/api/agents/{self.agent_key}/resources":
            kinds = set(request.url.params.get_list("kinds")) | set(
                request.url.params.get_list("kind")
            )
            if "conversation" in kinds:
                return httpx.Response(
                    200, json=[self.conversation.model_dump(mode="json")]
                )
            return httpx.Response(200, json=[])
        if (
            method == "GET"
            and path == f"/api/agents/{self.agent_key}/resources/{self.conversation.id}"
        ):
            return httpx.Response(200, json=self.conversation.model_dump(mode="json"))
        if (
            method == "PATCH"
            and path
            == f"/api/agents/{self.agent_key}/resources/{self.conversation.id}/memory-state"
        ):
            body = json.loads(request.content.decode("utf-8"))
            self.conversation = self.conversation.model_copy(
                update={
                    "core_memories_snapshot": body.get(
                        "core_memories_snapshot",
                        self.conversation.core_memories_snapshot,
                    ),
                    "version": self.conversation.version + 1,
                }
            )
            return httpx.Response(200, json=self.conversation.model_dump(mode="json"))
        if (
            method == "GET"
            and path
            == f"/api/agents/{self.agent_key}/resources/{self.conversation.id}/runs"
        ):
            return httpx.Response(200, json=list(self.runs_by_id.values()))
        if method == "PUT" and path == f"/api/agents/{self.agent_key}/pet-expression":
            body = json.loads(request.content.decode("utf-8"))
            self.pet_expressions.append(body)
            return httpx.Response(200, json=body)

        run_prefix = f"/api/agents/{self.agent_key}/runs/"
        if path.startswith(run_prefix):
            rest = path[len(run_prefix) :]
            parts = rest.split("/")
            run_id = UUID(parts[0])
            stored = self.runs_by_id[run_id]
            if len(parts) == 1 and method == "GET":
                return httpx.Response(200, json=stored)
            if len(parts) == 1 and method == "PUT":
                body = json.loads(request.content.decode("utf-8"))
                stored = {
                    **stored,
                    **{
                        k: v
                        for k, v in body.items()
                        if k
                        not in {"expected_version", "worker_id", "transcript_format"}
                    },
                    "version": stored["version"] + 1,
                    "updated_at": datetime.now(UTC).isoformat(),
                }
                self.runs_by_id[run_id] = stored
                return httpx.Response(200, json=stored)
            if len(parts) == 2 and parts[1] == "messages" and method == "POST":
                body = json.loads(request.content.decode("utf-8"))
                msg = Message.model_validate(body["message"])
                self.delivered_messages.append(msg)
                self.conversation = self.conversation.model_copy(
                    update={
                        "messages": [*self.conversation.messages, msg],
                        "version": self.conversation.version + 1,
                    }
                )
                delivered = list(stored.get("delivered_message_ids", []))
                if str(msg.id) not in delivered:
                    delivered.append(str(msg.id))
                stored["delivered_message_ids"] = delivered
                return httpx.Response(200, json=stored)
            if len(parts) == 2 and parts[1] == "draft" and method == "PUT":
                return httpx.Response(200, json={"ok": True})

        return httpx.Response(404, json={"detail": f"Unhandled Tsuchi {method} {path}"})

    async def aclose(self) -> None:
        if self.agent_runs.expressions.tasks:
            await asyncio.gather(
                *list(self.agent_runs.expressions.tasks), return_exceptions=True
            )
        await self.agent_runs.expressions.close()
        await self.http_client.aclose()
        await self.web_client.aclose()


class _RoutineHarness:
    """In-memory mock Tsuchi + Hikari + public web harness for RoutineRuns."""

    def __init__(
        self,
        tmp_path: Path,
        *,
        catalog: dict[str, Any],
        scripted_completions: list[bytes],
        decision_scores: dict[str, float] | None = None,
    ):
        self.agent_key = "kadan"
        self.owner_id = uuid4()
        self.now = datetime(2026, 12, 1, 14, 0, tzinfo=UTC)
        self.instruction_file = tmp_path / "AGENT.md"
        self.instruction_file.write_text("Test routine instructions.", encoding="utf-8")

        self.catalog = catalog
        self.scripted_completions = list(scripted_completions)
        self.decision_scores = decision_scores or {
            "is_public_topic_only": 0.95,
            "contains_private_data": 0.03,
        }
        self.conversation = Resource(
            id=uuid4(),
            agent_key=self.agent_key,
            kind=ResourceKind.CONVERSATION,
            title="Chat",
            messages=[],
            version=1,
            created_at=self.now,
            updated_at=self.now,
        )
        self.routine_run = RoutineRun(
            id=uuid4(),
            agent_key=self.agent_key,
            source="routine",
            routine_title_snapshot="Daily Python Check",
            trigger_reason="scheduled",
            instructions_snapshot="Check Python 3.13 release highlights and summarize.",
            status="queued",
            version=1,
            created_at=self.now,
            updated_at=self.now,
        )
        self.stored_run = self.routine_run.model_dump(mode="json")
        self.pet_expressions: list[dict[str, Any]] = []
        self.hikari_chat_requests: list[dict[str, Any]] = []
        self.hikari_decision_requests: list[dict[str, Any]] = []
        self.web_requests: list[str] = []

        self.http_client = httpx.AsyncClient(
            transport=httpx.MockTransport(self._handle_local)
        )
        self.web_client = httpx.AsyncClient(
            transport=httpx.MockTransport(self._handle_web)
        )
        settings = Settings(
            tsuchi_url="http://tsuchi.test",
            hikari_url="http://hikari.test",
            agent_instruction_file=str(self.instruction_file),
        )
        self.services = LocalServices(self.http_client, settings)
        self.routine_runs = RoutineRuns(self.services, owner=self.owner_id)
        self.routine_runs.web_search_service = WebSearchService(
            inference=self.routine_runs.inference,
            services=self.services,
            http_client=self.web_client,
            resolve_host=_public_dns,
            rate_limiter=AsyncRateLimiter(0.0),
        )

    def _handle_web(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.web_requests.append(url)
        if url == DUCKDUCKGO_HTML_URL:
            return httpx.Response(200, text=SAMPLE_DDG_HTML)
        if url == "https://docs.python.org/3.13/whatsnew/3.13.html":
            return httpx.Response(
                200,
                headers={"content-type": "text/html; charset=utf-8"},
                text=SAMPLE_PAGE_HTML,
            )
        return httpx.Response(404, text="Not found")

    def _handle_local(self, request: httpx.Request) -> httpx.Response:
        host = request.url.host
        path = request.url.path
        method = request.method

        if host == "hikari.test":
            if method == "GET" and path == "/v1/models":
                return httpx.Response(200, json=self.catalog)
            if method == "POST" and path == "/v1/decisions":
                body = json.loads(request.content.decode("utf-8"))
                self.hikari_decision_requests.append(body)
                return httpx.Response(
                    200,
                    json={
                        "answers": [
                            {"key": k, "type": "Noul", "value": v}
                            for k, v in self.decision_scores.items()
                        ]
                    },
                )
            if method == "POST" and path == "/v1/chat/completions":
                body = json.loads(request.content.decode("utf-8"))
                self.hikari_chat_requests.append(body)
                assert self.scripted_completions, "Unexpected extra routine completion"
                payload = self.scripted_completions.pop(0)
                return httpx.Response(
                    200,
                    headers={"content-type": "text/event-stream"},
                    content=payload,
                )
            return httpx.Response(
                404, json={"detail": f"Unhandled Hikari {method} {path}"}
            )

        if method == "GET" and path == f"/api/agents/{self.agent_key}":
            return httpx.Response(200, json={"key": self.agent_key, "name": "Kadan"})
        if method == "GET" and path == f"/api/agents/{self.agent_key}/persona":
            return httpx.Response(
                200,
                content=b"null",
                headers={"content-type": "application/json"},
            )
        if method == "GET" and path == "/api/mcp-servers":
            return httpx.Response(200, json=[])
        if method == "GET" and path == f"/api/agents/{self.agent_key}/resources":
            kinds = set(request.url.params.get_list("kinds")) | set(
                request.url.params.get_list("kind")
            )
            if "conversation" in kinds:
                return httpx.Response(
                    200, json=[self.conversation.model_dump(mode="json")]
                )
            return httpx.Response(200, json=[])
        if (
            method == "POST"
            and path
            == f"/api/agents/{self.agent_key}/resources/{self.conversation.id}/messages"
        ):
            body = json.loads(request.content.decode("utf-8"))
            msg = Message.model_validate(body["message"])
            self.conversation = self.conversation.model_copy(
                update={
                    "messages": [*self.conversation.messages, msg],
                    "version": self.conversation.version + 1,
                }
            )
            return httpx.Response(200, json=self.conversation.model_dump(mode="json"))
        if method == "PUT" and path == f"/api/agents/{self.agent_key}/pet-expression":
            body = json.loads(request.content.decode("utf-8"))
            self.pet_expressions.append(body)
            return httpx.Response(200, json=body)

        run_path = f"/api/agents/{self.agent_key}/routine-runs/{self.routine_run.id}"
        if path == run_path and method == "GET":
            return httpx.Response(200, json=self.stored_run)
        if path == run_path and method == "PUT":
            body = json.loads(request.content.decode("utf-8"))
            transcript = list(self.stored_run.get("transcript", []))
            if "transcript" in body and body["transcript"] is not None:
                transcript = list(body["transcript"])
            if body.get("append_transcript"):
                transcript.extend(body["append_transcript"])
            self.stored_run = {
                **self.stored_run,
                "status": body["status"],
                "worker_id": body["worker_id"],
                "lease_expires_at": body["lease_expires_at"],
                "transcript": transcript,
                "error": body.get("error", self.stored_run.get("error")),
                "version": self.stored_run["version"] + 1,
                "updated_at": datetime.now(UTC).isoformat(),
            }
            return httpx.Response(200, json=self.stored_run)
        if path == run_path + "/primary-chat-deliveries" and method == "POST":
            body = json.loads(request.content.decode("utf-8"))
            ids = list(self.stored_run.get("primary_chat_message_ids", []))
            if body["message_id"] not in ids:
                ids.append(body["message_id"])
            self.stored_run = {
                **self.stored_run,
                "primary_chat_message_ids": ids,
                "version": self.stored_run["version"] + 1,
            }
            return httpx.Response(200, json=self.stored_run)

        return httpx.Response(404, json={"detail": f"Unhandled Tsuchi {method} {path}"})

    async def aclose(self) -> None:
        if self.routine_runs.expressions.tasks:
            await asyncio.gather(
                *list(self.routine_runs.expressions.tasks), return_exceptions=True
            )
        await self.routine_runs.close()
        await self.http_client.aclose()
        await self.web_client.aclose()


# ── 1. Tool surface exposure in chat, routines, and Group Chat ───────────────


def test_web_tools_are_bound_in_primary_chat_and_routines_but_excluded_in_group_chat(
    tmp_path: Path,
):
    async def scenario():
        harness = _ChatHarness(
            tmp_path,
            catalog=_dual_weight_catalog(),
            scripted_completions=[],
        )
        routine_runs = RoutineRuns(harness.services, owner=harness.owner_id)
        try:
            chat_run = harness.create_chat_run()
            chat_tool_names = {t.name for t in harness.agent_runs.bound_tools(chat_run)}
            assert {"web_search", "web_fetch"} <= chat_tool_names
            assert set(WEB_TOOLS_BY_NAME) <= {t.name for t in CONVERSATION_TOOLS}
            assert set(WEB_TOOLS_BY_NAME) <= {t.name for t in ALL_TOOLS}

            routine_tool_names = {t.name for t in routine_runs.bound_tools()}
            assert {"web_search", "web_fetch"} <= routine_tool_names
            assert set(WEB_TOOLS_BY_NAME).isdisjoint(EXCLUDED_ROUTINE_TOOL_NAMES)

            group_run = chat_run.model_copy(
                update={
                    "trigger_message_id": None,
                    "trigger_event": RunEvent(
                        kind="group_chat",
                        content=json.dumps(
                            {
                                "room_id": str(uuid4()),
                                "participant_id": str(uuid4()),
                            }
                        ),
                    ),
                }
            )
            group_tool_names = {
                t.name for t in harness.agent_runs.bound_tools(group_run)
            }
            assert "web_search" not in group_tool_names
            assert "web_fetch" not in group_tool_names
            assert set(WEB_TOOLS_BY_NAME).isdisjoint(GROUP_CHAT_TOOLS_BY_NAME)
        finally:
            await routine_runs.close()
            await harness.aclose()

    asyncio.run(scenario())


# ── 2. Automatic base-only hot-swap, reading expression, and return to persona ─


def test_daytime_chat_web_search_and_fetch_hot_swap_to_base_emit_reading_and_return_to_abliterated(
    tmp_path: Path,
):
    async def scenario():
        harness = _ChatHarness(
            tmp_path,
            catalog=_dual_weight_catalog(),
            scripted_completions=[
                # Turn 1, step 1: persona chooses web_search
                _sse_tool_call(
                    "web_search",
                    {"query": "Python 3.13 release highlights", "max_results": 3},
                    call_id="call_search_1",
                ),
                # Turn 1, step 2 (must run on base!): chooses web_fetch
                _sse_tool_call(
                    "web_fetch",
                    {"url": "https://docs.python.org/3.13/whatsnew/3.13.html"},
                    call_id="call_fetch_1",
                ),
                # Turn 1, step 3 (must stay on base!): replies to user
                _sse_tool_call(
                    "send_message",
                    {
                        "content": "Python 3.13 adds an improved interactive interpreter.",
                        "end_run": True,
                    },
                    call_id="call_reply_1",
                ),
                # Turn 2, step 1 (new normal persona turn): back on abliterated!
                _sse_plain_reply("Glad that helped!"),
            ],
        )
        try:
            run1 = harness.create_chat_run()
            await harness.agent_runs.process(run1)
            # Drain background pet-expression activity tasks.
            if harness.agent_runs.expressions.tasks:
                await asyncio.gather(
                    *list(harness.agent_runs.expressions.tasks),
                    return_exceptions=True,
                )

            assert harness.runs_by_id[run1.id]["status"] == "completed"
            assert [m.content for m in harness.delivered_messages] == [
                "Python 3.13 adds an improved interactive interpreter."
            ]

            # Turn 2: ordinary persona message after web turn must return to abliterated.
            run2 = harness.create_chat_run("Thanks!")
            await harness.agent_runs.process(run2)
            assert harness.runs_by_id[run2.id]["status"] == "completed"
            assert harness.delivered_messages[-1].content == "Glad that helped!"

            # Weight-variant trajectory across both runs:
            # 1) Initial prompt -> abliterated (persona_chat)
            # 2) Reading web_search results -> base (harness hot-swap)
            # 3) Reading web_fetch page -> base (harness)
            # 4) Next ordinary turn -> abliterated (seamless switch back)
            assert [
                req.get("weight_variant") for req in harness.hikari_chat_requests
            ] == [
                "abliterated",
                "base",
                "base",
                "abliterated",
            ]
            # Every pre-flight privacy Decision check ran on `base`.
            privacy_decisions = [
                req
                for req in harness.hikari_decision_requests
                if any(
                    q["key"] == "is_public_topic_only" for q in req.get("questions", [])
                )
            ]
            assert len(privacy_decisions) == 2
            assert all(req.get("weight_variant") == "base" for req in privacy_decisions)

            # Both web_search and web_fetch hit the mocked outbound endpoints.
            assert harness.web_requests == [
                DUCKDUCKGO_HTML_URL,
                "https://docs.python.org/3.13/whatsnew/3.13.html",
            ]

            # Both web_search and web_fetch emitted the pet's "reading" activity state.
            reading_events = [
                ev
                for ev in harness.pet_expressions
                if ev.get("source") == "activity" and ev.get("state") == "reading"
            ]
            assert len(reading_events) == 2
            assert all(
                ev.get("conversation_id") == str(harness.conversation.id)
                for ev in reading_events
            )
        finally:
            await harness.aclose()

    asyncio.run(scenario())


# ── 3. Missing base weights (abliterated-only) clean refusal ─────────────────


def test_daytime_chat_refuses_web_tools_cleanly_when_only_abliterated_is_downloaded(
    tmp_path: Path,
):
    async def scenario():
        harness = _ChatHarness(
            tmp_path,
            catalog=_abliterated_only_catalog(),
            scripted_completions=[
                _sse_tool_call(
                    "web_search",
                    {"query": "Python 3.13 release highlights"},
                    call_id="call_search_blocked",
                ),
                _sse_tool_call(
                    "web_fetch",
                    {"url": "https://docs.python.org/3.13/whatsnew/3.13.html"},
                    call_id="call_fetch_blocked",
                ),
                _sse_tool_call(
                    "send_message",
                    {
                        "content": "Web search needs the standard model downloaded in AI models first.",
                        "end_run": True,
                    },
                    call_id="call_reply_blocked",
                ),
            ],
        )
        try:
            run = harness.create_chat_run()
            await harness.agent_runs.process(run)

            stored = harness.runs_by_id[run.id]
            assert stored["status"] == "completed"
            assert stored["error"] is None

            # Verify plain-language refusal payloads recorded in transcript.
            tool_results = [
                entry["data"]
                for entry in stored["transcript"]
                if entry.get("role") == "result"
            ]
            search_result = next(
                r for r in tool_results if r.get("tool") == "web_search"
            )
            fetch_result = next(r for r in tool_results if r.get("tool") == "web_fetch")
            for res in (search_result, fetch_result):
                assert res["available"] is False
                assert res["blocked"] is True
                assert res["code"] == "base_weights_unavailable"
                assert res["error"] == BASE_MODEL_NOT_DOWNLOADED_MESSAGE

            # ZERO privacy Decision calls and ZERO outbound network calls!
            privacy_decisions = [
                req
                for req in harness.hikari_decision_requests
                if any(
                    q["key"] == "is_public_topic_only" for q in req.get("questions", [])
                )
            ]
            assert privacy_decisions == []
            assert harness.web_requests == []

            # Follow-up inference steps stay on abliterated (never requesting missing base weights).
            assert [
                req.get("weight_variant") for req in harness.hikari_chat_requests
            ] == [
                "abliterated",
                "abliterated",
                "abliterated",
            ]
            assert harness.delivered_messages[-1].content == (
                "Web search needs the standard model downloaded in AI models first."
            )
        finally:
            await harness.aclose()

    asyncio.run(scenario())


# ── 4. Pre-flight privacy gate blocks private queries before network ─────────


def test_daytime_chat_privacy_gate_blocks_private_queries_before_network(
    tmp_path: Path,
):
    async def scenario():
        secret = "sk-proj-supersecret1234567890abcdef"
        harness = _ChatHarness(
            tmp_path,
            catalog=_dual_weight_catalog(),
            decision_scores={
                "is_public_topic_only": 0.08,
                "contains_private_data": 0.94,
            },
            scripted_completions=[
                # 1) Deterministic pre-check blocks secret token before /v1/decisions.
                _sse_tool_call(
                    "web_search",
                    {"query": f"troubleshoot key {secret}"},
                    call_id="call_secret",
                ),
                # 2) Decision gate blocks private personal query on `base` before network.
                _sse_tool_call(
                    "web_search",
                    {"query": "Jane Doe 742 Evergreen Terrace home phone"},
                    call_id="call_pii",
                ),
                _sse_tool_call(
                    "send_message",
                    {
                        "content": "I can't search for private details online, only general public topics.",
                        "end_run": True,
                    },
                    call_id="call_reply_privacy",
                ),
            ],
        )
        try:
            run = harness.create_chat_run("Look up my private info")
            await harness.agent_runs.process(run)

            stored = harness.runs_by_id[run.id]
            assert stored["status"] == "completed"
            # ZERO outbound web calls made.
            assert harness.web_requests == []

            tool_results = [
                entry["data"]
                for entry in stored["transcript"]
                if entry.get("role") == "result"
                and entry["data"].get("tool") == "web_search"
            ]
            assert len(tool_results) == 2
            assert tool_results[0]["blocked"] is True
            assert tool_results[0]["code"] == "privacy_blocked"
            assert tool_results[0]["category"] == "privacy_precheck"
            assert secret not in json.dumps(tool_results[0])

            assert tool_results[1]["blocked"] is True
            assert tool_results[1]["code"] == "privacy_blocked"
            assert tool_results[1]["category"] == "privacy_decision"
            assert "Evergreen" not in json.dumps(tool_results[1])

            # Exactly 1 Decision call (secret stopped deterministically; PII stopped by Decision on base).
            privacy_decisions = [
                req
                for req in harness.hikari_decision_requests
                if any(
                    q["key"] == "is_public_topic_only" for q in req.get("questions", [])
                )
            ]
            assert len(privacy_decisions) == 1
            assert privacy_decisions[0]["weight_variant"] == "base"
        finally:
            await harness.aclose()

    asyncio.run(scenario())


# ── 5. Routine run compatibility (search, fetch, base routing, reading pet) ──


def test_routine_run_invokes_web_search_and_fetch_on_base_with_reading_expression(
    tmp_path: Path,
):
    async def scenario():
        harness = _RoutineHarness(
            tmp_path,
            catalog=_dual_weight_catalog(),
            scripted_completions=[
                _sse_tool_call(
                    "web_search",
                    {"query": "Python 3.13 release highlights", "max_results": 3},
                    call_id="routine_search_1",
                ),
                _sse_tool_call(
                    "web_fetch",
                    {"url": "https://docs.python.org/3.13/whatsnew/3.13.html"},
                    call_id="routine_fetch_1",
                ),
                _sse_tool_call(
                    "send_to_primary_chat",
                    {
                        "content": "Daily check: Python 3.13 includes an improved interactive interpreter.",
                        "end_run": True,
                    },
                    call_id="routine_send_1",
                ),
            ],
        )
        try:
            await harness.routine_runs.process(harness.routine_run)
            if harness.routine_runs.expressions.tasks:
                await asyncio.gather(
                    *list(harness.routine_runs.expressions.tasks),
                    return_exceptions=True,
                )

            assert harness.stored_run["status"] == "completed"
            assert harness.stored_run["error"] is None
            assert [m.content for m in harness.conversation.messages] == [
                "Daily check: Python 3.13 includes an improved interactive interpreter."
            ]

            # Routine runs at background priority; after web_search returns content,
            # inference switches cleanly to base (`weight_variant="base"`).
            assert [req.get("priority") for req in harness.hikari_chat_requests] == [
                "background",
                "background",
                "background",
            ]
            assert [
                req.get("weight_variant") for req in harness.hikari_chat_requests
            ] == [
                "abliterated",
                "base",
                "base",
            ]

            # Both privacy Decision checks ran on `base`.
            assert len(harness.hikari_decision_requests) == 2
            assert all(
                req.get("weight_variant") == "base"
                for req in harness.hikari_decision_requests
            )

            # Both DuckDuckGo and the public page were fetched.
            assert harness.web_requests == [
                DUCKDUCKGO_HTML_URL,
                "https://docs.python.org/3.13/whatsnew/3.13.html",
            ]

            # Both web_search and web_fetch emitted the pet's "reading" expression.
            reading_events = [
                ev
                for ev in harness.pet_expressions
                if ev.get("source") == "activity" and ev.get("state") == "reading"
            ]
            assert len(reading_events) == 2
        finally:
            await harness.aclose()

    asyncio.run(scenario())


def test_routine_run_refuses_web_search_cleanly_when_only_abliterated_is_downloaded(
    tmp_path: Path,
):
    async def scenario():
        harness = _RoutineHarness(
            tmp_path,
            catalog=_abliterated_only_catalog(),
            scripted_completions=[
                _sse_tool_call(
                    "web_search",
                    {"query": "Python 3.13 release highlights"},
                    call_id="routine_search_blocked",
                ),
                _sse_plain_reply(
                    "Skipped web check because the standard model is not downloaded."
                ),
            ],
        )
        try:
            await harness.routine_runs.process(harness.routine_run)
            assert harness.stored_run["status"] == "completed"
            assert harness.stored_run["error"] is None
            assert harness.hikari_decision_requests == []
            assert harness.web_requests == []

            results = [
                entry["data"]
                for entry in harness.stored_run["transcript"]
                if entry.get("role") == "result"
            ]
            assert len(results) == 1
            assert results[0]["tool"] == "web_search"
            assert results[0]["available"] is False
            assert results[0]["blocked"] is True
            assert results[0]["code"] == "base_weights_unavailable"
            assert results[0]["error"] == BASE_MODEL_NOT_DOWNLOADED_MESSAGE
            # Routine remained on abliterated for the follow-up step instead of failing.
            assert [
                req.get("weight_variant") for req in harness.hikari_chat_requests
            ] == [
                "abliterated",
                "abliterated",
            ]
        finally:
            await harness.aclose()

    asyncio.run(scenario())


# ── 6. Transcript web-content detector unit checks ───────────────────────────


def test_transcript_has_web_content_distinguishes_fetched_content_from_blocked_results():
    assert transcript_has_web_content([]) is False

    # Blocked or errored web results must NOT switch subsequent turns to base.
    blocked_transcript = [
        RunCall(
            call_id="c1",
            command=ToolCommand(tool="web_search", arguments={"query": "test"}),
        ),
        RunResult(
            call_id="c1",
            data={
                "tool": "web_search",
                "available": False,
                "blocked": True,
                "code": "base_weights_unavailable",
                "error": BASE_MODEL_NOT_DOWNLOADED_MESSAGE,
            },
        ),
    ]
    assert transcript_has_web_content(blocked_transcript) is False

    # Non-web tool results do not trigger base routing.
    non_web_transcript = [
        RunCall(
            call_id="c2",
            command=ToolCommand(tool="read_persona", arguments={}),
        ),
        RunResult(call_id="c2", data={"persona": None}),
    ]
    assert transcript_has_web_content(non_web_transcript) is False

    # Successful base-weighted web_search / web_fetch results DO trigger base routing.
    chat_web_transcript = [
        RunCall(
            call_id="c3",
            command=ToolCommand(tool="web_search", arguments={"query": "asyncio"}),
        ),
        RunResult(
            call_id="c3",
            data={
                "tool": "web_search",
                "query": "asyncio",
                "weight_variant": "base",
                "results": [],
            },
        ),
    ]
    assert transcript_has_web_content(chat_web_transcript) is True

    routine_web_transcript = [
        RoutineCallEntry(
            call_id="r1",
            command=ToolCommand(
                tool="web_fetch", arguments={"url": "https://example.org"}
            ),
        ),
        RoutineResultEntry(
            call_id="r1",
            data={
                "tool": "web_fetch",
                "url": "https://example.org",
                "weight_variant": "base",
                "content": "Hello",
            },
        ),
    ]
    assert transcript_has_web_content(routine_web_transcript) is True
