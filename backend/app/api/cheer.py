import asyncio
import logging
import uuid

from fastapi import APIRouter, Depends, Form, Query, UploadFile, status
from fastapi.responses import FileResponse

from app.api.deps import AsyncSessionDependency, OwnedRaceDependency
from app.core.config import settings
from app.core.errors import AppError
from app.core.rate_limit import require_rate_limit
from app.crud import cheer as crud_cheer
from app.crud import race as crud_race
from app.lib.audio import (
    AudioDurationExceededError,
    guess_audio_media_type,
    inspect_audio_bytes,
    resolve_cheer_audio_path,
    save_cheer_audio_file,
)
from app.lib.files import delete_file_if_exists, read_upload_within_limit
from app.lib.validators import DEFAULT_SENDER_NAME, normalize_sender_name
from app.schemas.cheer import CheerAckRequest, CheerAckResponse, CheerResponse, TextCheerCreate

logger = logging.getLogger("track_cheer.cheer")

router = APIRouter(prefix="/races/{race_uid}/cheers", tags=["Cheers"])

cheer_rate_limit = Depends(
    require_rate_limit("cheer", "rate_limit_cheer_requests", "rate_limit_cheer_window_seconds")
)


@router.post(
    "/text",
    response_model=CheerResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[cheer_rate_limit],
)
async def submit_text_cheer(
    race_uid: uuid.UUID,
    cheer_data: TextCheerCreate,
    db: AsyncSessionDependency,
):
    """Allows supporters to submit a text cheer."""
    if not await crud_race.race_exists(db, race_uid):
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Race not found",
            code="RACE_NOT_FOUND",
        )

    if settings.debug:
        logger.debug(
            "Incoming cheer for race %s: sender=%s message_length=%d",
            race_uid,
            cheer_data.sender_name,
            len(cheer_data.message_text),
        )

    cheer = await crud_cheer.create_cheer(
        db=db,
        race_uid=race_uid,
        sender_name=cheer_data.sender_name,
        message_text=cheer_data.message_text,
    )
    if settings.debug:
        logger.debug("Stored text cheer for race %s: cheer_id=%s", race_uid, cheer.id)
    return cheer


@router.post(
    "/audio",
    response_model=CheerResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[cheer_rate_limit],
)
async def submit_audio_cheer(
    race_uid: uuid.UUID,
    file: UploadFile,
    db: AsyncSessionDependency,
    sender_name_query: str | None = Query(default=None, alias="sender_name"),
    sender_name_form: str | None = Form(default=None, alias="sender_name"),
):
    """Allows supporters to record and upload an audio cheer."""
    try:
        sender_name = normalize_sender_name(
            sender_name_form or sender_name_query,
            default=DEFAULT_SENDER_NAME,
        )
    except ValueError as exc:
        raise AppError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc).rstrip("."),
            code="VALIDATION_ERROR",
        ) from exc

    if not await crud_race.race_exists(db, race_uid):
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Race not found",
            code="RACE_NOT_FOUND",
        )

    content = await read_upload_within_limit(file, settings.cheer_audio_max_file_size_bytes)
    if settings.debug:
        logger.debug(
            "Incoming audio cheer for race %s: sender=%s payload_bytes=%d",
            race_uid,
            sender_name,
            len(content),
        )

    try:
        file_ext, _ = await asyncio.to_thread(
            inspect_audio_bytes,
            content,
            settings.cheer_audio_max_duration_seconds,
        )
    except AudioDurationExceededError as exc:
        raise AppError(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc).rstrip("."),
            code="AUDIO_DURATION_EXCEEDED",
        ) from exc
    except Exception as exc:
        logger.warning("Rejected invalid audio cheer upload for race %s: %s", race_uid, exc)
        raise AppError(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or unsupported audio file",
            code="INVALID_AUDIO_FILE",
        ) from exc

    saved_filename, target_path = await save_cheer_audio_file(race_uid, content, file_ext)

    try:
        cheer = await crud_cheer.create_cheer(
            db=db,
            race_uid=race_uid,
            sender_name=sender_name,
            filename=saved_filename,
        )
    except Exception:
        await delete_file_if_exists(target_path)
        raise

    if settings.debug:
        logger.debug("Stored audio cheer for race %s: cheer_id=%s", race_uid, cheer.id)
    return cheer


@router.get("/", response_model=list[CheerResponse])
async def list_pending_race_cheers(
    race_uid: uuid.UUID,
    db: AsyncSessionDependency,
    owned_race: OwnedRaceDependency,
):
    """
    List undelivered cheer messages without marking them delivered.
    Clients must explicitly acknowledge delivery via POST /cheers/ack or POST /telemetry.
    STRICT: Only the owner of the race can view these messages.
    """
    cheers = await crud_cheer.list_pending_cheers(db, race_uid)
    if settings.debug:
        logger.debug("Listed %d pending cheer messages for race %s", len(cheers), race_uid)
    return cheers


@router.post("/ack", response_model=CheerAckResponse)
async def acknowledge_race_cheers(
    race_uid: uuid.UUID,
    payload: CheerAckRequest,
    db: AsyncSessionDependency,
    owned_race: OwnedRaceDependency,
):
    """Explicitly mark delivered cheer messages as acknowledged for a race."""
    acked_count = await crud_cheer.ack_cheers(db, race_uid=race_uid, cheer_ids=payload.cheer_ids)
    if settings.debug:
        logger.debug("Acknowledged %d cheer messages for race %s", acked_count, race_uid)
    return CheerAckResponse(acked_count=acked_count)


@router.get("/audio/{cheer_id}")
async def stream_cheer_audio(
    race_uid: uuid.UUID,
    cheer_id: uuid.UUID,
    db: AsyncSessionDependency,
    owned_race: OwnedRaceDependency,
):
    """Streams the audio file exclusively to the race owner."""
    cheer = await crud_cheer.get_race_cheer(db, race_uid=race_uid, cheer_id=cheer_id)
    if not cheer or not cheer.filename:
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Audio message not found",
            code="AUDIO_NOT_FOUND",
        )

    resolved_path = resolve_cheer_audio_path(cheer.filename)
    if not resolved_path or not await asyncio.to_thread(resolved_path.is_file):
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Audio file missing on disk",
            code="AUDIO_FILE_MISSING",
        )

    return FileResponse(resolved_path, media_type=guess_audio_media_type(resolved_path))
