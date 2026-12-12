import enum
import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.cheer import CheerMessage
    from app.models.user import User


class RaceStatus(enum.StrEnum):
    INACTIVE = "inactive"
    ACTIVE = "active"
    FINISHED = "finished"


class Race(Base):
    """Represents a race session with planned route, heart rate data, and GPS data."""

    __tablename__ = "races"
    __table_args__ = (
        Index(
            "ix_races_active_last_telemetry",
            "last_telemetry_at",
            postgresql_where=text("status = 'active'"),
        ),
    )

    uid: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    """Unique identifier for the race session."""

    name: Mapped[str] = mapped_column(String(255), default="Untitled Race", nullable=False)
    """Name or title of the race session."""

    status: Mapped[str] = mapped_column(
        String(50),
        default=RaceStatus.INACTIVE.value,
        server_default=RaceStatus.INACTIVE.value,
        nullable=False,
    )
    """Current status of the race session (inactive, active, finished)."""

    last_telemetry_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    """Timestamp of the last telemetry data received."""

    route: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    """A list of GPS coordinates representing the planned route."""

    hr_data: Mapped[list[tuple[int, int]]] = mapped_column(JSONB, default=list)
    """A list of heart rate data with timestamps."""

    gps_data: Mapped[list[tuple[int, float, float]]] = mapped_column(JSONB, default=list)
    """A list of actual GPS coordinates with timestamps."""

    wearable_battery_pct: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)
    """Latest battery percentage reported by the wearable device."""

    phone_battery_pct: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)
    """Latest battery percentage reported by the phone."""

    user_uid: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.uid"),
        index=True,
        nullable=True,
    )
    user: Mapped["User | None"] = relationship(back_populates="races")
    cheers: Mapped[list["CheerMessage"]] = relationship(passive_deletes=True)
