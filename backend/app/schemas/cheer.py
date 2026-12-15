import uuid
from datetime import datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from app.core.config import settings
from app.lib.validators import DEFAULT_SENDER_NAME, SenderName


def _validate_cheer_text(value: str) -> str:
    stripped = value.strip()
    if not stripped:
        raise ValueError("Message text cannot be empty")
    if len(stripped) > settings.cheer_text_max_length:
        raise ValueError(
            f"Message text cannot exceed {settings.cheer_text_max_length} characters"
        )
    return stripped


CheerText = Annotated[str, AfterValidator(_validate_cheer_text)]


class TextCheerCreate(BaseModel):
    """Schema used when sending a plain text cheer."""

    sender_name: SenderName = Field(default=DEFAULT_SENDER_NAME)
    message_text: CheerText


class CheerResponse(BaseModel):
    """Outbound schema returned to the athlete."""

    id: uuid.UUID
    race_uid: uuid.UUID
    sender_name: str
    message_text: str | None = None
    audio_url: str | None = None
    timestamp: datetime
    is_delivered: bool

    model_config = ConfigDict(from_attributes=True)


class CheerAckRequest(BaseModel):
    """Explicit acknowledgement of delivered cheer message IDs."""

    cheer_ids: list[uuid.UUID] = Field(min_length=1, max_length=500)


class CheerAckResponse(BaseModel):
    """Count of newly acknowledged cheer messages."""

    acked_count: int = Field(ge=0)
