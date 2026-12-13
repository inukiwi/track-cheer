import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import case, cast, delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer, joinedload, load_only

from app.lib.slugs import pick_unique_slug, slugify_race_name
from app.models.race import Race, RaceStatus
from app.models.user import User
from app.schemas.race import RaceCreate, RaceUpdate

_MAX_SLUG_INSERT_ATTEMPTS = 5


def _race_summary_options():
    return (
        defer(Race.gps_data),
        defer(Race.hr_data),
        joinedload(Race.user).load_only(User.uid, User.username),
    )


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _is_slug_integrity_error(exc: IntegrityError) -> bool:
    constraint_name = getattr(exc.orig, "constraint_name", None)
    if constraint_name == "uq_races_user_uid_slug":
        return True
    message = str(exc.orig).lower()
    return "uq_races_user_uid_slug" in message or "slug" in message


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
        db_race = Race(
            name=race_data.name,
            slug=slug,
            user_uid=user_uid,
            status=RaceStatus.INACTIVE.value,
            scheduled_start_at=race_data.scheduled_start_at,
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
    """Return True if a race with race_uid exists without loading JSONB columns."""
    result = await db.execute(select(1).select_from(Race).where(Race.uid == race_uid))
    return result.scalar_one_or_none() is not None


async def get_race_metadata(db: AsyncSession, race_uid: uuid.UUID) -> Race | None:
    """Load only minimal ownership & status columns for authorization checks."""
    stmt = (
        select(Race)
        .options(load_only(Race.uid, Race.user_uid, Race.status))
        .where(Race.uid == race_uid)
    )
    result = await db.execute(stmt)
    return result.scalars().first()


async def get_race(db: AsyncSession, race_uid: uuid.UUID) -> Race | None:
    """Retrieve a single race session by its unique identifier without heavy telemetry arrays."""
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


async def get_race_telemetry(db: AsyncSession, race_uid: uuid.UUID) -> Race | None:
    """Retrieve only the live telemetry columns for a specific race session."""
    stmt = (
        select(Race)
        .options(
            load_only(
                Race.uid,
                Race.gps_data,
                Race.hr_data,
                Race.wearable_battery_pct,
                Race.phone_battery_pct,
            )
        )
        .where(Race.uid == race_uid)
    )
    result = await db.execute(stmt)
    return result.scalars().first()


async def list_races(
    db: AsyncSession,
    user_uid: uuid.UUID | None = None,
    limit: int = 100,
    offset: int = 0,
) -> Sequence[Race]:
    """Retrieve race sessions without loading heavy telemetry JSONB arrays."""
    stmt = select(Race).options(*_race_summary_options()).limit(limit).offset(offset)
    if user_uid is not None:
        stmt = stmt.where(Race.user_uid == user_uid)
    result = await db.execute(stmt)
    return result.scalars().all()


async def update_race(
    db: AsyncSession,
    race_uid: uuid.UUID,
    race_data: RaceUpdate,
) -> Race | None:
    """Update an existing race session in a single query without loading telemetry."""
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
    """Update the status of an existing race session without loading telemetry."""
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


async def update_race_route(
    db: AsyncSession,
    race_uid: uuid.UUID,
    route: list[dict[str, float]],
) -> Race | None:
    """Update the planned route of an existing race session without loading telemetry."""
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


async def append_race_telemetry(
    db: AsyncSession,
    race_uid: uuid.UUID,
    new_gps: list[tuple[int, float, float]],
    new_hr: list[tuple[int, int]],
    wearable_battery_pct: int | None = None,
    phone_battery_pct: int | None = None,
) -> tuple[str, datetime] | None:
    """
    Atomically appends new telemetry data via PostgreSQL JSONB concatenation,
    updates last_telemetry_at, activates an inactive race, and returns (status, last_telemetry_at).
    """
    now = datetime.now(UTC)
    values: dict[str, Any] = {
        "last_telemetry_at": now,
        "status": case(
            (Race.status == RaceStatus.INACTIVE.value, RaceStatus.ACTIVE.value),
            else_=Race.status,
        ),
    }
    if new_gps:
        values["gps_data"] = func.coalesce(Race.gps_data, cast([], JSONB)).op("||")(
            cast(new_gps, JSONB)
        )
    if new_hr:
        values["hr_data"] = func.coalesce(Race.hr_data, cast([], JSONB)).op("||")(
            cast(new_hr, JSONB)
        )
    if wearable_battery_pct is not None:
        values["wearable_battery_pct"] = wearable_battery_pct
    if phone_battery_pct is not None:
        values["phone_battery_pct"] = phone_battery_pct

    stmt = (
        update(Race)
        .where(Race.uid == race_uid)
        .values(**values)
        .returning(Race.status, Race.last_telemetry_at)
    )
    result = await db.execute(stmt)
    row = result.first()
    if row is None:
        return None
    await db.commit()
    return str(row.status), row.last_telemetry_at


async def delete_race(db: AsyncSession, race_uid: uuid.UUID) -> bool:
    """Delete a race session from the database without loading JSONB payloads."""
    stmt = delete(Race).where(Race.uid == race_uid).returning(Race.uid)
    result = await db.execute(stmt)
    deleted = result.scalar_one_or_none() is not None
    if deleted:
        await db.commit()
    return deleted
