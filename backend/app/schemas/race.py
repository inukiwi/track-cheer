import math
import uuid
from datetime import UTC, datetime
from typing import Annotated

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from app.core.config import settings
from app.lib.validators import NonBlankStr
from app.models.race import RaceSessionType, RaceStatus
from app.schemas.cheer import CheerResponse


def _to_utc(value: datetime) -> datetime:
    return value.astimezone(UTC)


UtcDatetime = Annotated[AwareDatetime, AfterValidator(_to_utc)]


class RouteCoordinate(BaseModel):
    """Represents a GPS coordinate in the planned route."""

    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)


class RaceCreate(BaseModel):
    """Data required to create a new race or practice session."""

    session_type: RaceSessionType = RaceSessionType.RACE
    name: NonBlankStr | None = Field(default=None, min_length=1, max_length=255)
    scheduled_start_at: UtcDatetime | None = None

    @model_validator(mode="after")
    def validate_and_default_fields(self) -> "RaceCreate":
        if self.name is None:
            self.name = (
                "Practice Session"
                if self.session_type == RaceSessionType.PRACTICE
                else "Untitled Race"
            )
        if self.session_type == RaceSessionType.PRACTICE and self.scheduled_start_at is not None:
            raise ValueError("Practice sessions cannot have a scheduled start time")
        return self


class RaceStatusUpdate(BaseModel):
    """Data required to update the status of a race session."""

    status: RaceStatus


class RaceUpdate(BaseModel):
    """Data allowed when updating an existing race session."""

    name: NonBlankStr | None = Field(default=None, min_length=1, max_length=255)
    status: RaceStatus | None = None
    scheduled_start_at: UtcDatetime | None = None


class RaceResponse(BaseModel):
    """Data returned in response to a race session request."""

    uid: uuid.UUID
    slug: str
    name: str
    session_type: RaceSessionType = RaceSessionType.RACE
    status: RaceStatus = RaceStatus.INACTIVE
    scheduled_start_at: datetime | None = None
    created_at: datetime | None = None
    last_telemetry_at: datetime | None = None
    wearable_battery_pct: int | None = Field(default=None, ge=0, le=100)
    phone_battery_pct: int | None = Field(default=None, ge=0, le=100)
    user_uid: uuid.UUID | None = None
    username: str | None = None
    user_display_name: str | None = None
    route: list[RouteCoordinate] = Field(default_factory=list)

    model_config = ConfigDict(from_attributes=True)

    @field_validator("session_type", mode="before")
    @classmethod
    def default_session_type(cls, value: RaceSessionType | str | None) -> RaceSessionType | str:
        return RaceSessionType.RACE if value is None else value


class RaceTelemetryResponse(BaseModel):
    """Live telemetry snapshot returned to viewers."""

    gps_data: list[tuple[int, float, float]] = Field(default_factory=list)
    hr_data: list[tuple[int, int]] = Field(default_factory=list)
    wearable_battery_pct: int | None = Field(default=None, ge=0, le=100)
    phone_battery_pct: int | None = Field(default=None, ge=0, le=100)
    total_gps_count: int = Field(ge=0)
    total_hr_count: int = Field(ge=0)


class TelemetrySubmitResponse(BaseModel):
    """Ingestion acknowledgement, sequence state, and unacknowledged cheer messages."""

    status: str
    batch_id: uuid.UUID
    client_session_id: str
    seq: int
    duplicate: bool
    gps_inserted: int
    hr_inserted: int
    highest_contiguous_seq: int
    missing_seqs: list[int] = Field(default_factory=list)
    missing_seqs_truncated: bool = False
    last_gps_timestamp: int | None = None
    last_hr_timestamp: int | None = None
    pending_messages: list[CheerResponse] = Field(default_factory=list)


class TelemetrySessionSyncState(BaseModel):
    """Sequence reconciliation state for a single tracker client session."""

    client_session_id: str
    batch_count: int
    max_seq: int | None = None
    highest_contiguous_seq: int
    missing_seqs: list[int] = Field(default_factory=list)
    missing_seqs_truncated: bool = False


class TelemetrySyncResponse(BaseModel):
    """Server-side telemetry watermark and missing-batch reconciliation summary."""

    race_uid: uuid.UUID
    status: RaceStatus
    last_telemetry_at: datetime | None = None
    gps_count: int
    hr_count: int
    last_gps_timestamp: int | None = None
    last_hr_timestamp: int | None = None
    sessions: list[TelemetrySessionSyncState] = Field(default_factory=list)


class RaceTelemetryPayload(BaseModel):
    """Idempotent, sequenced live telemetry batch submitted by a tracking client."""

    batch_id: uuid.UUID
    client_session_id: NonBlankStr = Field(min_length=1, max_length=64)
    seq: int = Field(ge=1)
    gps_data: list[tuple[int, float, float]] = Field(default_factory=list)
    hr_data: list[tuple[int, int]] = Field(default_factory=list)
    wearable_battery_pct: int | None = Field(default=None, ge=0, le=100)
    phone_battery_pct: int | None = Field(default=None, ge=0, le=100)
    acked_cheer_ids: list[uuid.UUID] = Field(default_factory=list, max_length=500)

    @field_validator("gps_data")
    @classmethod
    def validate_gps_data(
        cls,
        points: list[tuple[int, float, float]],
    ) -> list[tuple[int, float, float]]:
        if len(points) > settings.max_telemetry_batch_size:
            raise ValueError(
                f"gps_data batch cannot exceed {settings.max_telemetry_batch_size} points"
            )
        for ts, lat, lon in points:
            if ts < 0:
                raise ValueError("GPS timestamp must be non-negative")
            if not (math.isfinite(lat) and -90.0 <= lat <= 90.0):
                raise ValueError("GPS latitude must be a finite value between -90 and 90")
            if not (math.isfinite(lon) and -180.0 <= lon <= 180.0):
                raise ValueError("GPS longitude must be a finite value between -180 and 180")
        return points

    @field_validator("hr_data")
    @classmethod
    def validate_hr_data(
        cls,
        points: list[tuple[int, int]],
    ) -> list[tuple[int, int]]:
        if len(points) > settings.max_telemetry_batch_size:
            raise ValueError(
                f"hr_data batch cannot exceed {settings.max_telemetry_batch_size} points"
            )
        for ts, bpm in points:
            if ts < 0:
                raise ValueError("HR timestamp must be non-negative")
            if not (0 <= bpm <= 300):
                raise ValueError("Heart rate BPM must be between 0 and 300")
        return points
