"""Server-owned reconciliation of Work state while desktops are disconnected."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime
from typing import TYPE_CHECKING
from uuid import UUID, uuid5

from ..api.config import ServiceError
from ..api.pydantic_models.work import WorkRun
from .runner import emit_work_wakeup

if TYPE_CHECKING:
    from ..api.services import LocalServices

logger = logging.getLogger(__name__)


class WorkCentralReconciler:
    def __init__(self, services: LocalServices):
        self.services = services
        self.task: asyncio.Task | None = None
        self.pending_wakeups: dict[UUID, WorkRun] = {}

    def start(self) -> None:
        if self.task is None:
            self.task = asyncio.create_task(self.run(), name="kadan-work-reconciler")

    async def close(self) -> None:
        if self.task is not None:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
            self.task = None

    async def run(self) -> None:
        while True:
            try:
                await self.reconcile_once()
            except Exception:
                logger.exception("Could not reconcile Work on Kadan Server")
            await asyncio.sleep(10)

    async def reconcile_once(self) -> None:
        await self.services.work.wake_snoozed()
        rows = await self.services.json_request(
            "Tsuchi", "GET", "/api/work/runs", params={"active_only": "true"}
        )
        now = datetime.now(UTC)
        expired = [
            run
            for row in rows
            if (run := WorkRun.model_validate(row)).lease_expires_at is not None
            and run.lease_expires_at <= now
        ]
        if expired:
            machines = {
                machine.id: machine
                for machine in await self.services.work.list_machines()
            }
            for run in expired:
                machine = machines.get(run.machine_id)
                if machine is None or machine.online:
                    continue
                error = (
                    f"{machine.display_name} went offline before this turn finished."
                )
                try:
                    raw = await self.services.json_request(
                        "Tsuchi",
                        "PUT",
                        f"/api/work/runs/{run.id}",
                        json={
                            "status": "failed",
                            "error": error,
                            "machine_id": str(machine.id),
                            "expected_version": run.version,
                        },
                    )
                except ServiceError as exc:
                    if exc.status in {404, 409}:
                        continue
                    raise
                failed = WorkRun.model_validate(raw)
                if not failed.wakeup_delivered:
                    self.pending_wakeups[run.id] = failed

        for run_id, run in list(self.pending_wakeups.items()):
            try:
                thread = await self.services.work.get_thread(run.thread_id)
                sent = await emit_work_wakeup(
                    self.services,
                    thread,
                    event_id=uuid5(run.id, "work-done"),
                    payload={
                        "event_type": "thread_settled",
                        "status": "failed",
                        "message": "",
                        "error": run.error,
                    },
                )
                if sent:
                    await self.services.json_request(
                        "Tsuchi",
                        "PUT",
                        f"/api/work/runs/{run.id}",
                        json={
                            "status": "failed",
                            "machine_id": str(run.machine_id),
                            "expected_version": run.version,
                            "wakeup_delivered": True,
                        },
                    )
            except ServiceError as exc:
                if exc.status not in {404, 409}:
                    logger.warning(
                        "Could not deliver offline Work wakeup for %s: %s", run.id, exc
                    )
                    continue
            self.pending_wakeups.pop(run_id)
