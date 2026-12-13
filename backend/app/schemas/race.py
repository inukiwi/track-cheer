import math
import uuid
from datetime import UTC, datetime
from typing import Annotated

from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict, Field, field_validator

from app.core.config import settings
from app.lib.validators import NonBlankStr
from app.models.race import RaceStatus
from app.schemas.cheer import CheerResponse


def _to_utc(value: datetime) -> datetime:
    return value.astimezone(UTC)


UtcDatetime = Annotated[AwareDatetime, AfterValidator(_to_utc)]


class RouteCoordinate(BaseModel):
    """Represents a GPS coordinate in the planned route."""

    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)


class RaceCreate(BaseModel):
    """Data required to create a new race session."""

    name: NonBlankStr = Field(default="Untitled Race", min_length=1, max_length=255)
    scheduled_start_at: UtcDatetime | None = None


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
    status: RaceStatus = RaceStatus.INACTIVE
    scheduled_start_at: datetime | None = None
    last_telemetry_at: datetime | None = None
    wearable_battery_pct: int | None = Field(default=None, ge=0, le=100)
    phone_battery_pct: int | None = Field(default=None, ge=0, le=100)
    user_uid: uuid.UUID | None = None
    username: str | None = None
    route: list[RouteCoordinate] = Field(default_factory=list)

    model_config = ConfigDict(from_attributes=True)


class TelemetrySubmitResponse(BaseModel):
    """Status update and pending messages."""

    status: str
    pending_messages: list[CheerResponse] = Field(default_factory=list)


class RaceTelemetryPayload(BaseModel):
    """Live telemetry data for a race session."""

    gps_data: list[tuple[int, float, float]] = Field(default_factory=list)
    hr_data: list[tuple[int, int]] = Field(default_factory=list)
    wearable_battery_pct: int | None = Field(default=None, ge=0, le=100)
    phone_battery_pct: int | None = Field(default=None, ge=0, le=100)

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
