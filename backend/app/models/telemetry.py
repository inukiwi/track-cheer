import uuid
from datetime import UTC, datetime

from sqlalchemy import (
    BigInteger,
    DateTime,
    Double,
    ForeignKey,
    Integer,
    SmallInteger,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class RaceGpsPoint(Base):
    """Normalized GPS telemetry sample for a race session, keyed by (race_uid, timestamp)."""

    __tablename__ = "race_gps_points"

    race_uid: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("races.uid", ondelete="CASCADE"),
        primary_key=True,
    )
    timestamp: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    latitude: Mapped[float] = mapped_column(Double, nullable=False)
    longitude: Mapped[float] = mapped_column(Double, nullable=False)


class RaceHrPoint(Base):
    """Normalized heart-rate telemetry sample for a race session, keyed by (race_uid, timestamp)."""

    __tablename__ = "race_hr_points"

    race_uid: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("races.uid", ondelete="CASCADE"),
        primary_key=True,
    )
    timestamp: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    bpm: Mapped[int] = mapped_column(SmallInteger, nullable=False)


class TelemetryBatch(Base):
    """Idempotency and sequence-tracking record for uploaded telemetry batches."""

    __tablename__ = "telemetry_batches"
    __table_args__ = (
        UniqueConstraint(
            "race_uid",
            "client_session_id",
            "seq",
            name="uq_telemetry_batches_race_session_seq",
        ),
    )

    race_uid: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("races.uid", ondelete="CASCADE"),
        primary_key=True,
    )
    batch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
    )
    client_session_id: Mapped[str] = mapped_column(String(64), nullable=False)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    gps_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    hr_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        server_default=func.now(),
    )
