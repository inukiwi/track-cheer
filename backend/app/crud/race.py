import uuid
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import case, delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload, load_only

from app.crud import cheer as crud_cheer
from app.lib.slugs import pick_unique_slug, slugify_race_name
from app.lib.telemetry import compute_sequence_gaps
from app.models.cheer import CheerMessage
from app.models.race import Race, RaceSessionType, RaceStatus
from app.models.telemetry import RaceGpsPoint, RaceHrPoint, TelemetryBatch
from app.models.user import User
from app.schemas.race import (
    RaceCreate,
    RaceUpdate,
    TelemetrySessionSyncState,
    TelemetrySyncResponse,
)

_MAX_SLUG_INSERT_ATTEMPTS = 5
_TELEMETRY_INSERT_CHUNK_SIZE = 1000
_SYNC_MAX_MISSING_SEQS = 500


class TelemetrySequenceConflictError(Exception):
    """Raised when a (race_uid, client_session_id, seq) collides with a different batch_id."""


@dataclass(slots=True)
class RaceTelemetrySnapshot:
    gps_data: list[tuple[int, float, float]]
    hr_data: list[tuple[int, int]]
    wearable_battery_pct: int | None
    phone_battery_pct: int | None
    total_gps_count: int
    total_hr_count: int


@dataclass(slots=True)
class TelemetryIngestResult:
    status: str
    last_telemetry_at: datetime | None
    duplicate: bool
    inserted_gps: list[tuple[int, float, float]]
    inserted_hr: list[tuple[int, int]]
    highest_contiguous_seq: int
    missing_seqs: list[int]
    missing_seqs_truncated: bool
    last_gps_timestamp: int | None
    last_hr_timestamp: int | None
    pending_cheers: list[CheerMessage]


def _race_summary_options():
    return (joinedload(Race.user).load_only(User.uid, User.username, User.display_name),)


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _is_slug_integrity_error(exc: IntegrityError) -> bool:
    constraint_name = getattr(exc.orig, "constraint_name", None)
    if constraint_name == "uq_races_user_uid_slug":
        return True
    message = str(exc.orig).lower()
    return "uq_races_user_uid_slug" in message or "slug" in message


def _is_sequence_conflict_error(exc: IntegrityError) -> bool:
    constraint_name = getattr(exc.orig, "constraint_name", None)
    if constraint_name == "uq_telemetry_batches_race_session_seq":
        return True
    message = str(exc.orig).lower()
    return "uq_telemetry_batches_race_session_seq" in message


async def _find_existing_slugs(
    db: AsyncSession,
    user_uid: uuid.UUID,
    base_slug: str,
) -> set[str]:
    escaped_base = _escape_like(base_slug)
    stmt = (
        select(Race.slug)
        .where(Race.user_uid == user_uid)
        .where(or_(Race.slug == base_slug, Race.slug.like(f"{escaped_base}-%", escape="\\")))
    )
    result = await db.execute(stmt)
    return set(result.scalars().all())


async def create_race(
    db: AsyncSession,
    race_data: RaceCreate,
    user_uid: uuid.UUID | None = None,
) -> Race:
    """Create a new race session in the database with a per-user unique slug."""
    base_slug = slugify_race_name(race_data.name)

    for attempt in range(_MAX_SLUG_INSERT_ATTEMPTS):
        existing_slugs = (
            await _find_existing_slugs(db, user_uid, base_slug)
            if user_uid is not None
            else set()
        )
        slug = pick_unique_slug(base_slug, existing_slugs)
        name = race_data.name or (
            "Practice Session"
            if race_data.session_type == RaceSessionType.PRACTICE
            else "Untitled Race"
        )
        db_race = Race(
            name=name,
            slug=slug,
            session_type=race_data.session_type.value,
            user_uid=user_uid,
            status=RaceStatus.INACTIVE.value,
            scheduled_start_at=race_data.scheduled_start_at,
            created_at=datetime.now(UTC),
        )
        db.add(db_race)
        try:
            await db.commit()
        except IntegrityError as exc:
            await db.rollback()
            if (
                user_uid is not None
                and attempt < _MAX_SLUG_INSERT_ATTEMPTS - 1
                and _is_slug_integrity_error(exc)
            ):
                continue
            raise
        await db.refresh(db_race)
        loaded = await get_race(db, db_race.uid)
        return loaded if loaded is not None else db_race

    raise RuntimeError("Failed to allocate unique race slug")


async def race_exists(db: AsyncSession, race_uid: uuid.UUID) -> bool:
    """Return True if a race with race_uid exists."""
    result = await db.execute(select(1).select_from(Race).where(Race.uid == race_uid))
    return result.scalar_one_or_none() is not None


async def get_race_metadata(db: AsyncSession, race_uid: uuid.UUID) -> Race | None:
    """Load only minimal ownership & status columns for authorization checks."""
    stmt = (
        select(Race)
        .options(load_only(Race.uid, Race.user_uid, Race.status, Race.session_type))
        .where(Race.uid == race_uid)
    )
    result = await db.execute(stmt)
    return result.scalars().first()


async def get_race(db: AsyncSession, race_uid: uuid.UUID) -> Race | None:
    """Retrieve a single race session by its unique identifier."""
    stmt = select(Race).options(*_race_summary_options()).where(Race.uid == race_uid)
    result = await db.execute(stmt)
    return result.scalars().first()


async def get_race_by_username_and_slug(
    db: AsyncSession,
    username: str,
    slug: str,
) -> Race | None:
    """Retrieve a race session by case-insensitive athlete username and race slug."""
    normalized_username = username.strip().lower()
    normalized_slug = slug.strip().lower()
    stmt = (
        select(Race)
        .join(Race.user)
        .options(*_race_summary_options())
        .where(func.lower(User.username) == normalized_username)
        .where(Race.slug == normalized_slug)
    )
    result = await db.execute(stmt)
    return result.scalars().first()


async def get_race_telemetry(
    db: AsyncSession,
    race_uid: uuid.UUID,
    *,
    since_gps_ts: int | None = None,
    since_hr_ts: int | None = None,
) -> RaceTelemetrySnapshot | None:
    """Retrieve normalized GPS/HR telemetry (optionally incremental) and battery state."""
    race_stmt = (
        select(Race)
        .options(
            load_only(
                Race.uid,
                Race.wearable_battery_pct,
                Race.phone_battery_pct,
            )
        )
        .where(Race.uid == race_uid)
    )
    race_result = await db.execute(race_stmt)
    race = race_result.scalars().first()
    if race is None:
        return None

    gps_stmt = (
        select(RaceGpsPoint.timestamp, RaceGpsPoint.latitude, RaceGpsPoint.longitude)
        .where(RaceGpsPoint.race_uid == race_uid)
        .order_by(RaceGpsPoint.timestamp.asc())
    )
    if since_gps_ts is not None:
        gps_stmt = gps_stmt.where(RaceGpsPoint.timestamp > since_gps_ts)
    gps_rows = (await db.execute(gps_stmt)).all()
    gps_data = [(int(r.timestamp), float(r.latitude), float(r.longitude)) for r in gps_rows]

    hr_stmt = (
        select(RaceHrPoint.timestamp, RaceHrPoint.bpm)
        .where(RaceHrPoint.race_uid == race_uid)
        .order_by(RaceHrPoint.timestamp.asc())
    )
    if since_hr_ts is not None:
        hr_stmt = hr_stmt.where(RaceHrPoint.timestamp > since_hr_ts)
    hr_rows = (await db.execute(hr_stmt)).all()
    hr_data = [(int(r.timestamp), int(r.bpm)) for r in hr_rows]

    if since_gps_ts is None:
        total_gps_count = len(gps_data)
    else:
        total_gps_count = int(
            (
                await db.execute(
                    select(func.count())
                    .select_from(RaceGpsPoint)
                    .where(RaceGpsPoint.race_uid == race_uid)
                )
            ).scalar_one()
        )

    if since_hr_ts is None:
        total_hr_count = len(hr_data)
    else:
        total_hr_count = int(
            (
                await db.execute(
                    select(func.count())
                    .select_from(RaceHrPoint)
                    .where(RaceHrPoint.race_uid == race_uid)
                )
            ).scalar_one()
        )

    return RaceTelemetrySnapshot(
        gps_data=gps_data,
        hr_data=hr_data,
        wearable_battery_pct=race.wearable_battery_pct,
        phone_battery_pct=race.phone_battery_pct,
        total_gps_count=total_gps_count,
        total_hr_count=total_hr_count,
    )


async def list_races(
    db: AsyncSession,
    user_uid: uuid.UUID | None = None,
    limit: int = 100,
    offset: int = 0,
) -> Sequence[Race]:
    """Retrieve race sessions."""
    stmt = select(Race).options(*_race_summary_options()).limit(limit).offset(offset)
    if user_uid is not None:
        stmt = stmt.where(Race.user_uid == user_uid)
    result = await db.execute(stmt)
    return result.scalars().all()


async def get_active_session_for_user(db: AsyncSession, user_uid: uuid.UUID) -> Race | None:
    """Retrieve the user's currently active race or practice session, if any."""
    session_type_rank = case(
        (Race.session_type == RaceSessionType.RACE.value, 0),
        else_=1,
    )
    stmt = (
        select(Race)
        .options(*_race_summary_options())
        .where(Race.user_uid == user_uid)
        .where(Race.status == RaceStatus.ACTIVE.value)
        .order_by(
            Race.last_telemetry_at.desc().nullslast(),
            session_type_rank.asc(),
            Race.created_at.desc(),
        )
        .limit(1)
    )
    result = await db.execute(stmt)
    return result.scalars().first()


async def list_public_races_for_user(
    db: AsyncSession,
    user_uid: uuid.UUID,
    limit: int = 100,
) -> Sequence[Race]:
    """Retrieve public races for a user ordered live first, then upcoming, then finished."""
    status_rank = case(
        (Race.status == RaceStatus.ACTIVE.value, 0),
        (Race.status == RaceStatus.INACTIVE.value, 1),
        else_=2,
    )
    stmt = (
        select(Race)
        .options(*_race_summary_options())
        .where(Race.user_uid == user_uid)
        .where(Race.session_type == RaceSessionType.RACE.value)
        .order_by(
            status_rank.asc(),
            Race.scheduled_start_at.asc().nullslast(),
            Race.last_telemetry_at.desc().nullslast(),
        )
        .limit(limit)
    )
    result = await db.execute(stmt)
    return result.scalars().all()


async def update_race(
    db: AsyncSession,
    race_uid: uuid.UUID,
    race_data: RaceUpdate,
) -> Race | None:
    """Update an existing race session in a single query."""
    values: dict[str, Any] = {}
    if race_data.name is not None:
        values["name"] = race_data.name
    if race_data.status is not None:
        status_val = race_data.status.value
        values["status"] = status_val
        if status_val == RaceStatus.ACTIVE.value:
            values["last_telemetry_at"] = datetime.now(UTC)
    if "scheduled_start_at" in race_data.model_fields_set:
        values["scheduled_start_at"] = race_data.scheduled_start_at
        values["starting_soon_notified_at"] = case(
            (Race.scheduled_start_at.is_distinct_from(race_data.scheduled_start_at), None),
            else_=Race.starting_soon_notified_at,
        )

    if not values:
        return await get_race(db, race_uid)

    stmt = (
        update(Race)
        .where(Race.uid == race_uid)
        .values(**values)
        .returning(Race.uid)
    )
    result = await db.execute(stmt)
    if result.scalar_one_or_none() is None:
        return None
    await db.commit()
    return await get_race(db, race_uid)


async def update_race_status(
    db: AsyncSession,
    race_uid: uuid.UUID,
    status: str,
    last_telemetry_at: datetime | None = None,
) -> Race | None:
    """Update the status of an existing race session."""
    values: dict[str, Any] = {"status": status}
    if status == RaceStatus.ACTIVE.value:
        values["last_telemetry_at"] = last_telemetry_at or datetime.now(UTC)
    elif last_telemetry_at is not None:
        values["last_telemetry_at"] = last_telemetry_at

    stmt = (
        update(Race)
        .where(Race.uid == race_uid)
        .values(**values)
        .returning(Race.uid)
    )
    result = await db.execute(stmt)
    if result.scalar_one_or_none() is None:
        return None
    await db.commit()
    return await get_race(db, race_uid)


async def deactivate_timed_out_races(db: AsyncSession, timeout_seconds: int) -> list[uuid.UUID]:
    """
    Atomically mark all active races that haven't received telemetry within
    timeout_seconds as inactive, returning their UIDs.
    """
    cutoff = datetime.now(UTC) - timedelta(seconds=timeout_seconds)
    stmt = (
        update(Race)
        .where(Race.status == RaceStatus.ACTIVE.value)
        .where(or_(Race.last_telemetry_at.is_(None), Race.last_telemetry_at < cutoff))
        .values(status=RaceStatus.INACTIVE.value)
        .returning(Race.uid)
    )
    result = await db.execute(stmt)
    timed_out_uids = list(result.scalars().all())
    if timed_out_uids:
        await db.commit()
    return timed_out_uids


async def claim_race_started_notification(db: AsyncSession, race_uid: uuid.UUID) -> bool:
    """Atomically claim the one-time 'started' notification marker for an active race."""
    now = datetime.now(UTC)
    stmt = (
        update(Race)
        .where(Race.uid == race_uid)
        .where(Race.status == RaceStatus.ACTIVE.value)
        .where(Race.started_notified_at.is_(None))
        .values(started_notified_at=now)
        .returning(Race.uid)
    )
    claimed = (await db.execute(stmt)).scalar_one_or_none() is not None
    if claimed:
        await db.commit()
    return claimed


async def claim_starting_soon_races(db: AsyncSession, lead_minutes: int) -> list[uuid.UUID]:
    """
    Atomically claim inactive races whose scheduled_start_at falls within the next
    lead_minutes and have not yet sent a 'starting soon' notification.
    """
    now = datetime.now(UTC)
    horizon = now + timedelta(minutes=lead_minutes)
    stmt = (
        update(Race)
        .where(Race.session_type == RaceSessionType.RACE.value)
        .where(Race.status == RaceStatus.INACTIVE.value)
        .where(Race.scheduled_start_at.is_not(None))
        .where(Race.scheduled_start_at > now)
        .where(Race.scheduled_start_at <= horizon)
        .where(Race.starting_soon_notified_at.is_(None))
        .values(starting_soon_notified_at=now)
        .returning(Race.uid)
    )
    claimed_uids = list((await db.execute(stmt)).scalars().all())
    if claimed_uids:
        await db.commit()
    return claimed_uids


async def update_race_route(
    db: AsyncSession,
    race_uid: uuid.UUID,
    route: list[dict[str, float]],
) -> Race | None:
    """Update the planned route of an existing race session."""
    stmt = (
        update(Race)
        .where(Race.uid == race_uid)
        .values(route=route)
        .returning(Race.uid)
    )
    result = await db.execute(stmt)
    if result.scalar_one_or_none() is None:
        return None
    await db.commit()
    return await get_race(db, race_uid)


async def ingest_race_telemetry(
    db: AsyncSession,
    race_uid: uuid.UUID,
    batch_id: uuid.UUID,
    client_session_id: str,
    seq: int,
    new_gps: list[tuple[int, float, float]],
    new_hr: list[tuple[int, int]],
    wearable_battery_pct: int | None = None,
    phone_battery_pct: int | None = None,
    acked_cheer_ids: Sequence[uuid.UUID] = (),
) -> TelemetryIngestResult | None:
    """
    Atomically record an idempotent, sequenced telemetry batch, insert deduplicated raw
    GPS/HR points, update race status/battery, ACK delivered cheers, and compute sync gaps.
    """
    batch_stmt = (
        pg_insert(TelemetryBatch)
        .values(
            race_uid=race_uid,
            batch_id=batch_id,
            client_session_id=client_session_id,
            seq=seq,
            gps_count=len(new_gps),
            hr_count=len(new_hr),
        )
        .on_conflict_do_nothing(index_elements=["race_uid", "batch_id"])
        .returning(TelemetryBatch.batch_id)
    )
    try:
        batch_result = await db.execute(batch_stmt)
    except IntegrityError as exc:
        await db.rollback()
        if _is_sequence_conflict_error(exc):
            raise TelemetrySequenceConflictError(
                f"Sequence {seq} for session '{client_session_id}' already exists "
                "with a different batch_id"
            ) from exc
        raise

    duplicate = batch_result.scalar_one_or_none() is None
    inserted_gps: list[tuple[int, float, float]] = []
    inserted_hr: list[tuple[int, int]] = []

    if duplicate:
        race_row = (
            await db.execute(
                select(Race.status, Race.last_telemetry_at).where(Race.uid == race_uid)
            )
        ).first()
        if race_row is None:
            await db.rollback()
            return None
        race_status = str(race_row.status)
        last_telemetry_at = race_row.last_telemetry_at
    else:
        for offset in range(0, len(new_gps), _TELEMETRY_INSERT_CHUNK_SIZE):
            chunk = new_gps[offset : offset + _TELEMETRY_INSERT_CHUNK_SIZE]
            gps_stmt = (
                pg_insert(RaceGpsPoint)
                .values(
                    [
                        {
                            "race_uid": race_uid,
                            "timestamp": ts,
                            "latitude": lat,
                            "longitude": lon,
                        }
                        for ts, lat, lon in chunk
                    ]
                )
                .on_conflict_do_nothing(index_elements=["race_uid", "timestamp"])
                .returning(
                    RaceGpsPoint.timestamp,
                    RaceGpsPoint.latitude,
                    RaceGpsPoint.longitude,
                )
            )
            gps_rows = (await db.execute(gps_stmt)).all()
            inserted_gps.extend(
                (int(r.timestamp), float(r.latitude), float(r.longitude)) for r in gps_rows
            )
        inserted_gps.sort(key=lambda pt: pt[0])

        for offset in range(0, len(new_hr), _TELEMETRY_INSERT_CHUNK_SIZE):
            chunk = new_hr[offset : offset + _TELEMETRY_INSERT_CHUNK_SIZE]
            hr_stmt = (
                pg_insert(RaceHrPoint)
                .values(
                    [
                        {
                            "race_uid": race_uid,
                            "timestamp": ts,
                            "bpm": bpm,
                        }
                        for ts, bpm in chunk
                    ]
                )
                .on_conflict_do_nothing(index_elements=["race_uid", "timestamp"])
                .returning(RaceHrPoint.timestamp, RaceHrPoint.bpm)
            )
            hr_rows = (await db.execute(hr_stmt)).all()
            inserted_hr.extend((int(r.timestamp), int(r.bpm)) for r in hr_rows)
        inserted_hr.sort(key=lambda pt: pt[0])

        now = datetime.now(UTC)
        values: dict[str, Any] = {
            "last_telemetry_at": now,
            "status": case(
                (Race.status == RaceStatus.INACTIVE.value, RaceStatus.ACTIVE.value),
                else_=Race.status,
            ),
        }
        if wearable_battery_pct is not None:
            values["wearable_battery_pct"] = wearable_battery_pct
        if phone_battery_pct is not None:
            values["phone_battery_pct"] = phone_battery_pct

        update_stmt = (
            update(Race)
            .where(Race.uid == race_uid)
            .values(**values)
            .returning(Race.status, Race.last_telemetry_at)
        )
        race_row = (await db.execute(update_stmt)).first()
        if race_row is None:
            await db.rollback()
            return None
        race_status = str(race_row.status)
        last_telemetry_at = race_row.last_telemetry_at

    if acked_cheer_ids:
        await crud_cheer.ack_cheers(db, race_uid, acked_cheer_ids, commit=False)
    pending_cheers = await crud_cheer.list_pending_cheers(db, race_uid)

    last_gps_timestamp = (
        await db.execute(
            select(func.max(RaceGpsPoint.timestamp)).where(RaceGpsPoint.race_uid == race_uid)
        )
    ).scalar_one_or_none()
    last_hr_timestamp = (
        await db.execute(
            select(func.max(RaceHrPoint.timestamp)).where(RaceHrPoint.race_uid == race_uid)
        )
    ).scalar_one_or_none()

    seqs_result = await db.execute(
        select(TelemetryBatch.seq)
        .where(TelemetryBatch.race_uid == race_uid)
        .where(TelemetryBatch.client_session_id == client_session_id)
        .order_by(TelemetryBatch.seq.asc())
    )
    seqs = [int(s) for s in seqs_result.scalars().all()]
    highest_contiguous_seq, missing_seqs, missing_seqs_truncated = compute_sequence_gaps(seqs)

    await db.commit()
    return TelemetryIngestResult(
        status=race_status,
        last_telemetry_at=last_telemetry_at,
        duplicate=duplicate,
        inserted_gps=inserted_gps,
        inserted_hr=inserted_hr,
        highest_contiguous_seq=highest_contiguous_seq,
        missing_seqs=missing_seqs,
        missing_seqs_truncated=missing_seqs_truncated,
        last_gps_timestamp=int(last_gps_timestamp) if last_gps_timestamp is not None else None,
        last_hr_timestamp=int(last_hr_timestamp) if last_hr_timestamp is not None else None,
        pending_cheers=pending_cheers,
    )


async def get_telemetry_sync_state(
    db: AsyncSession,
    race_uid: uuid.UUID,
    client_session_id: str | None = None,
) -> TelemetrySyncResponse | None:
    """Return telemetry watermarks, point counts, and per-session missing batch sequences."""
    race_row = (
        await db.execute(
            select(Race.uid, Race.status, Race.last_telemetry_at).where(Race.uid == race_uid)
        )
    ).first()
    if race_row is None:
        return None

    gps_stats = (
        await db.execute(
            select(func.count(), func.max(RaceGpsPoint.timestamp)).where(
                RaceGpsPoint.race_uid == race_uid
            )
        )
    ).one()
    hr_stats = (
        await db.execute(
            select(func.count(), func.max(RaceHrPoint.timestamp)).where(
                RaceHrPoint.race_uid == race_uid
            )
        )
    ).one()

    batch_stmt = (
        select(TelemetryBatch.client_session_id, TelemetryBatch.seq)
        .where(TelemetryBatch.race_uid == race_uid)
        .order_by(TelemetryBatch.client_session_id.asc(), TelemetryBatch.seq.asc())
    )
    if client_session_id is not None:
        batch_stmt = batch_stmt.where(TelemetryBatch.client_session_id == client_session_id)

    batch_rows = (await db.execute(batch_stmt)).all()
    seqs_by_session: dict[str, list[int]] = defaultdict(list)
    for row in batch_rows:
        seqs_by_session[str(row.client_session_id)].append(int(row.seq))

    sessions: list[TelemetrySessionSyncState] = []
    for session_id, seqs in seqs_by_session.items():
        highest_contiguous, missing, truncated = compute_sequence_gaps(
            seqs,
            max_missing=_SYNC_MAX_MISSING_SEQS,
        )
        sessions.append(
            TelemetrySessionSyncState(
                client_session_id=session_id,
                batch_count=len(seqs),
                max_seq=max(seqs) if seqs else None,
                highest_contiguous_seq=highest_contiguous,
                missing_seqs=missing,
                missing_seqs_truncated=truncated,
            )
        )

    return TelemetrySyncResponse(
        race_uid=race_row.uid,
        status=RaceStatus(race_row.status),
        last_telemetry_at=race_row.last_telemetry_at,
        gps_count=int(gps_stats[0] or 0),
        hr_count=int(hr_stats[0] or 0),
        last_gps_timestamp=int(gps_stats[1]) if gps_stats[1] is not None else None,
        last_hr_timestamp=int(hr_stats[1]) if hr_stats[1] is not None else None,
        sessions=sessions,
    )


async def delete_race(db: AsyncSession, race_uid: uuid.UUID) -> bool:
    """Delete a race session from the database."""
    stmt = delete(Race).where(Race.uid == race_uid).returning(Race.uid)
    result = await db.execute(stmt)
    deleted = result.scalar_one_or_none() is not None
    if deleted:
        await db.commit()
    return deleted


async def delete_expired_practice_sessions(
    db: AsyncSession,
    retention_hours: int,
) -> tuple[list[uuid.UUID], list[str]]:
    """
    Delete practice sessions inactive for at least retention_hours and return
    their deleted UIDs alongside any cheer audio filenames to remove from disk.
    """
    cutoff = datetime.now(UTC) - timedelta(hours=retention_hours)
    expired_stmt = select(Race.uid).where(
        Race.session_type == RaceSessionType.PRACTICE.value,
        func.coalesce(Race.last_telemetry_at, Race.created_at) <= cutoff,
    )
    expired_uids = list((await db.execute(expired_stmt)).scalars().all())
    if not expired_uids:
        return [], []

    audio_stmt = select(CheerMessage.audio_filename).where(
        CheerMessage.race_uid.in_(expired_uids),
        CheerMessage.audio_filename.is_not(None),
    )
    audio_filenames = [name for name in (await db.execute(audio_stmt)).scalars().all() if name]

    delete_stmt = delete(Race).where(Race.uid.in_(expired_uids)).returning(Race.uid)
    deleted_uids = list((await db.execute(delete_stmt)).scalars().all())
    if deleted_uids:
        await db.commit()
    return deleted_uids, audio_filenames
