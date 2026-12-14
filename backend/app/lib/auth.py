import logging
import secrets
import uuid
from datetime import UTC, datetime, timedelta

import jwt
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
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
from app.models.user_action_token import UserActionToken, UserActionTokenPurpose

logger = logging.getLogger("track_cheer.auth")

EMAIL_RESEND_COOLDOWN_SECONDS = 60


class EmailNotVerifiedError(Exception):
    """Raised when an unverified user attempts to authenticate while email is enabled."""


class InvalidActionTokenError(Exception):
    """Raised when an email verification or password reset token is invalid or expired."""


async def authenticate_user(db: AsyncSession, email: str, password: str) -> dict[str, str] | None:
    """
    Authenticate a user by email and password, equalize timing on unknown emails,
    reject inactive or unverified users, and persist a hashed refresh token record.
    """
    normalized_email = email.strip().lower()
    result = await db.execute(select(User).where(User.email == normalized_email))
    user = result.scalars().first()

    candidate_hash = user.hashed_password if user is not None else DUMMY_PASSWORD_HASH
    password_ok = await verify_password_async(password, candidate_hash)

    if user is None or not user.is_active or not password_ok:
        return None

    if settings.email_enabled and not user.email_verified:
        raise EmailNotVerifiedError("Email address is not verified")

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
    if (
        user is None
        or not user.is_active
        or (settings.email_enabled and not user.email_verified)
    ):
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


async def _invalidate_unused_action_tokens(
    db: AsyncSession,
    user_uid: uuid.UUID,
    purpose: UserActionTokenPurpose,
    now: datetime,
) -> None:
    await db.execute(
        update(UserActionToken)
        .where(UserActionToken.user_uid == user_uid)
        .where(UserActionToken.purpose == purpose.value)
        .where(UserActionToken.used_at.is_(None))
        .values(used_at=now)
    )


async def issue_action_token(
    db: AsyncSession,
    *,
    user_uid: uuid.UUID,
    purpose: UserActionTokenPurpose,
    target_email: str | None,
    expires_delta: timedelta,
    enforce_cooldown: bool = False,
) -> str | None:
    """
    Create a single-use hashed action token, optionally enforcing a per-user cooldown
    and invalidating any prior unused tokens for the same (user, purpose).
    """
    now = datetime.now(UTC)
    if enforce_cooldown:
        latest_stmt = (
            select(UserActionToken)
            .where(UserActionToken.user_uid == user_uid)
            .where(UserActionToken.purpose == purpose.value)
            .where(UserActionToken.used_at.is_(None))
            .order_by(UserActionToken.created_at.desc())
            .limit(1)
        )
        latest_result = await db.execute(latest_stmt)
        latest = latest_result.scalars().first()
        if (
            latest is not None
            and (now - latest.created_at).total_seconds() < EMAIL_RESEND_COOLDOWN_SECONDS
        ):
            return None

    await _invalidate_unused_action_tokens(db, user_uid, purpose, now)
    raw_token = secrets.token_urlsafe(32)
    db.add(
        UserActionToken(
            user_uid=user_uid,
            purpose=purpose.value,
            target_email=target_email,
            token_hash=hash_token(raw_token),
            expires_at=now + expires_delta,
        )
    )
    await db.commit()
    return raw_token


async def verify_email_token(
    db: AsyncSession,
    raw_token: str,
) -> tuple[UserActionTokenPurpose, str]:
    """
    Atomically consume an email verification or email-change token and update the user.
    """
    now = datetime.now(UTC)
    token_digest = hash_token(raw_token)
    stmt = (
        select(UserActionToken)
        .where(UserActionToken.token_hash == token_digest)
        .where(
            UserActionToken.purpose.in_(
                [
                    UserActionTokenPurpose.EMAIL_VERIFICATION.value,
                    UserActionTokenPurpose.EMAIL_CHANGE.value,
                ]
            )
        )
        .with_for_update()
    )
    result = await db.execute(stmt)
    db_token = result.scalars().first()
    if db_token is None or db_token.used_at is not None or db_token.expires_at <= now:
        raise InvalidActionTokenError("Invalid or expired verification token")

    user = await crud_user.get_user_by_id(db, db_token.user_uid)
    if user is None or not user.is_active:
        raise InvalidActionTokenError("Invalid or expired verification token")

    purpose = UserActionTokenPurpose(db_token.purpose)
    if purpose == UserActionTokenPurpose.EMAIL_VERIFICATION:
        if db_token.target_email != user.email:
            raise InvalidActionTokenError("Invalid or expired verification token")
        user.email_verified = True
        user.email_verified_at = now
        db_token.used_at = now
        await _invalidate_unused_action_tokens(db, user.uid, purpose, now)
        await db.commit()
        return purpose, user.email

    if db_token.target_email is None or user.pending_email != db_token.target_email:
        raise InvalidActionTokenError("Invalid or expired verification token")

    existing = await crud_user.get_user_by_email(db, db_token.target_email)
    if existing is not None and existing.uid != user.uid:
        raise crud_user.DuplicateEmailError("An account with this email already exists")

    user.email = db_token.target_email
    user.pending_email = None
    user.email_verified = True
    user.email_verified_at = now
    db_token.used_at = now
    await _invalidate_unused_action_tokens(db, user.uid, purpose, now)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise crud_user.DuplicateEmailError("An account with this email already exists") from exc
    return purpose, user.email


async def request_email_change(db: AsyncSession, user: User, new_email: str) -> str:
    """
    Record a pending email address on the user and issue a single-use email_change token.
    """
    existing = await crud_user.get_user_by_email(db, new_email)
    if existing is not None and existing.uid != user.uid:
        raise crud_user.DuplicateEmailError("An account with this email already exists")

    now = datetime.now(UTC)
    user.pending_email = new_email
    await _invalidate_unused_action_tokens(db, user.uid, UserActionTokenPurpose.EMAIL_CHANGE, now)
    raw_token = secrets.token_urlsafe(32)
    db.add(
        UserActionToken(
            user_uid=user.uid,
            purpose=UserActionTokenPurpose.EMAIL_CHANGE.value,
            target_email=new_email,
            token_hash=hash_token(raw_token),
            expires_at=now + timedelta(hours=settings.email_verification_token_expire_hours),
        )
    )
    await db.commit()
    await db.refresh(user)
    return raw_token


async def revert_email_change_request(
    db: AsyncSession,
    user: User,
    previous_pending_email: str | None,
) -> None:
    """Restore previous pending_email and invalidate unused email_change tokens after SMTP failure."""
    now = datetime.now(UTC)
    user.pending_email = previous_pending_email
    await _invalidate_unused_action_tokens(db, user.uid, UserActionTokenPurpose.EMAIL_CHANGE, now)
    await db.commit()
    await db.refresh(user)


async def cancel_pending_email_change(db: AsyncSession, user: User) -> User:
    """Clear any pending email change and invalidate unused email_change tokens."""
    now = datetime.now(UTC)
    user.pending_email = None
    await _invalidate_unused_action_tokens(db, user.uid, UserActionTokenPurpose.EMAIL_CHANGE, now)
    await db.commit()
    await db.refresh(user)
    return user


async def resend_email_change(db: AsyncSession, user: User) -> str | None:
    """Re-issue an email_change token for the user's pending email, honoring the cooldown."""
    if not user.pending_email:
        return None
    return await issue_action_token(
        db,
        user_uid=user.uid,
        purpose=UserActionTokenPurpose.EMAIL_CHANGE,
        target_email=user.pending_email,
        expires_delta=timedelta(hours=settings.email_verification_token_expire_hours),
        enforce_cooldown=True,
    )


async def reset_user_password(db: AsyncSession, raw_token: str, new_password: str) -> None:
    """
    Atomically consume a password_reset token, update the password hash,
    verify matching unverified email if needed, and revoke all active refresh tokens.
    """
    now = datetime.now(UTC)
    token_digest = hash_token(raw_token)
    stmt = (
        select(UserActionToken)
        .where(UserActionToken.token_hash == token_digest)
        .where(UserActionToken.purpose == UserActionTokenPurpose.PASSWORD_RESET.value)
        .with_for_update()
    )
    result = await db.execute(stmt)
    db_token = result.scalars().first()
    if db_token is None or db_token.used_at is not None or db_token.expires_at <= now:
        raise InvalidActionTokenError("Invalid or expired password reset token")

    user = await crud_user.get_user_by_id(db, db_token.user_uid)
    if user is None or not user.is_active:
        raise InvalidActionTokenError("Invalid or expired password reset token")

    user.hashed_password = await hash_password_async(new_password)
    if not user.email_verified and db_token.target_email == user.email:
        user.email_verified = True
        user.email_verified_at = now

    db_token.used_at = now
    await _invalidate_unused_action_tokens(db, user.uid, UserActionTokenPurpose.PASSWORD_RESET, now)
    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_uid == user.uid)
        .where(RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    await db.commit()


async def delete_expired_action_tokens(db: AsyncSession, retention_days: int = 7) -> int:
    """Delete action tokens expired beyond the retention window."""
    cutoff = datetime.now(UTC) - timedelta(days=retention_days)
    result = await db.execute(delete(UserActionToken).where(UserActionToken.expires_at < cutoff))
    await db.commit()
    return result.rowcount or 0
