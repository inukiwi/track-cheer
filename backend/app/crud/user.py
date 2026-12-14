import uuid

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password_async
from app.models.user import User
from app.schemas.user import UserCreate, UserUpdate


class DuplicateEmailError(Exception):
    """Raised when attempting to register an email address that already exists."""


class DuplicateUsernameError(Exception):
    """Raised when attempting to register a username that already exists."""


def _is_username_integrity_error(exc: IntegrityError) -> bool:
    constraint_name = getattr(exc.orig, "constraint_name", None)
    if constraint_name == "ix_users_username_lower":
        return True
    message = str(exc.orig).lower()
    return "ix_users_username_lower" in message or "username" in message


async def create_user(
    db: AsyncSession,
    user_data: UserCreate,
    *,
    email_verified: bool = True,
) -> User:
    """Create a new user in the database with async Argon2 hashing."""
    hashed_password = await hash_password_async(user_data.password)
    db_user = User(
        email=user_data.email,
        hashed_password=hashed_password,
        username=user_data.username,
        display_name=user_data.display_name,
        email_verified=email_verified,
    )
    db.add(db_user)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        if _is_username_integrity_error(exc):
            raise DuplicateUsernameError("An account with this username already exists") from exc
        raise DuplicateEmailError("An account with this email already exists") from exc
    await db.refresh(db_user)
    return db_user


async def delete_unverified_user(db: AsyncSession, user_uid: uuid.UUID) -> None:
    """Delete an unverified user record (used for compensating cleanup on email failure)."""
    await db.execute(
        delete(User).where(User.uid == user_uid).where(User.email_verified.is_(False))
    )
    await db.commit()


async def update_user(
    db: AsyncSession,
    user: User,
    user_data: UserUpdate,
    *,
    apply_email: bool = True,
) -> User:
    """Update editable profile fields on an existing user."""
    changed = False
    if "display_name" in user_data.model_fields_set:
        user.display_name = user_data.display_name
        changed = True
    if (
        apply_email
        and "email" in user_data.model_fields_set
        and user_data.email is not None
        and user_data.email != user.email
    ):
        user.email = user_data.email
        user.pending_email = None
        changed = True

    if not changed:
        return user

    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise DuplicateEmailError("An account with this email already exists") from exc
    await db.refresh(user)
    return user


async def get_user_by_email(db: AsyncSession, email: str) -> User | None:
    """Retrieve a user from the database by normalized email."""
    normalized = email.strip().lower()
    result = await db.execute(select(User).where(User.email == normalized))
    return result.scalars().first()


async def get_user_by_username(db: AsyncSession, username: str) -> User | None:
    """Retrieve a user from the database by case-insensitive username."""
    normalized = username.strip().lower()
    result = await db.execute(select(User).where(func.lower(User.username) == normalized))
    return result.scalars().first()


async def get_user_by_id(db: AsyncSession, user_id: uuid.UUID) -> User | None:
    """Retrieve a user from the database by their ID."""
    result = await db.execute(select(User).where(User.uid == user_id))
    return result.scalars().first()
