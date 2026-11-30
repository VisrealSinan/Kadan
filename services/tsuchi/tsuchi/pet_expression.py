from datetime import UTC
from typing import Literal, Self
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, Field, model_validator

PetExpressionName = Literal[
    "idle",
    "running-right",
    "running-left",
    "waving",
    "jumping",
    "failed",
    "waiting",
    "running",
    "review",
    "drowsy",
    "sleeping",
    "dreaming",
    "stretching",
    "reading",
    "writing",
    "happy",
    "proud",
    "excited",
    "laughing",
    "flirty",
    "shy",
    "caring",
    "confused",
    "startled",
    "smug",
    "sad",
    "annoyed",
]
PetExpressionSource = Literal["sleep", "activity", "decision", "heartbeat"]


class PetExpressionState(BaseModel):
    state: PetExpressionName
    intensity: int = Field(ge=0, le=3, strict=True)
    source: PetExpressionSource
    set_at: AwareDatetime
    expires_at: AwareDatetime
    conversation_id: UUID | None = None

    @model_validator(mode="after")
    def normalize_timestamps(self) -> Self:
        self.set_at = self.set_at.astimezone(UTC)
        self.expires_at = self.expires_at.astimezone(UTC)
        if self.expires_at <= self.set_at:
            raise ValueError("Expression expiry must follow its start")
        return self
