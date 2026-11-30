import logging
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from fastapi import APIRouter, BackgroundTasks, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator

from ....config import ServiceError
from ....pydantic_models.pet_expression import PetExpressionState
from ....pydantic_models.resources import AgentKey, Resource

router = APIRouter()
logger = logging.getLogger(__name__)


class NoteInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    content: str = Field(min_length=1, max_length=32000)
    expected_version: int = Field(ge=1)
    message_id: UUID = Field(default_factory=uuid4)
    attachment_ids: list[UUID] = Field(default_factory=list, max_length=100)

    @field_validator("attachment_ids")
    @classmethod
    def unique_attachments(cls, value: list[UUID]) -> list[UUID]:
        if len(set(value)) != len(value):
            raise ValueError("Attachment IDs must be unique")
        return value

    @field_validator("content")
    @classmethod
    def nonblank_content(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Message cannot be blank")
        return value


@router.post("/api/agents/{key}/conversations/{conversation_id}/notes")
async def save_note(
    key: AgentKey,
    conversation_id: UUID,
    value: NoteInput,
    request: Request,
    background_tasks: BackgroundTasks,
) -> Resource:
    services = request.app.state.services
    note = await services.save_note(key, conversation_id, value)
    now = datetime.now(UTC)
    expression = PetExpressionState(
        state="writing",
        intensity=1,
        source="activity",
        set_at=now,
        expires_at=now + timedelta(seconds=2.5),
        conversation_id=conversation_id,
    )

    async def publish_expression() -> None:
        try:
            await services.routines.put_pet_expression(key, expression)
        except ServiceError:
            logger.debug("Note expression skipped", exc_info=True)

    background_tasks.add_task(publish_expression)
    return note
