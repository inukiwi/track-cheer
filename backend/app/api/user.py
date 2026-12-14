import logging

from fastapi import APIRouter, status

from app.api.deps import (
    AsyncSessionDependency,
    CurrentUserDependency,
    auth_rate_limit,
    email_rate_limit,
)
from app.core.config import settings
from app.core.errors import AppError
from app.core.security import verify_password_async
from app.crud import race as crud_race
from app.crud import user as crud_user
from app.lib import auth as auth_lib
from app.lib import email as email_lib
from app.schemas.auth import MessageResponse, TokenPairResponse
from app.schemas.race import RaceResponse
from app.schemas.user import UserPasswordChange, UserResponse, UserUpdate

logger = logging.getLogger("track_cheer.user")

router = APIRouter(prefix="/user", tags=["User"])


@router.get("/me", response_model=UserResponse)
async def get_current_user_profile(current_user: CurrentUserDependency):
    """Endpoint to get the current authenticated user profile."""
    return current_user


@router.patch("/me", response_model=UserResponse, dependencies=[auth_rate_limit])
async def update_current_user_profile(
    user_update: UserUpdate,
    db: AsyncSessionDependency,
    current_user: CurrentUserDependency,
):
    """Endpoint to update the current authenticated user profile."""
    email_changed = (
        "email" in user_update.model_fields_set
        and user_update.email is not None
        and user_update.email != current_user.email
    )
    if email_changed:
        if not user_update.current_password:
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Current password is required to change your email address",
                code="CURRENT_PASSWORD_REQUIRED",
            )
        if not await verify_password_async(
            user_update.current_password,
            current_user.hashed_password,
        ):
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Current password is incorrect",
                code="INVALID_CURRENT_PASSWORD",
            )

    if email_changed and settings.email_enabled and user_update.email is not None:
        updated_user = await crud_user.update_user(
            db=db,
            user=current_user,
            user_data=user_update,
            apply_email=False,
        )
        previous_pending_email = updated_user.pending_email
        try:
            raw_token = await auth_lib.request_email_change(
                db=db,
                user=updated_user,
                new_email=user_update.email,
            )
        except crud_user.DuplicateEmailError as exc:
            raise AppError(
                status_code=status.HTTP_409_CONFLICT,
                detail="An account with this email already exists",
                code="EMAIL_ALREADY_EXISTS",
            ) from exc

        try:
            await email_lib.send_email_change_verification_email(
                to_email=user_update.email,
                recipient_name=updated_user.display_name or updated_user.username,
                token=raw_token,
            )
        except email_lib.EmailDeliveryError as exc:
            logger.exception(
                "Failed to send email change verification to %s", user_update.email
            )
            await auth_lib.revert_email_change_request(
                db=db,
                user=updated_user,
                previous_pending_email=previous_pending_email,
            )
            raise AppError(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Unable to send verification email. Please try again later.",
                code="EMAIL_DELIVERY_FAILED",
            ) from exc
        return updated_user

    try:
        return await crud_user.update_user(db=db, user=current_user, user_data=user_update)
    except crud_user.DuplicateEmailError as exc:
        raise AppError(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists",
            code="EMAIL_ALREADY_EXISTS",
        ) from exc


@router.post(
    "/me/resend-email-change",
    response_model=MessageResponse,
    dependencies=[email_rate_limit],
)
async def resend_pending_email_change(
    db: AsyncSessionDependency,
    current_user: CurrentUserDependency,
):
    """Resend verification email for a pending email address change."""
    if not settings.email_enabled:
        raise AppError(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email support is disabled",
            code="EMAIL_DISABLED",
        )
    if not current_user.pending_email:
        raise AppError(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No pending email change to verify",
            code="NO_PENDING_EMAIL",
        )

    raw_token = await auth_lib.resend_email_change(db=db, user=current_user)
    if raw_token is None:
        raise AppError(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Please wait a minute before requesting another verification email",
            code="RATE_LIMIT_EXCEEDED",
            headers={"Retry-After": str(auth_lib.EMAIL_RESEND_COOLDOWN_SECONDS)},
        )

    try:
        await email_lib.send_email_change_verification_email(
            to_email=current_user.pending_email,
            recipient_name=current_user.display_name or current_user.username,
            token=raw_token,
        )
    except email_lib.EmailDeliveryError as exc:
        logger.exception(
            "Failed to resend email change verification to %s", current_user.pending_email
        )
        raise AppError(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to send verification email. Please try again later.",
            code="EMAIL_DELIVERY_FAILED",
        ) from exc

    return MessageResponse(detail=f"Verification email resent to {current_user.pending_email}")


@router.delete("/me/pending-email", response_model=UserResponse, dependencies=[auth_rate_limit])
async def cancel_pending_email_change(
    db: AsyncSessionDependency,
    current_user: CurrentUserDependency,
):
    """Cancel a pending email change and clear unused verification tokens."""
    return await auth_lib.cancel_pending_email_change(db=db, user=current_user)


@router.put("/me/password", response_model=TokenPairResponse, dependencies=[auth_rate_limit])
async def change_current_user_password(
    body: UserPasswordChange,
    db: AsyncSessionDependency,
    current_user: CurrentUserDependency,
):
    """Endpoint to change the current user's password and rotate session tokens."""
    tokens = await auth_lib.change_user_password(
        db=db,
        user=current_user,
        current_password=body.current_password,
        new_password=body.new_password,
    )
    if not tokens:
        raise AppError(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect",
            code="INVALID_CURRENT_PASSWORD",
        )
    return tokens


@router.get("/{username}/race/{slug}", response_model=RaceResponse)
async def get_user_race(username: str, slug: str, db: AsyncSessionDependency):
    """Retrieve a race session by the owning user's username and the race slug."""
    race = await crud_race.get_race_by_username_and_slug(db=db, username=username, slug=slug)
    if not race:
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Race not found",
            code="RACE_NOT_FOUND",
        )
    return race
