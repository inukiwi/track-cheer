import logging
import uuid
from datetime import UTC, datetime, timedelta

import jwt
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import (
    DUMMY_PASSWORD_HASH,
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password_async,
    hash_token,
    verify_password_async,
)
from app.crud import user as crud_user
from app.models.refresh_token import RefreshToken
from app.models.user import User

logger = logging.getLogger("track_cheer.auth")


async def authenticate_user(db: AsyncSession, email: str, password: str) -> dict[str, str] | None:
    """
    Authenticate a user by email and password, equalize timing on unknown emails,
    reject inactive users, and persist a hashed refresh token record.
    """
    normalized_email = email.strip().lower()
    result = await db.execute(select(User).where(User.email == normalized_email))
    user = result.scalars().first()

    candidate_hash = user.hashed_password if user is not None else DUMMY_PASSWORD_HASH
    password_ok = await verify_password_async(password, candidate_hash)

    if user is None or not user.is_active or not password_ok:
        return None

    access_token = create_access_token(data={"sub": str(user.uid)})
    refresh_token, refresh_expires_at = create_refresh_token(data={"sub": str(user.uid)})

    db.add(
        RefreshToken(
            user_uid=user.uid,
            token_hash=hash_token(refresh_token),
            expires_at=refresh_expires_at,
        )
    )
    await db.commit()

    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "bearer",
    }


async def rotate_refresh_token(
    db: AsyncSession,
    refresh_token_str: str,
) -> dict[str, str] | None:
    """
    Validate and rotate a persisted refresh token.
    If a previously revoked refresh token is presented again, revoke all active
    refresh tokens for that user (reuse detection).
    """
    try:
        payload = decode_token(refresh_token_str)
        if payload.get("token_type") != "refresh":
            return None
        user_id_str = payload.get("sub")
        if not user_id_str:
            return None
        user_uuid = uuid.UUID(str(user_id_str))
    except (jwt.PyJWTError, ValueError):
        return None

    token_digest = hash_token(refresh_token_str)
    stmt = (
        select(RefreshToken)
        .where(RefreshToken.token_hash == token_digest)
        .with_for_update()
    )
    result = await db.execute(stmt)
    db_token = result.scalars().first()

    if db_token is None:
        return None

    now = datetime.now(UTC)
    if db_token.revoked_at is not None:
        logger.warning(
            "Refresh token reuse detected for user %s; revoking all tokens.",
            db_token.user_uid,
        )
        await db.execute(
            update(RefreshToken)
            .where(RefreshToken.user_uid == db_token.user_uid)
            .where(RefreshToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        await db.commit()
        return None

    if db_token.expires_at <= now:
        return None

    user = await crud_user.get_user_by_id(db, user_uuid)
    if user is None or not user.is_active:
        db_token.revoked_at = now
        await db.commit()
        return None

    db_token.revoked_at = now
    new_access_token = create_access_token(data={"sub": str(user.uid)})
    new_refresh_token, new_refresh_expires_at = create_refresh_token(data={"sub": str(user.uid)})
    db.add(
        RefreshToken(
            user_uid=user.uid,
            token_hash=hash_token(new_refresh_token),
            expires_at=new_refresh_expires_at,
        )
    )
    await db.commit()

    return {
        "access_token": new_access_token,
        "refresh_token": new_refresh_token,
        "token_type": "bearer",
    }


async def change_user_password(
    db: AsyncSession,
    user: User,
    current_password: str,
    new_password: str,
) -> dict[str, str] | None:
    """
    Verify current password, update password hash, revoke all active refresh tokens,
    and issue a fresh token pair for the active session.
    """
    if not await verify_password_async(current_password, user.hashed_password):
        return None

    user.hashed_password = await hash_password_async(new_password)
    now = datetime.now(UTC)
    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_uid == user.uid)
        .where(RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )

    access_token = create_access_token(data={"sub": str(user.uid)})
    refresh_token, refresh_expires_at = create_refresh_token(data={"sub": str(user.uid)})
    db.add(
        RefreshToken(
            user_uid=user.uid,
            token_hash=hash_token(refresh_token),
            expires_at=refresh_expires_at,
        )
    )
    await db.commit()

    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "bearer",
    }


async def revoke_refresh_token(db: AsyncSession, refresh_token_str: str) -> None:
    """Revoke a single refresh token on explicit logout (idempotent)."""
    token_digest = hash_token(refresh_token_str)
    now = datetime.now(UTC)
    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.token_hash == token_digest)
        .where(RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    await db.commit()


async def delete_expired_refresh_tokens(db: AsyncSession, retention_days: int = 7) -> int:
    """Delete refresh tokens expired beyond the retention window."""
    cutoff = datetime.now(UTC) - timedelta(days=retention_days)
    result = await db.execute(delete(RefreshToken).where(RefreshToken.expires_at < cutoff))
    await db.commit()
    return result.rowcount or 0
