import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password_async
from app.models.user import User
from app.schemas.user import UserCreate


class DuplicateEmailError(Exception):
    """Raised when attempting to register an email address that already exists."""


async def create_user(db: AsyncSession, user_data: UserCreate) -> User:
    """Create a new user in the database with async Argon2 hashing."""
    hashed_password = await hash_password_async(user_data.password)
    db_user = User(
        email=user_data.email,
        hashed_password=hashed_password,
        username=user_data.username,
    )
    db.add(db_user)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise DuplicateEmailError("An account with this email already exists") from exc
    await db.refresh(db_user)
    return db_user


async def get_user_by_email(db: AsyncSession, email: str) -> User | None:
    """Retrieve a user from the database by normalized email."""
    normalized = email.strip().lower()
    result = await db.execute(select(User).where(User.email == normalized))
    return result.scalars().first()


async def get_user_by_id(db: AsyncSession, user_id: uuid.UUID) -> User | None:
    """Retrieve a user from the database by their ID."""
    result = await db.execute(select(User).where(User.uid == user_id))
    return result.scalars().first()
