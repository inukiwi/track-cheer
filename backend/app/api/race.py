import asyncio
import logging
import uuid

from fastapi import APIRouter, Query, UploadFile, status
from gpxpy.gpx import GPXException

from app.api.deps import AsyncSessionDependency, CurrentUserDependency, OwnedRaceDependency
from app.core.config import settings
from app.core.errors import AppError
from app.crud import cheer as crud_cheer
from app.crud import race as crud_race
from app.crud.race import TelemetrySequenceConflictError
from app.lib.audio import delete_cheer_audio_files
from app.lib.files import read_upload_within_limit
from app.lib.gpx import extract_route_from_gpx, is_gpx_filename
from app.lib.notifications import notifications_enabled, schedule_race_notification
from app.lib.telemetry import build_status_event, build_telemetry_events, normalize_telemetry_batch
from app.lib.viewer_hub import viewer_hub
from app.models.race import RaceSessionType, RaceStatus
from app.schemas.cheer import CheerResponse
from app.schemas.race import (
    RaceCreate,
    RaceResponse,
    RaceStatusUpdate,
    RaceTelemetryPayload,
    RaceTelemetryResponse,
    RaceUpdate,
    TelemetrySubmitResponse,
    TelemetrySyncResponse,
)

logger = logging.getLogger("track_cheer.race")

router = APIRouter(prefix="/race", tags=["Race"])


async def _maybe_notify_race_started(
    db: AsyncSessionDependency,
    race_uid: uuid.UUID,
    previous_status: str,
    new_status: str,
) -> None:
    if (
        previous_status == RaceStatus.INACTIVE.value
        and new_status == RaceStatus.ACTIVE.value
        and notifications_enabled()
    ):
        if await crud_race.claim_race_started_notification(db, race_uid):
            schedule_race_notification(race_uid, "started")


@router.get("/", response_model=list[RaceResponse])
async def list_races(
    db: AsyncSessionDependency,
    current_user: CurrentUserDependency,
):
    """Endpoint to list all race sessions for the logged in user."""
    return await crud_race.list_races(db=db, user_uid=current_user.uid)


@router.get("/{race_uid}", response_model=RaceResponse)
async def get_race(race_uid: uuid.UUID, db: AsyncSessionDependency):
    """Endpoint to retrieve a single race session by its unique identifier."""
    race = await crud_race.get_race(db=db, race_uid=race_uid)
    if not race:
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Race not found",
            code="RACE_NOT_FOUND",
        )
    return race


@router.get("/{race_uid}/live", response_model=RaceTelemetryResponse)
async def get_race_telemetry(
    race_uid: uuid.UUID,
    db: AsyncSessionDependency,
    since_gps_ts: int | None = Query(default=None, ge=0),
    since_hr_ts: int | None = Query(default=None, ge=0),
):
    """Endpoint to retrieve the live telemetry data for a specific race session."""
    telemetry = await crud_race.get_race_telemetry(
        db=db,
        race_uid=race_uid,
        since_gps_ts=since_gps_ts,
        since_hr_ts=since_hr_ts,
    )
    if not telemetry:
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Race not found",
            code="RACE_NOT_FOUND",
        )
    return telemetry


@router.post("/", response_model=RaceResponse, status_code=status.HTTP_201_CREATED)
async def create_race(
    race: RaceCreate,
    db: AsyncSessionDependency,
    current_user: CurrentUserDependency,
):
    """Endpoint to create a new race session owned by the logged in user."""
    return await crud_race.create_race(db=db, race_data=race, user_uid=current_user.uid)


@router.post("/{race_uid}/gpx", response_model=RaceResponse)
async def upload_race_gpx(
    race_uid: uuid.UUID,
    file: UploadFile,
    db: AsyncSessionDependency,
    owned_race: OwnedRaceDependency,
):
    """Endpoint to update the route of an existing race session."""
    if not is_gpx_filename(file.filename):
        raise AppError(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid file format: please upload a GPX file",
            code="INVALID_GPX_FORMAT",
        )

    gpx_content = await read_upload_within_limit(file, settings.gpx_max_file_size_bytes)
    try:
        route = await asyncio.to_thread(
            extract_route_from_gpx,
            gpx_content,
            settings.gpx_max_points,
        )
    except (GPXException, UnicodeDecodeError, ValueError) as exc:
        logger.warning("Failed to parse GPX upload for race %s: %s", race_uid, exc)
        detail = str(exc).rstrip(".") if isinstance(exc, ValueError) else "Failed to parse GPX file"
        raise AppError(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=detail,
            code="INVALID_GPX_FILE",
        ) from exc

    updated_race = await crud_race.update_race_route(db=db, race_uid=race_uid, route=route)
    if not updated_race:
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Race not found",
            code="RACE_NOT_FOUND",
        )
    return updated_race


@router.delete("/{race_uid}/gpx", response_model=RaceResponse)
async def delete_race_gpx(
    race_uid: uuid.UUID,
    db: AsyncSessionDependency,
    owned_race: OwnedRaceDependency,
):
    """Endpoint to clear the planned route of an existing race session."""
    updated_race = await crud_race.update_race_route(db=db, race_uid=race_uid, route=[])
    if not updated_race:
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Race not found",
            code="RACE_NOT_FOUND",
        )
    return updated_race


@router.post("/{race_uid}/telemetry", response_model=TelemetrySubmitResponse)
async def submit_race_telemetry(
    race_uid: uuid.UUID,
    telemetry: RaceTelemetryPayload,
    db: AsyncSessionDependency,
    owned_race: OwnedRaceDependency,
):
    """Endpoint to submit an idempotent, sequenced telemetry batch for a race session."""
    previous_status = owned_race.status

    if settings.debug:
        logger.debug(
            "Incoming telemetry for race %s: batch_id=%s session=%s seq=%d gps_points=%d hr_points=%d",
            race_uid,
            telemetry.batch_id,
            telemetry.client_session_id,
            telemetry.seq,
            len(telemetry.gps_data),
            len(telemetry.hr_data),
        )

    normalized_gps, normalized_hr = normalize_telemetry_batch(
        telemetry.gps_data,
        telemetry.hr_data,
    )

    try:
        ingest_result = await crud_race.ingest_race_telemetry(
            db=db,
            race_uid=race_uid,
            batch_id=telemetry.batch_id,
            client_session_id=telemetry.client_session_id,
            seq=telemetry.seq,
            new_gps=normalized_gps,
            new_hr=normalized_hr,
            wearable_battery_pct=telemetry.wearable_battery_pct,
            phone_battery_pct=telemetry.phone_battery_pct,
            acked_cheer_ids=telemetry.acked_cheer_ids,
        )
    except TelemetrySequenceConflictError as exc:
        raise AppError(
            status_code=status.HTTP_409_CONFLICT,
            detail="Sequence number already used by a different batch_id",
            code="TELEMETRY_SEQUENCE_CONFLICT",
        ) from exc

    if not ingest_result:
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Race not found",
            code="RACE_NOT_FOUND",
        )

    if not ingest_result.duplicate:
        events = build_telemetry_events(
            previous_status=previous_status,
            new_status=ingest_result.status,
            gps_points=ingest_result.inserted_gps,
            hr_points=ingest_result.inserted_hr,
            last_telemetry_at=ingest_result.last_telemetry_at,
            wearable_battery_pct=telemetry.wearable_battery_pct,
            phone_battery_pct=telemetry.phone_battery_pct,
        )
        await viewer_hub.broadcast_batch(str(race_uid), events)
        await _maybe_notify_race_started(
            db,
            race_uid,
            previous_status,
            ingest_result.status,
        )

    pending_message_responses = [
        CheerResponse.model_validate(message) for message in ingest_result.pending_cheers
    ]

    return TelemetrySubmitResponse(
        status="ok",
        batch_id=telemetry.batch_id,
        client_session_id=telemetry.client_session_id,
        seq=telemetry.seq,
        duplicate=ingest_result.duplicate,
        gps_inserted=len(ingest_result.inserted_gps),
        hr_inserted=len(ingest_result.inserted_hr),
        highest_contiguous_seq=ingest_result.highest_contiguous_seq,
        missing_seqs=ingest_result.missing_seqs,
        missing_seqs_truncated=ingest_result.missing_seqs_truncated,
        last_gps_timestamp=ingest_result.last_gps_timestamp,
        last_hr_timestamp=ingest_result.last_hr_timestamp,
        pending_messages=pending_message_responses,
    )


@router.get("/{race_uid}/telemetry/sync", response_model=TelemetrySyncResponse)
async def get_race_telemetry_sync(
    race_uid: uuid.UUID,
    db: AsyncSessionDependency,
    owned_race: OwnedRaceDependency,
    client_session_id: str | None = Query(default=None, min_length=1, max_length=64),
):
    """Return server-side telemetry watermarks and missing sequence numbers for reconciliation."""
    normalized_session = client_session_id.strip() if client_session_id is not None else None
    if client_session_id is not None and not normalized_session:
        raise AppError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="client_session_id must not be blank",
            code="VALIDATION_ERROR",
        )
    sync_state = await crud_race.get_telemetry_sync_state(
        db=db,
        race_uid=race_uid,
        client_session_id=normalized_session,
    )
    if not sync_state:
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Race not found",
            code="RACE_NOT_FOUND",
        )
    return sync_state


@router.put("/{race_uid}/status", response_model=RaceResponse)
@router.patch("/{race_uid}/status", response_model=RaceResponse)
async def update_race_status(
    race_uid: uuid.UUID,
    status_payload: RaceStatusUpdate,
    db: AsyncSessionDependency,
    owned_race: OwnedRaceDependency,
):
    """Endpoint for tracking apps to set the status of a race (inactive, active, finished)."""
    previous_status = owned_race.status

    updated_race = await crud_race.update_race_status(
        db=db,
        race_uid=race_uid,
        status=status_payload.status.value,
    )
    if not updated_race:
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Race not found",
            code="RACE_NOT_FOUND",
        )

    if previous_status != updated_race.status:
        await viewer_hub.broadcast(str(race_uid), build_status_event(updated_race.status))
        await _maybe_notify_race_started(
            db,
            race_uid,
            previous_status,
            updated_race.status,
        )

    return updated_race


@router.put("/{race_uid}", response_model=RaceResponse)
async def update_race(
    race_uid: uuid.UUID,
    race: RaceUpdate,
    db: AsyncSessionDependency,
    owned_race: OwnedRaceDependency,
):
    """Endpoint to update an existing race session."""
    previous_status = owned_race.status
    if (
        owned_race.session_type == RaceSessionType.PRACTICE.value
        and "scheduled_start_at" in race.model_fields_set
        and race.scheduled_start_at is not None
    ):
        raise AppError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Practice sessions cannot have a scheduled start time",
            code="VALIDATION_ERROR",
        )

    updated_race = await crud_race.update_race(db=db, race_uid=race_uid, race_data=race)
    if not updated_race:
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Race not found",
            code="RACE_NOT_FOUND",
        )

    if previous_status != updated_race.status:
        await viewer_hub.broadcast(str(race_uid), build_status_event(updated_race.status))
        await _maybe_notify_race_started(
            db,
            race_uid,
            previous_status,
            updated_race.status,
        )

    return updated_race


@router.delete("/{race_uid}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_race(
    race_uid: uuid.UUID,
    db: AsyncSessionDependency,
    owned_race: OwnedRaceDependency,
):
    """Endpoint to delete a race session and clean up any stored cheer audio files."""
    audio_filenames = await crud_cheer.list_cheer_audio_filenames(db=db, race_uid=race_uid)

    success = await crud_race.delete_race(db=db, race_uid=race_uid)
    if not success:
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Race not found",
            code="RACE_NOT_FOUND",
        )

    await viewer_hub.close_race(str(race_uid), code=4004)
    await delete_cheer_audio_files(audio_filenames)
