import uuid

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.cheer import CheerMessage


async def create_cheer(
    db: AsyncSession,
    race_uid: uuid.UUID,
    sender_name: str,
    message_text: str | None = None,
    filename: str | None = None,
) -> CheerMessage:
    """Creates and persists a new cheer message."""
    cheer = CheerMessage(
        race_uid=race_uid,
        sender_name=sender_name,
        message_text=message_text,
        filename=filename,
    )
    db.add(cheer)
    await db.commit()
    await db.refresh(cheer)
    return cheer


async def claim_pending_cheers(
    db: AsyncSession,
    race_uid: uuid.UUID,
) -> list[CheerMessage]:
    """
    Atomically claims undelivered cheer messages for a race and marks them as delivered.
    Uses FOR UPDATE SKIP LOCKED so concurrent polling requests never double-deliver.
    """
    pending_ids = (
        select(CheerMessage.id)
        .where(CheerMessage.race_uid == race_uid)
        .where(CheerMessage.is_delivered.is_(False))
        .order_by(CheerMessage.timestamp.asc())
        .with_for_update(skip_locked=True)
    )
    stmt = (
        update(CheerMessage)
        .where(CheerMessage.id.in_(pending_ids))
        .values(is_delivered=True)
        .returning(CheerMessage)
    )
    result = await db.execute(stmt)
    cheers = sorted(result.scalars().all(), key=lambda c: c.timestamp)
    await db.commit()
    return cheers


async def get_race_cheer(
    db: AsyncSession,
    race_uid: uuid.UUID,
    cheer_id: uuid.UUID,
) -> CheerMessage | None:
    """Fetch a single cheer message scoped to a specific race."""
    stmt = (
        select(CheerMessage)
        .where(CheerMessage.id == cheer_id)
        .where(CheerMessage.race_uid == race_uid)
    )
    result = await db.execute(stmt)
    return result.scalars().first()


async def list_cheer_audio_filenames(
    db: AsyncSession,
    race_uid: uuid.UUID,
) -> list[str]:
    """Return all non-empty stored audio filenames for a race."""
    stmt = (
        select(CheerMessage.filename)
        .where(CheerMessage.race_uid == race_uid)
        .where(CheerMessage.filename.is_not(None))
    )
    result = await db.execute(stmt)
    return [name for name in result.scalars().all() if name]
