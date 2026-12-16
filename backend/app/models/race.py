import enum
import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
    inspect,
    text,
)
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


class RaceSessionType(enum.StrEnum):
    RACE = "race"
    PRACTICE = "practice"


class Race(Base):
    """Represents a race or practice session with optional planned route, HR, and GPS data."""

    __tablename__ = "races"
    __table_args__ = (
        UniqueConstraint("user_uid", "slug", name="uq_races_user_uid_slug"),
        CheckConstraint("session_type IN ('race', 'practice')", name="ck_races_session_type"),
        Index(
            "ix_races_active_last_telemetry",
            "last_telemetry_at",
            postgresql_where=text("status = 'active'"),
        ),
        Index(
            "ix_races_starting_soon_pending",
            "scheduled_start_at",
            postgresql_where=text(
                "status = 'inactive' AND scheduled_start_at IS NOT NULL "
                "AND starting_soon_notified_at IS NULL"
            ),
        ),
        Index(
            "ix_races_practice_activity",
            "last_telemetry_at",
            "created_at",
            postgresql_where=text("session_type = 'practice'"),
        ),
    )

    uid: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    """Unique identifier for the race session."""

    slug: Mapped[str] = mapped_column(String(255), nullable=False)
    """URL-safe slug for the race session, unique per owning user."""

    name: Mapped[str] = mapped_column(String(255), default="Untitled Race", nullable=False)
    """Name or title of the race session."""

    session_type: Mapped[str] = mapped_column(
        String(50),
        default=RaceSessionType.RACE.value,
        server_default=RaceSessionType.RACE.value,
        nullable=False,
    )
    """Type of tracking session (race or practice)."""

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        server_default=func.now(),
    )
    """Creation timestamp for the session (UTC)."""

    status: Mapped[str] = mapped_column(
        String(50),
        default=RaceStatus.INACTIVE.value,
        server_default=RaceStatus.INACTIVE.value,
        nullable=False,
    )
    """Current status of the race session (inactive, active, finished)."""

    scheduled_start_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    """Optional scheduled start timestamp for the race session (UTC)."""

    starting_soon_notified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    """Timestamp when subscribers were notified that the race is about to start."""

    started_notified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    """Timestamp when subscribers were notified that the race has started."""

    last_telemetry_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    """Timestamp of the last telemetry data received."""

    route: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    """A list of GPS coordinates representing the planned route."""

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

    @property
    def username(self) -> str | None:
        """Return the owning user's username if the user relationship is loaded."""
        if "user" in inspect(self).unloaded:
            return None
        return self.user.username if self.user is not None else None

    @property
    def user_display_name(self) -> str | None:
        """Return the owning user's display name if the user relationship is loaded."""
        if "user" in inspect(self).unloaded:
            return None
        return self.user.display_name if self.user is not None else None
