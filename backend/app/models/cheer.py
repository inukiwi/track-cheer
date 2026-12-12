import uuid
from datetime import UTC, datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class CheerMessage(Base):
    """Represents a cheer message sent by a supporter."""

    __tablename__ = "cheer_messages"
    __table_args__ = (
        Index(
            "ix_cheer_messages_pending",
            "race_uid",
            "timestamp",
            postgresql_where=text("is_delivered = false"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    """Unique identifier for the cheer message."""

    race_uid: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("races.uid", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    """Identifier of the race this cheer message is associated with."""

    sender_name: Mapped[str] = mapped_column(String(50), default="Supporter")
    """Name of the supporter who sent the cheer message."""

    message_text: Mapped[str | None] = mapped_column(String(500), nullable=True)
    """Text content of the cheer message."""

    filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    """Filename of the audio file associated with the cheer message, if any."""

    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        server_default=func.now(),
    )
    """Timestamp of when the cheer message was created."""

    is_delivered: Mapped[bool] = mapped_column(default=False, nullable=False)
    """Flag indicating whether the cheer message has been delivered to the athlete."""

    @property
    def audio_url(self) -> str | None:
        """Relative URL to stream the audio cheer, if an audio file exists."""
        if self.filename:
            return f"/api/races/{self.race_uid}/cheers/audio/{self.id}"
        return None
