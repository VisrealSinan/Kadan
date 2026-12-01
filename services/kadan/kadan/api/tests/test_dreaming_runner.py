"""Model-free unit tests for the 4-stage Light Dreaming runner and sandbox curation (#588)."""

from __future__ import annotations

import asyncio
import json
import subprocess
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from kadan.api.pydantic_models.dreaming import (
    AgentDreamDatasetItemCreate,
    AgentDreamRun,
    AgentDreamRunUpdate,
    AgentDreamSettings,
)
from kadan.api.pydantic_models.resources import Message, Resource, ResourceKind
from kadan.api.pydantic_models.routines import RoutineRunPage
from kadan.api.pydantic_models.work import WorkActivityItem, WorkProject, WorkThread
from kadan.runner.dreaming import (
    DreamingRunner,
    build_dream_journal_summary,
)
from kadan.runner.dreaming_sandbox import (
    TELEGRAPHIC_EXPLORATION_DIRECTIVE,
    TELEGRAPHIC_EXPLORATION_TAG,
    DisposableWorktreeSandbox,
    RolloutCandidate,
    classify_simulation_command,
    select_best_of_n_trajectory,
    strip_exploration_framing,
)
from kadan.runner.tools.web import (
    BASE_MODEL_NOT_DOWNLOADED_MESSAGE,
    WebAccessBlockedError,
    WebAuditEvent,
    WebFetchOutput,
    WebSearchOutput,
    WebSearchResult,
)
from kadan.work.inkling_adapter import STATIC_SYSTEM_PROMPT

# ── Simulation Command Guard & Disposable Worktree Sandbox ───────────────────


@pytest.mark.parametrize(
    "command",
    [
        "git push origin main",
        "git status && git push --force",
        "gh pr create --title test --body hi",
        "gh issue comment 588 --body spam",
        "npm publish --access public",
        "twine upload dist/*",
        "cargo publish",
        "docker push myorg/app:latest",
        "terraform apply -auto-approve",
        "ssh user@prod-server 'rm -rf /tmp/x'",
        "curl -X POST https://api.example.com/items -d '{}'",
        "wget --post-data='a=1' https://api.example.com/hook",
        "rsync -av ./dist user@host:/var/www/",
    ],
)
def test_simulation_command_guard_blocks_external_mutations(command):
    decision = classify_simulation_command(command)
    assert decision.allowed is False
    assert decision.reason is not None
    assert decision.simulated_output is not None


@pytest.mark.parametrize(
    "command",
    [
        "pytest -q",
        "ruff check services/kadan/",
        "git status",
        "git diff --stat",
        "python -m py_compile app.py",
        "npm test",
        "cargo check",
    ],
)
def test_simulation_command_guard_allows_local_checks(command):
    decision = classify_simulation_command(command)
    assert decision.allowed is True


def test_disposable_worktree_sandbox_isolates_repo_and_always_tears_down(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", str(repo)], check=True, capture_output=True)
    subprocess.run(
        ["git", "-C", str(repo), "config", "user.email", "test@example.com"],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "-C", str(repo), "config", "user.name", "Tester"],
        check=True,
        capture_output=True,
    )
    (repo / "hello.txt").write_text("original\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "hello.txt"], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "commit", "-m", "initial"],
        check=True,
        capture_output=True,
    )

    sandbox_path = None

    async def _exercise():
        nonlocal sandbox_path
        async with DisposableWorktreeSandbox(repo) as sandbox:
            assert sandbox.working_dir is not None
            sandbox_path = sandbox.working_dir
            assert sandbox_path != repo
            assert (sandbox_path / "hello.txt").read_text(
                encoding="utf-8"
            ) == "original\n"

            # Mutate file inside sandbox: live repo must stay untouched.
            (sandbox_path / "hello.txt").write_text(
                "modified-in-sandbox\n", encoding="utf-8"
            )
            assert (repo / "hello.txt").read_text(encoding="utf-8") == "original\n"

            # Outbound mutation is intercepted/simulated cleanly.
            push_res = await sandbox.run_local_command("git push origin main")
            assert push_res["blocked"] is True
            assert push_res["simulated"] is True

            # Local command executes cleanly inside sandbox.
            local_res = await sandbox.run_local_command("git status --short")
            assert local_res["blocked"] is False
            assert local_res["exit_code"] == 0
            assert "hello.txt" in local_res["stdout"]

    asyncio.run(_exercise())
    assert sandbox_path is not None
    assert not sandbox_path.exists()
    assert (repo / "hello.txt").read_text(encoding="utf-8") == "original\n"


# ── Explore, Verify, Strip Best-of-N Selection ───────────────────────────────


def test_best_of_n_explore_verify_strip_picks_shortest_verified_and_strips_directives():
    unverified_short = RolloutCandidate(
        effort=0.2,
        telegraphic=True,
        messages=[
            {
                "role": "system",
                "content": f"{STATIC_SYSTEM_PROMPT}\n\n{TELEGRAPHIC_EXPLORATION_DIRECTIVE}",
            },
            {"role": "user", "content": "Fix off-by-one bug."},
            {"role": "assistant", "content": "wrong answer"},
        ],
        reasoning="guess",
        thinking_tokens=10,
        verified=False,
        quality_score=0.0,
    )
    verified_bloated = RolloutCandidate(
        effort=0.9,
        telegraphic=False,
        messages=[
            {"role": "system", "content": STATIC_SYSTEM_PROMPT},
            {"role": "user", "content": "Fix off-by-one bug."},
            {"role": "assistant", "content": "Use range(len(items))."},
        ],
        reasoning="Let me think very carefully step by step " * 40,
        thinking_tokens=420,
        verified=True,
        quality_score=0.9,
    )
    verified_short = RolloutCandidate(
        effort=0.5,
        telegraphic=True,
        messages=[
            {
                "role": "system",
                "content": f"{STATIC_SYSTEM_PROMPT}\n\n{TELEGRAPHIC_EXPLORATION_DIRECTIVE}",
            },
            {
                "role": "user",
                "content": f"Fix off-by-one bug.\n{TELEGRAPHIC_EXPLORATION_TAG}\nCreate a git worktree first.",
            },
            {
                "role": "assistant",
                "content": "Use range(len(items)).",
                "reasoning_content": "idx 0..n-1 -> range(len(items))",
            },
        ],
        reasoning="idx 0..n-1 -> range(len(items))",
        thinking_tokens=75,
        verified=True,
        quality_score=0.92,
    )

    selected = select_best_of_n_trajectory(
        [unverified_short, verified_bloated, verified_short],
        clean_system_prompt=STATIC_SYSTEM_PROMPT,
    )
    assert selected is not None
    assert selected.compressed_thinking_tokens == 75
    assert selected.original_thinking_tokens == 420
    assert selected.sample_weight > 1.0
    assert selected.rejected_reasoning is not None
    assert "step by step" in selected.rejected_reasoning

    serialized = json.dumps(selected.messages)
    assert TELEGRAPHIC_EXPLORATION_TAG not in serialized
    assert "Overnight reasoning compression mode" not in serialized
    assert "worktree" not in serialized.lower()
    assert selected.messages[0] == {"role": "system", "content": STATIC_SYSTEM_PROMPT}

    # If NO candidate is verified, nothing is selected.
    assert select_best_of_n_trajectory([unverified_short]) is None

    # strip_exploration_framing inserts clean system prompt if absent.
    stripped = strip_exploration_framing(
        [{"role": "user", "content": f"Hello\n{TELEGRAPHIC_EXPLORATION_DIRECTIVE}"}],
        clean_system_prompt="Clean system.",
    )
    assert stripped[0] == {"role": "system", "content": "Clean system."}
    assert stripped[1]["content"] == "Hello"


# ── Stage 1 Anti-Distillation, Stage 3 base-only, Full 4-Stage Pipeline ──────


def _make_settings(*, web_curiosity_enabled: bool = True) -> AgentDreamSettings:
    ts = datetime(2026, 12, 1, 0, 0, tzinfo=UTC)
    return AgentDreamSettings(
        agent_key="kadan",
        enabled=True,
        sleep_time="23:00",
        wake_time="07:00",
        timezone="UTC",
        web_curiosity_enabled=web_curiosity_enabled,
        version=1,
        created_at=ts,
        updated_at=ts,
    )


def test_stage_1_strictly_blocks_external_harness_outputs_and_extracts_prompt_only():
    now = datetime(2026, 12, 2, 1, 0, tzinfo=UTC)
    project_id = uuid4()
    inkling_thread_id = uuid4()
    claude_thread_id = uuid4()
    machine_id = uuid4()

    projects = [
        WorkProject(
            id=project_id,
            machine_id=machine_id,
            title="Kadan",
            root_path="/tmp/nonexistent-demo",
            version=1,
            created_at=now - timedelta(days=1),
            updated_at=now,
        )
    ]
    threads = [
        WorkThread(
            id=inkling_thread_id,
            machine_id=machine_id,
            project_id=project_id,
            title="Inkling local task",
            harness="inkling",
            origin_agent_key="kadan",
            version=1,
            created_at=now - timedelta(hours=3),
            updated_at=now - timedelta(hours=2),
        ),
        WorkThread(
            id=claude_thread_id,
            machine_id=machine_id,
            project_id=project_id,
            title="Claude external task",
            harness="claude",
            origin_agent_key="kadan",
            version=1,
            created_at=now - timedelta(hours=3),
            updated_at=now - timedelta(hours=1),
        ),
    ]

    async def list_activity(thread_id, limit=100):
        if thread_id == inkling_thread_id:
            return [
                WorkActivityItem(
                    id=str(uuid4()),
                    thread_id=inkling_thread_id,
                    position=1,
                    kind="user_message",
                    text="Add a retry helper.",
                    created_at=now - timedelta(hours=2),
                ),
                WorkActivityItem(
                    id=str(uuid4()),
                    thread_id=inkling_thread_id,
                    position=2,
                    kind="tool_result",
                    text="edit_file failed",
                    data={"status": "error", "is_error": True},
                    created_at=now - timedelta(hours=2),
                ),
            ]
        return [
            WorkActivityItem(
                id=str(uuid4()),
                thread_id=claude_thread_id,
                position=1,
                kind="user_message",
                text="Refactor the parser cleanly.",
                created_at=now - timedelta(hours=1),
            ),
            WorkActivityItem(
                id=str(uuid4()),
                thread_id=claude_thread_id,
                position=2,
                kind="assistant_message",
                text="SECRET_CLAUDE_ASSISTANT_OUTPUT_NEVER_INGEST",
                created_at=now - timedelta(hours=1),
            ),
            WorkActivityItem(
                id=str(uuid4()),
                thread_id=claude_thread_id,
                position=3,
                kind="reasoning",
                text="SECRET_CLAUDE_REASONING_NEVER_INGEST",
                created_at=now - timedelta(hours=1),
            ),
        ]

    services = SimpleNamespace(
        client=SimpleNamespace(),
        settings=SimpleNamespace(hikari_url="http://hikari.local"),
        conversations=SimpleNamespace(all=AsyncMock(return_value=[])),
        routines=SimpleNamespace(
            list_routine_runs=AsyncMock(return_value=RoutineRunPage(items=[], total=0))
        ),
        work=SimpleNamespace(
            list_threads=AsyncMock(return_value=threads),
            list_projects=AsyncMock(return_value=projects),
            list_activity=list_activity,
        ),
    )
    runner = DreamingRunner(services)  # type: ignore[arg-type]
    digest = asyncio.run(runner._stage_1_day_review("kadan", now=now))

    assert len(digest.work_corrections) == 1
    assert digest.work_corrections[0]["harness_id"] == "inkling"
    assert len(digest.external_prompt_replays) == 1
    assert (
        digest.external_prompt_replays[0]["user_prompt"]
        == "Refactor the parser cleanly."
    )

    serialized = json.dumps(digest.__dict__)
    assert "SECRET_CLAUDE_ASSISTANT_OUTPUT" not in serialized
    assert "SECRET_CLAUDE_REASONING" not in serialized


def test_stage_3_skips_cleanly_when_only_abliterated_downloaded():
    web_service = SimpleNamespace(
        ensure_base_weights=AsyncMock(
            side_effect=WebAccessBlockedError(
                BASE_MODEL_NOT_DOWNLOADED_MESSAGE,
                status=409,
                code="base_weights_not_downloaded",
                category="base_weights_unavailable",
            )
        ),
        web_search=AsyncMock(
            side_effect=AssertionError("Must never call web_search when base is absent")
        ),
    )
    services = SimpleNamespace(
        client=SimpleNamespace(),
        settings=SimpleNamespace(hikari_url="http://hikari.local"),
    )
    runner = DreamingRunner(services, web_service=web_service)  # type: ignore[arg-type]
    results, notices = asyncio.run(
        runner._stage_3_web_curiosity(
            "kadan", settings=_make_settings(web_curiosity_enabled=True), day_review={}
        )
    )
    assert results == {"cognitive": [], "chat": [], "harness": []}
    assert any("Standard model isn't downloaded yet" in note for note in notices)
    web_service.web_search.assert_not_called()


def test_full_four_stage_pipeline_checkpoints_three_domains_and_journal():
    now = datetime(2026, 12, 2, 1, 0, tzinfo=UTC)
    window_start = datetime(2026, 12, 1, 23, 0, tzinfo=UTC)
    window_end = datetime(2026, 12, 2, 7, 0, tzinfo=UTC)
    owner = uuid4()
    user_msg_id = uuid4()

    conv = Resource(
        id=uuid4(),
        agent_key="kadan",
        kind=ResourceKind.CONVERSATION,
        title="Primary Chat",
        messages=[
            Message(
                id=uuid4(),
                role="assistant",
                content="Here is a very long wall of text.",
                created_at=now - timedelta(hours=3),
            ),
            Message(
                id=user_msg_id,
                role="user",
                content="Actually please keep replies shorter next time.",
                created_at=now - timedelta(hours=2),
            ),
        ],
        version=1,
        created_at=now - timedelta(days=1),
        updated_at=now - timedelta(hours=2),
    )

    state_box: dict = {
        "run": AgentDreamRun(
            id=uuid4(),
            agent_key="kadan",
            sleep_window_start=window_start,
            sleep_window_end=window_end,
            status="running",
            current_stage="day_review",
            stage_checkpoint={"completed_stages": []},
            runner_id="runner-1",
            worker_id=owner,
            lease_expires_at=now + timedelta(seconds=90),
            version=1,
            created_at=window_start,
            updated_at=now,
        ),
        "dataset": [],
        "pet_states": [],
        "hikari_variants": [],
        "checkpoints": [],
    }

    class FakeDreaming:
        async def get_run(self, key, run_id):
            return state_box["run"]

        async def update_run(self, key, run_id, patch: AgentDreamRunUpdate):
            cur = state_box["run"]
            data = cur.model_dump()
            for field_name in patch.model_fields_set - {"expected_version"}:
                data[field_name] = getattr(patch, field_name)
            if data["status"] != "running":
                data["worker_id"] = None
                data["runner_id"] = None
                data["lease_expires_at"] = None
            data["version"] = cur.version + 1
            data["updated_at"] = now
            updated = AgentDreamRun.model_validate(data)
            state_box["run"] = updated
            state_box["checkpoints"].append((updated.status, updated.current_stage))
            return updated

        async def create_dataset_item(self, key, item: AgentDreamDatasetItemCreate):
            state_box["dataset"].append(item)
            return item

    async def fake_json_request(service, method, path, **kwargs):
        if service == "Hikari" and path == "/v1/models":
            return {
                "selected_model_id": "inkling-2-mini-abliterated-iq4-nl",
                "models": [
                    {
                        "id": "inkling-2-mini-iq4-nl",
                        "status": "complete",
                        "inference_available": True,
                    },
                    {
                        "id": "inkling-2-mini-abliterated-iq4-nl",
                        "status": "complete",
                        "inference_available": True,
                    },
                ],
            }
        if service == "Hikari" and path == "/v1/chat/completions":
            body = kwargs["json"]
            state_box["hikari_variants"].append(body["weight_variant"])
            effort = body.get("reasoning_effort", "medium")
            reasoning = (
                "short verified trace"
                if effort in {"minimal", "low"}
                else "long detailed reasoning chain " * 25
            )
            return {
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": (
                                "Algorithmic problem solving heuristics and verification "
                                "keep reasoning concise and accurate."
                            ),
                            "reasoning_content": reasoning,
                        }
                    }
                ]
            }
        return []

    audit = WebAuditEvent(
        action="web_search",
        outcome="allowed",
        category="public",
        reason="ok",
        target_summary="q",
    )
    web_service = SimpleNamespace(
        ensure_base_weights=AsyncMock(return_value=SimpleNamespace(available=True)),
        web_search=AsyncMock(
            return_value=WebSearchOutput(
                query="q",
                results=[
                    WebSearchResult(
                        title="Ref",
                        url="https://example.org/guide",
                        snippet="Good guide",
                    )
                ],
                model_id="inkling-2-mini-iq4-nl",
                audit=audit,
            )
        ),
        web_fetch=AsyncMock(
            return_value=WebFetchOutput(
                url="https://example.org/guide",
                final_url="https://example.org/guide",
                title="Guide",
                content_type="text/html",
                content="Public reference content about algorithmic heuristics and verification.",
                model_id="inkling-2-mini-iq4-nl",
                audit=audit,
            )
        ),
    )

    class FakeRoutines:
        async def list_routine_runs(self, key, **kwargs):
            return RoutineRunPage(items=[], total=0)

        async def put_pet_expression(self, key, expr):
            state_box["pet_states"].append(expr.state)

    services = SimpleNamespace(
        client=SimpleNamespace(),
        settings=SimpleNamespace(hikari_url="http://hikari.local"),
        json_request=fake_json_request,
        conversations=SimpleNamespace(all=AsyncMock(return_value=[conv])),
        list_resource_kinds=AsyncMock(return_value=[]),
        routines=FakeRoutines(),
        dreaming=FakeDreaming(),
    )

    runner = DreamingRunner(services, owner=owner, web_service=web_service)  # type: ignore[arg-type]
    finished = asyncio.run(
        runner.run_dream_cycle(
            "kadan", _make_settings(), state_box["run"], now_fn=lambda: now
        )
    )

    assert finished.status == "completed"
    assert finished.journal_summary is not None
    assert "chat correction" in finished.journal_summary
    assert state_box["pet_states"] == [
        "dreaming",
        "writing",
        "reading",
        "dreaming",
        "sleeping",
    ]

    # Verify three-domain separation, provenance, and zero exploration-prompt leakage!
    domains_written = {item.domain for item in state_box["dataset"]}
    assert domains_written == {"cognitive", "chat", "harness"}
    for item in state_box["dataset"]:
        assert TELEGRAPHIC_EXPLORATION_TAG not in item.messages_json
        assert "Overnight reasoning compression mode" not in item.messages_json
        if item.domain == "cognitive":
            assert item.weight_variant == "base"
            assert item.source_memory_ids == []
            assert item.source_message_ids == []
        elif item.domain == "harness":
            assert item.weight_variant == "base"
            assert item.source_harness_id == "inkling"
        elif item.domain == "chat" and item.category == "correction_replay":
            assert item.source_message_ids == [user_msg_id]


def test_checkpoint_resume_preemption_and_hard_wake_cutoff():
    window_start = datetime(2026, 12, 1, 23, 0, tzinfo=UTC)
    window_end = datetime(2026, 12, 2, 7, 0, tzinfo=UTC)
    owner = uuid4()

    # 1. Preemption during Stage 2 pauses cleanly with Stage 1 preserved.
    run_state = {
        "run": AgentDreamRun(
            id=uuid4(),
            agent_key="kadan",
            sleep_window_start=window_start,
            sleep_window_end=window_end,
            status="running",
            current_stage="day_review",
            stage_checkpoint={"completed_stages": []},
            runner_id="runner-1",
            worker_id=owner,
            lease_expires_at=window_start + timedelta(minutes=5),
            version=1,
            created_at=window_start,
            updated_at=window_start,
        )
    }

    class FakeDreaming:
        async def get_run(self, key, run_id):
            return run_state["run"]

        async def update_run(self, key, run_id, patch: AgentDreamRunUpdate):
            cur = run_state["run"]
            data = cur.model_dump()
            for f in patch.model_fields_set - {"expected_version"}:
                data[f] = getattr(patch, f)
            if data["status"] != "running":
                data["worker_id"] = None
                data["runner_id"] = None
                data["lease_expires_at"] = None
            data["version"] = cur.version + 1
            run_state["run"] = AgentDreamRun.model_validate(data)
            return run_state["run"]

    services = SimpleNamespace(
        client=SimpleNamespace(),
        settings=SimpleNamespace(hikari_url="http://hikari.local"),
        conversations=SimpleNamespace(all=AsyncMock(return_value=[])),
        routines=SimpleNamespace(
            list_routine_runs=AsyncMock(return_value=RoutineRunPage(items=[], total=0)),
            put_pet_expression=AsyncMock(),
        ),
        dreaming=FakeDreaming(),
    )
    runner = DreamingRunner(services, owner=owner)  # type: ignore[arg-type]
    runner._stage_2_memory_consolidation = AsyncMock(side_effect=asyncio.CancelledError)  # type: ignore[method-assign]

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(
            runner.run_dream_cycle(
                "kadan",
                _make_settings(),
                run_state["run"],
                now_fn=lambda: datetime(2026, 12, 2, 1, 0, tzinfo=UTC),
            )
        )
    assert run_state["run"].status == "paused"
    assert run_state["run"].stage_checkpoint["completed_stages"] == ["day_review"]

    # 2. Hard wake-time cutoff (06:59, 1 min before 07:00 wake) wraps up cleanly without running Stage 2.
    resumed = run_state["run"].model_copy(
        update={
            "status": "running",
            "worker_id": owner,
            "lease_expires_at": datetime(2026, 12, 2, 7, 5, tzinfo=UTC),
        }
    )
    run_state["run"] = resumed
    runner._stage_2_memory_consolidation = AsyncMock(
        side_effect=AssertionError("Must not start Stage 2 past hard wake cutoff")
    )  # type: ignore[method-assign]
    finished = asyncio.run(
        runner.run_dream_cycle(
            "kadan",
            _make_settings(),
            resumed,
            now_fn=lambda: datetime(2026, 12, 2, 6, 59, tzinfo=UTC),
        )
    )
    assert finished.status == "completed"
    assert finished.journal_summary is not None

    # Plain-language summary helper sanity check.
    summary = build_dream_journal_summary(
        chat_corrections=2,
        work_takeaways=3,
        memories_tidied=4,
        topics_read=["Rust traits", "SQLite WAL"],
    )
    assert "Reflected on 2 chat corrections" in summary
    assert "refined 3 Work coding habits" in summary
    assert "tidied 4 memories" in summary
    assert "Rust traits, SQLite WAL" in summary
