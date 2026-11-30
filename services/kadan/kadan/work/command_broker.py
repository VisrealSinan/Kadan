"""In-memory rendezvous between filesystem callers and outbound sidecar polls."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from uuid import UUID, uuid4

from ..api.config import ServiceError
from ..api.pydantic_models.work import (
    WorkMachineCommand,
    WorkMachineCommandKind,
    WorkMachineCommandResult,
)


@dataclass
class PendingCommand:
    machine_id: UUID
    command: WorkMachineCommand
    result: asyncio.Future[WorkMachineCommandResult]
    dispatched: bool = False


class WorkCommandBroker:
    def __init__(self):
        self._pending: dict[UUID, PendingCommand] = {}
        self._events: dict[UUID, asyncio.Event] = {}
        self._listeners: dict[UUID, float] = {}

    def _event_for(self, machine_id: UUID) -> asyncio.Event:
        event = self._events.get(machine_id)
        if event is None:
            event = asyncio.Event()
            self._events[machine_id] = event
        return event

    def has_listener(self, machine_id: UUID) -> bool:
        return self._listeners.get(machine_id, 0) > asyncio.get_running_loop().time()

    def disconnect(self, machine_id: UUID, error: str) -> None:
        self._listeners.pop(machine_id, None)
        event = self._events.pop(machine_id, None)
        if event is not None:
            event.set()
        for pending in self._pending.values():
            if pending.machine_id == machine_id and not pending.result.done():
                pending.result.set_result(
                    WorkMachineCommandResult(
                        ok=False, error=error, error_code="computer_offline", status=409
                    )
                )

    async def dispatch(
        self,
        machine_id: UUID,
        kind: WorkMachineCommandKind,
        path: str | None,
        *,
        timeout: float = 30,
    ) -> dict:
        command = WorkMachineCommand(id=uuid4(), kind=kind, payload={"path": path})
        result = asyncio.get_running_loop().create_future()
        self._pending[command.id] = PendingCommand(machine_id, command, result)
        self._event_for(machine_id).set()
        try:
            reply = await asyncio.wait_for(result, timeout)
        except TimeoutError as exc:
            raise ServiceError(
                "This computer did not respond. Open Kadan there and try again.",
                504,
                "computer_timeout",
            ) from exc
        finally:
            self._pending.pop(command.id, None)
        if not reply.ok or reply.result is None:
            raise ServiceError(
                reply.error or "This computer could not open the folder.",
                reply.status or 502,
                reply.error_code or "computer_error",
            )
        return reply.result

    async def poll(
        self, machine_id: UUID, *, timeout: float = 25
    ) -> WorkMachineCommand | None:
        self._listeners[machine_id] = asyncio.get_running_loop().time() + timeout + 10
        try:
            async with asyncio.timeout(timeout):
                while True:
                    event = self._event_for(machine_id)
                    for pending in self._pending.values():
                        if (
                            pending.machine_id == machine_id
                            and not pending.dispatched
                            and not pending.result.done()
                        ):
                            pending.dispatched = True
                            return pending.command
                    event.clear()
                    await event.wait()
        except TimeoutError:
            return None

    def complete(
        self, machine_id: UUID, command_id: UUID, reply: WorkMachineCommandResult
    ) -> None:
        pending = self._pending.get(command_id)
        if (
            pending is None
            or pending.machine_id != machine_id
            or not pending.dispatched
        ):
            raise ServiceError(
                "That folder request has ended.", 404, "command_not_found"
            )
        if not pending.result.done():
            pending.result.set_result(reply)
