"""Tsuchi client for durable agent routines, routine runs, and follow-up events."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any
from uuid import UUID

from .config import ServiceError
from .pydantic_models.pet_expression import PetExpressionState
from .pydantic_models.routines import (
    AgentHeartbeatPulseUpdate,
    AgentHeartbeatState,
    AgentHeartbeatStateUpdate,
    AgentRoutine,
    AgentRoutineInput,
    AgentRoutineUpdate,
    RoutinePrimaryChatDelivery,
    RoutineRun,
    RoutineRunBucket,
    RoutineRunClaim,
    RoutineRunCreate,
    RoutineRunEventInput,
    RoutineRunPage,
    RoutineRunSource,
    RoutineRunStatus,
    RoutineRunUpdate,
    RoutineTriggerInput,
    RoutineTriggerResult,
)

if TYPE_CHECKING:
    from .services import LocalServices


class RoutinesClient:
    """Typed HTTP wrapper for Tsuchi's routine and routine-run storage routes."""

    def __init__(self, services: LocalServices):
        self.services = services

    @staticmethod
    def routines_path(key: str, routine_id: UUID | None = None) -> str:
        base = f"/api/agents/{key}/routines"
        return base if routine_id is None else f"{base}/{routine_id}"

    @staticmethod
    def runs_path(key: str, run_id: UUID | None = None) -> str:
        base = f"/api/agents/{key}/routine-runs"
        return base if run_id is None else f"{base}/{run_id}"

    @staticmethod
    def heartbeat_path(key: str) -> str:
        return f"/api/agents/{key}/heartbeat"

    async def list_runner_due_routines(
        self, runner_id: str, *, due_before: datetime | None = None
    ) -> list[AgentRoutine]:
        params: dict[str, Any] = {}
        if due_before is not None:
            params["due_before"] = due_before.isoformat()
        rows = await self.services.json_request(
            "Tsuchi",
            "GET",
            f"/api/runners/{runner_id}/due-routines",
            params=params or None,
        )
        return [AgentRoutine.model_validate(row) for row in rows]

    async def claim_routine_run(
        self,
        runner_id: str,
        *,
        worker_id: UUID,
        lease_seconds: int = 60,
        agent_key: str | None = None,
    ) -> RoutineRun | None:
        payload = RoutineRunClaim(
            worker_id=worker_id,
            lease_seconds=lease_seconds,
            agent_key=agent_key,
        )
        raw = await self.services.json_request(
            "Tsuchi",
            "POST",
            f"/api/runners/{runner_id}/routine-runs/claim",
            json=payload.model_dump(mode="json", exclude_none=True),
        )
        if raw is None:
            return None
        return RoutineRun.model_validate(raw)

    async def list_routines(
        self,
        key: str,
        *,
        due_before: datetime | None = None,
        q: str = "",
    ) -> list[AgentRoutine]:
        params: dict[str, Any] = {}
        if due_before is not None:
            params["due_before"] = due_before.isoformat()
        if q:
            params["q"] = q
        rows = await self.services.json_request(
            "Tsuchi",
            "GET",
            self.routines_path(key),
            params=params or None,
        )
        return [AgentRoutine.model_validate(row) for row in rows]

    async def get_routine(self, key: str, routine_id: UUID) -> AgentRoutine:
        raw = await self.services.json_request(
            "Tsuchi", "GET", self.routines_path(key, routine_id)
        )
        routine = AgentRoutine.model_validate(raw)
        if routine.agent_key != key or routine.id != routine_id:
            raise ServiceError("Tsuchi returned the wrong routine.", 502)
        return routine

    async def create_routine(self, key: str, value: AgentRoutineInput) -> AgentRoutine:
        raw = await self.services.json_request(
            "Tsuchi",
            "POST",
            self.routines_path(key),
            json=value.model_dump(mode="json", exclude_none=True),
        )
        return AgentRoutine.model_validate(raw)

    async def update_routine(
        self, key: str, routine_id: UUID, value: AgentRoutineUpdate
    ) -> AgentRoutine:
        raw = await self.services.json_request(
            "Tsuchi",
            "PUT",
            self.routines_path(key, routine_id),
            json=value.model_dump(mode="json", exclude_none=True),
        )
        return AgentRoutine.model_validate(raw)

    async def delete_routine(
        self, key: str, routine_id: UUID, *, expected_version: int | None = None
    ) -> None:
        params = (
            {"expected_version": expected_version}
            if expected_version is not None
            else None
        )
        await self.services.json_request(
            "Tsuchi",
            "DELETE",
            self.routines_path(key, routine_id),
            params=params,
        )

    async def trigger_routine(
        self,
        key: str,
        routine_id: UUID,
        value: RoutineTriggerInput | None = None,
    ) -> RoutineTriggerResult:
        body = (
            value.model_dump(mode="json", exclude_none=True)
            if value is not None
            else {}
        )
        raw = await self.services.json_request(
            "Tsuchi",
            "POST",
            self.routines_path(key, routine_id) + "/trigger",
            json=body,
        )
        return RoutineTriggerResult.model_validate(raw)

    async def list_routine_runs(
        self,
        key: str,
        *,
        bucket: RoutineRunBucket | None = None,
        routine_id: UUID | None = None,
        status: RoutineRunStatus | None = None,
        source: RoutineRunSource | None = None,
        q: str = "",
        limit: int = 50,
        offset: int = 0,
        cursor: str | None = None,
    ) -> RoutineRunPage:
        params: dict[str, Any] = {"limit": limit}
        if bucket is not None:
            params["bucket"] = bucket
        if routine_id is not None:
            params["routine_id"] = str(routine_id)
        if status is not None:
            params["status"] = status
        if source is not None:
            params["source"] = source
        if q:
            params["q"] = q
        if cursor is not None:
            params["cursor"] = cursor
        elif offset > 0:
            params["offset"] = offset
        raw = await self.services.json_request(
            "Tsuchi",
            "GET",
            self.runs_path(key),
            params=params,
        )
        return RoutineRunPage.model_validate(raw)

    async def create_routine_run(self, key: str, value: RoutineRunCreate) -> RoutineRun:
        raw = await self.services.json_request(
            "Tsuchi",
            "POST",
            self.runs_path(key),
            json=value.model_dump(mode="json", exclude_none=True),
        )
        return RoutineRun.model_validate(raw)

    async def get_routine_run(self, key: str, run_id: UUID) -> RoutineRun:
        raw = await self.services.json_request(
            "Tsuchi", "GET", self.runs_path(key, run_id)
        )
        run = RoutineRun.model_validate(raw)
        if run.agent_key != key or run.id != run_id:
            raise ServiceError("Tsuchi returned the wrong routine run.", 502)
        return run

    async def update_routine_run(
        self, key: str, run_id: UUID, value: RoutineRunUpdate
    ) -> RoutineRun:
        payload: dict[str, Any] = {
            "status": value.status,
            "worker_id": str(value.worker_id),
            "lease_expires_at": (
                value.lease_expires_at.isoformat()
                if value.lease_expires_at is not None
                else None
            ),
            "consume_event_ids": [str(eid) for eid in value.consume_event_ids],
            "expected_version": value.expected_version,
        }
        if value.transcript is not None:
            payload["transcript"] = [
                item.model_dump(mode="json") for item in value.transcript
            ]
        if value.append_transcript is not None:
            payload["append_transcript"] = [
                item.model_dump(mode="json") for item in value.append_transcript
            ]
        if "error" in value.model_fields_set:
            payload["error"] = value.error
        raw = await self.services.json_request(
            "Tsuchi",
            "PUT",
            self.runs_path(key, run_id),
            json=payload,
        )
        return RoutineRun.model_validate(raw)

    async def record_primary_chat_delivery(
        self,
        key: str,
        run_id: UUID,
        *,
        worker_id: UUID,
        message_id: UUID,
    ) -> RoutineRun:
        payload = RoutinePrimaryChatDelivery(worker_id=worker_id, message_id=message_id)
        raw = await self.services.json_request(
            "Tsuchi",
            "POST",
            self.runs_path(key, run_id) + "/primary-chat-deliveries",
            json=payload.model_dump(mode="json"),
        )
        return RoutineRun.model_validate(raw)

    async def stop_routine_run(self, key: str, run_id: UUID) -> RoutineRun:
        raw = await self.services.json_request(
            "Tsuchi", "POST", self.runs_path(key, run_id) + "/stop", json={}
        )
        return RoutineRun.model_validate(raw)

    async def acknowledge_routine_run_error(self, key: str, run_id: UUID) -> RoutineRun:
        raw = await self.services.json_request(
            "Tsuchi", "POST", self.runs_path(key, run_id) + "/acknowledge", json={}
        )
        return RoutineRun.model_validate(raw)

    async def enqueue_routine_run_event(
        self, key: str, run_id: UUID, value: RoutineRunEventInput
    ) -> RoutineRun:
        raw = await self.services.json_request(
            "Tsuchi",
            "POST",
            self.runs_path(key, run_id) + "/events",
            json=value.model_dump(mode="json", exclude_none=True),
        )
        return RoutineRun.model_validate(raw)

    async def get_pet_expression(self, key: str) -> PetExpressionState | None:
        raw = await self.services.json_request(
            "Tsuchi", "GET", f"/api/agents/{key}/pet-expression"
        )
        return PetExpressionState.model_validate(raw) if raw is not None else None

    async def put_pet_expression(
        self, key: str, value: PetExpressionState, *, run_id: UUID | None = None
    ) -> None:
        await self.services.json_request(
            "Tsuchi",
            "PUT",
            f"/api/agents/{key}/pet-expression",
            json=value.model_dump(mode="json"),
            params={"run_id": str(run_id)} if run_id is not None else None,
        )

    async def get_heartbeat_state(self, key: str) -> AgentHeartbeatState:
        raw = await self.services.json_request(
            "Tsuchi", "GET", self.heartbeat_path(key)
        )
        state = AgentHeartbeatState.model_validate(raw)
        if state.agent_key != key:
            raise ServiceError(
                "Tsuchi returned heartbeat state for another agent.", 502
            )
        return state

    async def update_heartbeat_state(
        self, key: str, value: AgentHeartbeatStateUpdate
    ) -> AgentHeartbeatState:
        raw = await self.services.json_request(
            "Tsuchi",
            "PUT",
            self.heartbeat_path(key),
            json=value.model_dump(mode="json", exclude_unset=True),
        )
        state = AgentHeartbeatState.model_validate(raw)
        if state.agent_key != key:
            raise ServiceError(
                "Tsuchi returned heartbeat state for another agent.", 502
            )
        return state

    async def update_heartbeat_pulse(
        self, key: str, value: AgentHeartbeatPulseUpdate
    ) -> AgentHeartbeatState:
        raw = await self.services.json_request(
            "Tsuchi",
            "PUT",
            self.heartbeat_path(key) + "/pulse",
            json=value.model_dump(mode="json"),
        )
        state = AgentHeartbeatState.model_validate(raw)
        if state.agent_key != key:
            raise ServiceError(
                "Tsuchi returned heartbeat state for another agent.", 502
            )
        return state
