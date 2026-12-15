import uuid
from collections.abc import Sequence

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


async def list_pending_cheers(
    db: AsyncSession,
    race_uid: uuid.UUID,
) -> list[CheerMessage]:
    """Return undelivered cheer messages for a race in chronological order without mutating state."""
    stmt = (
        select(CheerMessage)
        .where(CheerMessage.race_uid == race_uid)
        .where(CheerMessage.is_delivered.is_(False))
        .order_by(CheerMessage.timestamp.asc())
    )
    result = await db.execute(stmt)
    return list(result.scalars().all())


async def ack_cheers(
    db: AsyncSession,
    race_uid: uuid.UUID,
    cheer_ids: Sequence[uuid.UUID],
    *,
    commit: bool = True,
) -> int:
    """Mark the given undelivered cheer messages for a race as delivered."""
    unique_ids = list(dict.fromkeys(cheer_ids))
    if not unique_ids:
        return 0

    stmt = (
        update(CheerMessage)
        .where(CheerMessage.race_uid == race_uid)
        .where(CheerMessage.id.in_(unique_ids))
        .where(CheerMessage.is_delivered.is_(False))
        .values(is_delivered=True)
        .returning(CheerMessage.id)
    )
    result = await db.execute(stmt)
    acked_count = len(result.scalars().all())
    if commit and acked_count > 0:
        await db.commit()
    return acked_count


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
