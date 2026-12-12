import asyncio
import logging
import uuid

from fastapi import APIRouter, UploadFile, status
from gpxpy.gpx import GPXException

from app.api.deps import AsyncSessionDependency, CurrentUserDependency, OwnedRaceDependency
from app.core.config import settings
from app.core.errors import AppError
from app.crud import cheer as crud_cheer
from app.crud import race as crud_race
from app.lib.audio import delete_cheer_audio_files
from app.lib.files import read_upload_within_limit
from app.lib.gpx import extract_route_from_gpx, is_gpx_filename
from app.lib.telemetry import build_status_event, build_telemetry_events, prepare_telemetry_batch
from app.lib.viewer_hub import viewer_hub
from app.schemas.cheer import CheerResponse
from app.schemas.race import (
    RaceCreate,
    RaceResponse,
    RaceStatusUpdate,
    RaceTelemetryPayload,
    RaceUpdate,
    TelemetrySubmitResponse,
)

logger = logging.getLogger("track_cheer.race")

router = APIRouter(prefix="/race", tags=["Race"])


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


@router.get("/{race_uid}/live", response_model=RaceTelemetryPayload)
async def get_race_telemetry(race_uid: uuid.UUID, db: AsyncSessionDependency):
    """Endpoint to retrieve the live telemetry data for a specific race session."""
    race = await crud_race.get_race_telemetry(db=db, race_uid=race_uid)
    if not race:
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Race not found",
            code="RACE_NOT_FOUND",
        )
    return race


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
    """Endpoint to submit telemetry data for a specific race session."""
    previous_status = owned_race.status

    if settings.debug:
        logger.debug(
            "Incoming telemetry for race %s: gps_points=%d hr_points=%d",
            race_uid,
            len(telemetry.gps_data),
            len(telemetry.hr_data),
        )

    reduced_gps, reduced_hr = await prepare_telemetry_batch(
        telemetry.gps_data,
        telemetry.hr_data,
    )

    if settings.debug:
        logger.debug(
            "Telemetry optimization for race %s: gps_before=%d gps_after=%d hr_before=%d hr_after=%d",
            race_uid,
            len(telemetry.gps_data),
            len(reduced_gps),
            len(telemetry.hr_data),
            len(reduced_hr),
        )

    append_result = await crud_race.append_race_telemetry(
        db=db,
        race_uid=race_uid,
        new_gps=reduced_gps,
        new_hr=reduced_hr,
        wearable_battery_pct=telemetry.wearable_battery_pct,
        phone_battery_pct=telemetry.phone_battery_pct,
    )
    if not append_result:
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Race not found",
            code="RACE_NOT_FOUND",
        )

    new_status, last_telemetry_at = append_result
    events = build_telemetry_events(
        previous_status=previous_status,
        new_status=new_status,
        gps_points=reduced_gps,
        hr_points=reduced_hr,
        last_telemetry_at=last_telemetry_at,
        wearable_battery_pct=telemetry.wearable_battery_pct,
        phone_battery_pct=telemetry.phone_battery_pct,
    )
    await viewer_hub.broadcast_batch(str(race_uid), events)

    pending_messages = await crud_cheer.claim_pending_cheers(db=db, race_uid=race_uid)
    pending_message_responses = [
        CheerResponse.model_validate(message) for message in pending_messages
    ]

    return TelemetrySubmitResponse(status="ok", pending_messages=pending_message_responses)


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

    updated_race = await crud_race.update_race(db=db, race_uid=race_uid, race_data=race)
    if not updated_race:
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Race not found",
            code="RACE_NOT_FOUND",
        )

    if previous_status != updated_race.status:
        await viewer_hub.broadcast(str(race_uid), build_status_event(updated_race.status))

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

    await delete_cheer_audio_files(audio_filenames)
