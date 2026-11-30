import hashlib
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import UTC, datetime, timedelta
from threading import Barrier
from unittest.mock import Mock
from uuid import uuid4

import pytest
from pydantic import ValidationError
from tsuchi import repository as repository_module
from tsuchi.config import StorageError
from tsuchi.models import (
    OwnerSessionInput,
    WorkActivityInput,
    WorkMachineHeartbeat,
    WorkMachineRegister,
    WorkMachineUpdate,
    WorkProjectInput,
    WorkProjectUpdate,
    WorkRunClaimInput,
    WorkRunInput,
    WorkRunUpdate,
    WorkThreadInput,
    WorkThreadUpdate,
)
from tsuchi.repository import Repository
from tsuchi.routes import create_router
from tsuchi.services import FileStorage
from tsuchi.work_schema import LEGACY_HOST_MACHINE_ID


@pytest.fixture
def repository(tmp_path):
    repo = Repository(tmp_path)
    repo.initialize()
    return repo


@pytest.fixture
def clock(monkeypatch):
    clock = Mock(return_value=datetime(2026, 11, 30, 17, tzinfo=UTC))
    monkeypatch.setattr(repository_module, "utc_now", clock)
    return clock


def register_computer(repository, hostname="laptop", role="remote"):
    return repository.register_work_machine(
        WorkMachineRegister(id=uuid4(), role=role, hostname=hostname, os="windows")
    )


def save_work(repository, machine_id=None, origin_participant_id=None):
    project = repository.create_work_project(
        WorkProjectInput(title="Kadan", root_path="C:/Kadan", machine_id=machine_id)
    )
    thread = repository.create_work_thread(
        WorkThreadInput(
            project_id=project.id,
            title="Build feature",
            harness="codex",
            origin_participant_id=origin_participant_id,
        )
    )
    run = repository.create_work_run(
        thread.id, WorkRunInput(prompt="Implement feature")
    )
    return project, thread, run


def token_hash(name):
    return hashlib.sha256(name.encode()).hexdigest()


def create_device_session(repository, machine_id, name, expires_at=None):
    return repository.create_owner_session(
        OwnerSessionInput(
            kind="work_device",
            machine_id=machine_id,
            token_hash=token_hash(name),
            expires_at=expires_at,
        )
    )


def test_machine_registration_preserves_renamed_display_and_harnesses(
    repository, clock
):
    registration = WorkMachineRegister(
        id=uuid4(),
        role="remote",
        os="windows",
        hostname="laptop",
        harnesses=[{"id": "codex", "auth_source": "local", "models": [{"id": "test"}]}],
    )
    registered = repository.register_work_machine(registration)
    assert registered.online and registered.status == "online"
    assert registered.version == 1
    assert registered.display_name == registered.hostname == "laptop"
    assert (
        registered.last_seen_at
        == registered.created_at
        == registered.updated_at
        == clock()
    )

    renamed = repository.update_work_machine(
        registered.id, WorkMachineUpdate(display_name="Work laptop", expected_version=1)
    )
    with pytest.raises(StorageError) as conflict:
        repository.update_work_machine(
            registered.id,
            WorkMachineUpdate(display_name="Stale name", expected_version=1),
        )
    assert conflict.value.status_code == 409

    clock.return_value += timedelta(seconds=5)
    refreshed = repository.register_work_machine(
        WorkMachineRegister(
            id=registered.id,
            role="remote",
            os="linux",
            hostname="new-host",
            app_version="3",
        )
    )
    assert refreshed.os == "linux"
    assert refreshed.app_version == "3"
    assert refreshed.hostname == "new-host"
    assert refreshed.display_name == renamed.display_name
    assert refreshed.harnesses == registration.harnesses
    assert refreshed.created_at == registered.created_at
    assert refreshed.last_seen_at == refreshed.updated_at == clock()
    assert refreshed.version == renamed.version + 1

    explicitly_renamed = repository.register_work_machine(
        registration.model_copy(update={"display_name": "New name", "harnesses": []})
    )
    assert explicitly_renamed.display_name == "New name"
    assert explicitly_renamed.harnesses == []


def test_machine_liveness_heartbeat_and_explicit_offline(repository, clock):
    machine = register_computer(repository)
    clock.return_value += timedelta(seconds=34)
    assert repository.get_work_machine(machine.id).online
    clock.return_value += timedelta(seconds=1)
    stale = repository.list_work_machines()[0]
    assert stale.status == "offline"
    assert not stale.online
    assert stale.version == machine.version
    with repository.connect() as db:
        assert db.execute("SELECT status FROM work_machines").fetchone()[0] == "online"

    heartbeat = repository.heartbeat_work_machine(
        machine.id,
        WorkMachineHeartbeat(
            os="macos", hostname="new-host", app_version="2", harnesses=[{"id": "grok"}]
        ),
    )
    assert heartbeat.status == "online" and heartbeat.online
    assert heartbeat.last_seen_at == clock()
    assert heartbeat.hostname == "new-host"
    assert heartbeat.display_name == machine.display_name
    assert heartbeat.os == "macos"
    assert heartbeat.app_version == "2"
    assert heartbeat.harnesses == [{"id": "grok"}]
    offline = repository.mark_work_machine_offline(machine.id)
    assert offline.status == "offline" and not offline.online
    assert offline.last_seen_at == heartbeat.last_seen_at
    renewed = repository.heartbeat_work_machine(machine.id, WorkMachineHeartbeat())
    assert renewed.online and renewed.harnesses == heartbeat.harnesses


def test_offline_machine_delete_cascades_only_its_work_and_revokes_tokens(
    repository, clock
):
    target = register_computer(repository, "target")
    other = register_computer(repository, "other")
    project, thread, run = save_work(repository, target.id)
    other_project, other_thread, other_run = save_work(repository, other.id)
    for related_thread, related_run in [(thread, run), (other_thread, other_run)]:
        repository.append_work_activity(
            related_thread.id,
            [
                WorkActivityInput(
                    id=str(related_run.id),
                    run_id=related_run.id,
                    kind="status",
                    text="saved",
                )
            ],
        )
    deleted_session = create_device_session(repository, target.id, "target token")
    other_session = create_device_session(repository, other.id, "other token")

    with pytest.raises(StorageError) as conflict:
        repository.delete_work_machine(target.id)
    assert conflict.value.status_code == 409
    assert (
        repository.resolve_owner_session(token_hash("target token")) == deleted_session
    )

    clock.return_value += timedelta(
        seconds=36
    )  # Effective offline despite the stored status.
    repository.delete_work_machine(target.id)
    assert [m.id for m in repository.list_work_machines()] == [other.id]
    assert [p.id for p in repository.list_work_projects()] == [other_project.id]
    assert [t.id for t in repository.list_work_threads()] == [other_thread.id]
    assert [r.id for r in repository.list_work_runs()] == [other_run.id]
    assert len(repository.list_work_activity(other_thread.id)) == 1
    assert repository.resolve_owner_session(token_hash("target token")) is None
    assert repository.resolve_owner_session(token_hash("other token")) == other_session
    with repository.connect() as db:
        assert not db.execute(
            "SELECT 1 FROM work_activity WHERE thread_id = ?", (str(thread.id),)
        ).fetchone()
        row = db.execute(
            "SELECT machine_id, revoked_at FROM owner_sessions WHERE id = ?",
            (str(deleted_session.id),),
        ).fetchone()
        assert tuple(row) == (None, clock().isoformat())
    with pytest.raises(StorageError) as missing:
        repository.get_work_project(project.id)
    assert missing.value.status_code == 404


def test_machine_inheritance_filtering_and_live_metadata(repository, clock):
    host = register_computer(repository, "main", role="host")
    remote = register_computer(repository, "laptop")
    participant = uuid4()
    host_project, host_thread, host_run = save_work(repository)
    project, thread, run = save_work(repository, remote.id, participant)
    assert (
        host_project.machine_id
        == host_thread.machine_id
        == host_run.machine_id
        == host.id
    )
    assert project.machine_id == thread.machine_id == run.machine_id == remote.id
    assert project.root_path == host_project.root_path
    assert project.machine_name == thread.machine_name == "laptop"
    assert project.machine_online and thread.machine_online
    assert repository.get_work_thread(thread.id).origin_participant_id == participant
    assert repository.list_work_projects(remote.id) == [project]
    assert [
        t.id for t in repository.list_work_threads(machine_id=remote.id, query="codex")
    ] == [thread.id]
    assert [t.id for t in repository.list_work_threads(query="laptop")] == [thread.id]
    assert (
        repository.list_work_threads(machine_id=remote.id, project_id=host_project.id)
        == []
    )
    assert repository.list_work_runs(machine_id=remote.id, active_only=True) == [run]
    assert (
        repository.list_work_runs(machine_id=remote.id, thread_id=host_thread.id) == []
    )

    with pytest.raises(StorageError) as duplicate:
        repository.create_work_project(
            WorkProjectInput(
                title="Duplicate", root_path=project.root_path, machine_id=remote.id
            )
        )
    assert duplicate.value.status_code == 409
    with pytest.raises(StorageError) as mismatch:
        repository.update_work_project(
            project.id,
            WorkProjectUpdate(
                title=project.title,
                root_path=project.root_path,
                machine_id=host.id,
                expected_version=project.version,
            ),
        )
    assert mismatch.value.status_code == 409

    repository.update_work_machine(
        remote.id,
        WorkMachineUpdate(display_name="Renamed", expected_version=remote.version),
    )
    repository.mark_work_machine_offline(remote.id)
    updated_project = repository.get_work_project(project.id)
    updated_thread = repository.list_work_threads(machine_id=remote.id)[0]
    assert updated_project.machine_name == updated_thread.machine_name == "Renamed"
    assert not updated_project.machine_online and not updated_thread.machine_online
    assert updated_thread.origin_participant_id == participant


def test_claim_and_reclaim_are_machine_scoped(repository, clock):
    first = register_computer(repository, "first")
    second = register_computer(repository, "second")
    _, thread, run = save_work(repository, first.id)
    _, _, second_run = save_work(repository, second.id)
    request = WorkRunClaimInput(
        machine_id=first.id,
        owner_id=uuid4(),
        lease_expires_at=clock() + timedelta(seconds=90),
    )
    claimed = repository.claim_work_run(request)
    assert claimed.id == run.id
    assert (
        claimed.owner_id == request.owner_id
        and claimed.lease_expires_at == request.lease_expires_at
    )
    assert claimed.status == "preparing" and claimed.version == run.version + 1
    parent = repository.get_work_thread(thread.id)
    assert parent.run_status == "preparing" and parent.bucket == "working"
    assert repository.claim_work_run(request) is None
    assert repository.get_work_run(second_run.id).status == "queued"
    assert (
        repository.claim_work_run(
            request.model_copy(update={"stale_before": request.lease_expires_at})
        )
        is None
    )

    with pytest.raises(StorageError) as mismatch:
        repository.update_work_run(
            run.id,
            WorkRunUpdate(
                status="failed", machine_id=second.id, expected_version=claimed.version
            ),
        )
    assert mismatch.value.status_code == 409
    assert repository.get_work_run(run.id) == claimed

    clock.return_value = request.lease_expires_at
    second_request = WorkRunClaimInput(
        machine_id=second.id,
        owner_id=uuid4(),
        lease_expires_at=clock() + timedelta(seconds=90),
    )
    assert repository.claim_work_run(second_request).id == second_run.id
    assert repository.claim_work_run(second_request) is None
    assert repository.get_work_run(run.id) == claimed

    reclaim = WorkRunClaimInput(
        machine_id=first.id,
        owner_id=uuid4(),
        lease_expires_at=clock() + timedelta(seconds=90),
        stale_before=clock() - timedelta(microseconds=1),
    )
    assert repository.claim_work_run(reclaim) is None
    reclaimed = repository.claim_work_run(
        reclaim.model_copy(update={"stale_before": clock()})
    )
    assert reclaimed.id == run.id and reclaimed.owner_id == reclaim.owner_id
    assert reclaimed.version == claimed.version + 1
    assert (
        repository.update_work_run(
            run.id,
            WorkRunUpdate(
                status="completed",
                machine_id=first.id,
                expected_version=reclaimed.version,
            ),
        ).status
        == "completed"
    )


def test_claim_keeps_followups_behind_live_run_and_serializes_claimants(
    repository, clock
):
    machine = register_computer(repository)
    _, thread, first = save_work(repository, machine.id)
    followup = repository.create_work_run(
        thread.id, WorkRunInput(prompt="Follow up", mode="queue")
    )
    ready = Barrier(2, timeout=10)

    def claim():
        request = WorkRunClaimInput(
            machine_id=machine.id,
            owner_id=uuid4(),
            lease_expires_at=clock() + timedelta(seconds=90),
        )
        ready.wait()
        return repository.claim_work_run(request)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: claim(), range(2)))
    assert [result.id for result in results if result] == [first.id]
    claimed = repository.get_work_run(first.id)
    assert claimed.version == first.version + 1
    assert repository.get_work_run(followup.id).status == "queued"

    repository.update_work_run(
        first.id, WorkRunUpdate(status="completed", expected_version=claimed.version)
    )
    request = WorkRunClaimInput(
        machine_id=machine.id,
        owner_id=uuid4(),
        lease_expires_at=clock() + timedelta(seconds=90),
    )
    assert repository.claim_work_run(request).id == followup.id


def test_run_id_collision_cannot_change_machine_ownership(repository):
    host = register_computer(repository, "host")
    remote = register_computer(repository, "remote")
    _, _, host_run = save_work(repository, host.id)
    _, remote_thread, remote_run = save_work(repository, remote.id)
    with pytest.raises(StorageError) as conflict:
        repository.create_work_run(
            remote_thread.id, WorkRunInput(id=host_run.id, prompt="Collision")
        )
    assert conflict.value.status_code == 409
    assert repository.get_work_run(host_run.id) == host_run
    assert repository.list_work_runs(machine_id=remote.id) == [remote_run]


def test_post_claim_forwards_validated_machine_request(clock):
    repository = Mock(spec=Repository)
    repository.claim_work_run.return_value = None
    router = create_router(repository, Mock(spec=FileStorage))
    route = next(
        route
        for route in router.routes
        if route.path == "/api/work/runs/claim" and route.methods == {"POST"}
    )
    request = WorkRunClaimInput(
        machine_id=uuid4(),
        owner_id=uuid4(),
        lease_expires_at=clock() + timedelta(seconds=90),
    )
    assert route.endpoint(request) is None
    repository.claim_work_run.assert_called_once_with(request)


def test_durable_tokens_survive_restart_and_can_be_filtered_and_revoked(
    repository, clock
):
    first = register_computer(repository, "first")
    second = register_computer(repository, "second")
    first_device = create_device_session(repository, first.id, "first")
    another_device = create_device_session(repository, first.id, "another")
    second_device = create_device_session(repository, second.id, "second")
    browser = repository.create_owner_session(
        OwnerSessionInput(
            token_hash=token_hash("browser"), expires_at=clock() + timedelta(days=1)
        )
    )
    assert "token_hash" not in first_device.model_dump()
    assert first_device.expires_at is None
    clock.return_value += timedelta(minutes=16)
    restarted = Repository(repository.data_dir)
    restarted.initialize()
    touched = restarted.resolve_owner_session(
        token_hash("first"), extend_ttl_seconds=60
    )
    assert touched.id == first_device.id
    assert touched.last_used_at == clock()
    assert touched.expires_at is None
    assert restarted.list_owner_sessions(kind="browser") == [browser]
    assert {s.id for s in restarted.list_owner_sessions(kind="work_device")} == {
        first_device.id,
        another_device.id,
        second_device.id,
    }
    assert restarted.list_owner_sessions(kind="work_device", machine_id=second.id) == [
        second_device
    ]
    assert {s.id for s in restarted.list_owner_sessions(machine_id=first.id)} == {
        first_device.id,
        another_device.id,
    }

    assert restarted.revoke_owner_session(first_device.id)
    assert not restarted.revoke_owner_session(first_device.id)
    assert restarted.resolve_owner_session(token_hash("first")) is None
    assert restarted.revoke_work_machine_sessions(first.id).revoked == 1
    assert restarted.revoke_work_machine_sessions(first.id).revoked == 0
    assert restarted.resolve_owner_session(token_hash("another")) is None
    assert (
        restarted.resolve_owner_session(token_hash("second"), touch=False)
        == second_device
    )
    assert restarted.resolve_owner_session(token_hash("browser")) is not None


def test_device_session_validates_machine_and_honors_explicit_expiry(repository, clock):
    with pytest.raises(ValidationError, match="Browser sessions require an expiry"):
        OwnerSessionInput(token_hash=token_hash("browser"))
    with pytest.raises(
        ValidationError, match="Work device sessions require a computer"
    ):
        OwnerSessionInput(kind="work_device", token_hash=token_hash("orphaned"))
    with pytest.raises(StorageError) as missing:
        create_device_session(repository, uuid4(), "unknown")
    assert missing.value.status_code == 404
    machine = register_computer(repository)
    expiry = clock() + timedelta(minutes=30)
    create_device_session(repository, machine.id, "temporary", expires_at=expiry)
    clock.return_value += timedelta(minutes=16)
    assert (
        repository.resolve_owner_session(
            token_hash("temporary"), extend_ttl_seconds=86400
        ).expires_at
        == expiry
    )
    clock.return_value = expiry
    assert repository.resolve_owner_session(token_hash("temporary")) is None
    assert repository.list_owner_sessions() == []


@pytest.mark.parametrize("partial_upgrade", [False, True])
def test_legacy_database_upgrade_preserves_work_and_sessions_and_adopts_host(
    tmp_path, clock, partial_upgrade
):
    repository = Repository(tmp_path)
    project_id, thread_id, run_id, browser_id = [uuid4() for _ in range(4)]
    timestamp = (clock() - timedelta(days=1)).isoformat()
    work_fields = {"created_at": timestamp, "updated_at": timestamp, "version": 7}
    project = {
        "id": str(project_id),
        "title": "Legacy project",
        "root_path": "C:/Kadan",
        **work_fields,
    }
    thread = {
        "id": str(thread_id),
        "project_id": str(project_id),
        "harness": "codex",
        "title": "Legacy thread",
        "bucket": "working",
        "run_status": "queued",
        "client_request_id": "old-thread-request",
        **work_fields,
    }
    run = {
        "id": str(run_id),
        "thread_id": str(thread_id),
        "ordinal": 3,
        "status": "queued",
        "prompt": "Original prompt",
        "client_request_id": "old-run-request",
        **work_fields,
    }
    activity = {
        "id": "old-event",
        "thread_id": str(thread_id),
        "run_id": str(run_id),
        "kind": "assistant_message",
        "position": 4,
        "created_at": timestamp,
        "text": "Saved output",
    }
    with closing(sqlite3.connect(repository.database_path)) as db:
        db.executescript("""
            CREATE TABLE work_projects (
                id TEXT PRIMARY KEY, root_path TEXT NOT NULL UNIQUE, updated_at TEXT NOT NULL,
                data TEXT NOT NULL
            );
            CREATE TABLE work_threads (
                id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES work_projects(id),
                client_request_id TEXT UNIQUE, bucket TEXT NOT NULL, run_status TEXT NOT NULL,
                snoozed_until TEXT, updated_at TEXT NOT NULL, data TEXT NOT NULL
            );
            CREATE TABLE work_runs (
                id TEXT PRIMARY KEY, thread_id TEXT NOT NULL REFERENCES work_threads(id) ON DELETE CASCADE,
                client_request_id TEXT UNIQUE, ordinal INTEGER NOT NULL, status TEXT NOT NULL,
                updated_at TEXT NOT NULL, data TEXT NOT NULL
            );
            CREATE TABLE work_activity (
                id TEXT PRIMARY KEY, thread_id TEXT NOT NULL REFERENCES work_threads(id) ON DELETE CASCADE,
                position INTEGER NOT NULL, run_id TEXT, created_at TEXT NOT NULL, data TEXT NOT NULL
            );
            CREATE TABLE owner_sessions (
                id TEXT PRIMARY KEY, token_hash TEXT NOT NULL UNIQUE, label TEXT NOT NULL,
                client_ip TEXT, created_at TEXT NOT NULL, last_used_at TEXT NOT NULL,
                expires_at TEXT NOT NULL, revoked_at TEXT
            );
        """)
        db.execute(
            "INSERT INTO work_projects VALUES (?, ?, ?, ?)",
            (str(project_id), project["root_path"], timestamp, json.dumps(project)),
        )
        db.execute(
            "INSERT INTO work_threads VALUES (?, ?, ?, ?, ?, NULL, ?, ?)",
            (
                str(thread_id),
                str(project_id),
                thread["client_request_id"],
                "working",
                "queued",
                timestamp,
                json.dumps(thread),
            ),
        )
        db.execute(
            "INSERT INTO work_runs VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                str(run_id),
                str(thread_id),
                run["client_request_id"],
                3,
                "queued",
                timestamp,
                json.dumps(run),
            ),
        )
        db.execute(
            "INSERT INTO work_activity VALUES (?, ?, ?, ?, ?, ?)",
            (
                "old-event",
                str(thread_id),
                4,
                str(run_id),
                timestamp,
                json.dumps(activity),
            ),
        )
        db.execute(
            "INSERT INTO owner_sessions VALUES (?, ?, 'Old browser', NULL, ?, ?, ?, NULL)",
            (
                str(browser_id),
                token_hash("old browser"),
                timestamp,
                timestamp,
                (clock() + timedelta(days=1)).isoformat(),
            ),
        )
        if partial_upgrade:
            for table in ("work_projects", "work_threads", "work_runs"):
                db.execute(f"ALTER TABLE {table} ADD COLUMN machine_id TEXT")
        db.commit()

    for _ in range(2):
        repository.initialize()
        assert [m.id for m in repository.list_work_machines()] == [
            LEGACY_HOST_MACHINE_ID
        ]
        for table, legacy in [
            ("work_projects", project),
            ("work_threads", thread),
            ("work_runs", run),
        ]:
            with repository.connect() as db:
                rows = db.execute(
                    f"SELECT machine_id, data, updated_at FROM {table}"
                ).fetchall()
                assert len(rows) == 1
                machine_id, data, updated_at = rows[0]
                assert machine_id == str(LEGACY_HOST_MACHINE_ID)
                assert json.loads(data) == {**legacy, "machine_id": machine_id}
                assert updated_at == timestamp
                assert not db.execute("PRAGMA foreign_key_check").fetchall()
        assert repository.get_work_project(project_id).version == 7
        assert (
            repository.get_work_thread(thread_id).client_request_id
            == "old-thread-request"
        )
        assert repository.get_work_run(run_id).ordinal == 3
        assert repository.list_work_activity(thread_id)[0].text == "Saved output"
        old_browser = repository.resolve_owner_session(
            token_hash("old browser"), touch=False
        )
        assert old_browser.id == browser_id and old_browser.kind == "browser"
        assert old_browser.machine_id is None

    remote = register_computer(repository, "other computer")
    remote_project, _, _ = save_work(repository, remote.id)
    host = register_computer(repository, "real host", role="host")
    assert {m.id for m in repository.list_work_machines()} == {host.id, remote.id}
    records = [
        repository.get_work_project(project_id),
        repository.get_work_thread(thread_id),
        repository.get_work_run(run_id),
    ]
    for record in records:
        assert record.machine_id == host.id
        assert record.version == 7 and record.updated_at.isoformat() == timestamp
    assert repository.get_work_project(project_id).machine_name == "real host"
    assert repository.get_work_project(remote_project.id).machine_id == remote.id
    assert repository.list_work_activity(thread_id)[0].run_id == run_id
    with repository.connect() as db:
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
    repository.initialize()
    assert {m.id for m in repository.list_work_machines()} == {host.id, remote.id}


def test_upgrade_removes_single_column_path_index_when_machine_id_exists(repository):
    machine = register_computer(repository)
    project, thread, run = save_work(repository, machine.id)
    with repository.connect(write=True) as db:
        db.execute("CREATE UNIQUE INDEX legacy_root_path ON work_projects(root_path)")
    repository.initialize()
    second = register_computer(repository)
    second_project, _, _ = save_work(repository, second.id)
    assert second_project.root_path == project.root_path
    assert repository.get_work_project(project.id).machine_id == machine.id
    assert repository.get_work_thread(thread.id).machine_id == machine.id
    assert repository.get_work_run(run.id).machine_id == machine.id


def test_host_registration_adopts_work_created_by_legacy_callers(repository):
    project, thread, run = save_work(repository)
    assert project.machine_id == LEGACY_HOST_MACHINE_ID
    host = register_computer(repository, "real host", role="host")
    assert repository.get_work_project(project.id).machine_id == host.id
    assert repository.get_work_thread(thread.id).machine_id == host.id
    assert repository.get_work_run(run.id).machine_id == host.id
    updated = repository.update_work_thread(
        thread.id,
        WorkThreadUpdate(title="Renamed thread", expected_version=thread.version + 1),
    )
    assert updated.machine_id == host.id


def test_host_adoption_conflict_keeps_both_projects_and_their_work(repository):
    legacy_project, legacy_thread, legacy_run = save_work(repository)
    registered = register_computer(repository)
    remote_project, remote_thread, remote_run = save_work(repository, registered.id)
    with pytest.raises(StorageError) as conflict:
        repository.register_work_machine(
            WorkMachineRegister(
                id=registered.id,
                role="host",
                hostname=registered.hostname,
                os=registered.os,
            )
        )
    assert conflict.value.status_code == 409
    assert repository.get_work_machine(registered.id) == registered
    for records in (
        (legacy_project, legacy_thread, legacy_run),
        (remote_project, remote_thread, remote_run),
    ):
        project, thread, run = records
        assert repository.get_work_project(project.id) == project
        assert repository.get_work_thread(thread.id).machine_id == thread.machine_id
        assert repository.get_work_run(run.id) == run
