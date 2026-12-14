import logging
from datetime import timedelta

from fastapi import APIRouter, status

from app.api.deps import AsyncSessionDependency, auth_rate_limit, email_rate_limit
from app.core.config import settings
from app.core.errors import AppError
from app.crud import user as crud_user
from app.lib import auth as auth_lib
from app.lib import email as email_lib
from app.models.user_action_token import UserActionTokenPurpose
from app.schemas.auth import (
    AuthConfigResponse,
    ForgotPasswordRequest,
    MessageResponse,
    RefreshTokenRequest,
    ResendVerificationRequest,
    ResetPasswordRequest,
    TokenPairResponse,
    VerifyEmailRequest,
    VerifyEmailResponse,
)
from app.schemas.user import UserCreate, UserLogin, UserResponse

logger = logging.getLogger("track_cheer.auth")

router = APIRouter(prefix="/auth", tags=["Auth"])


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[auth_rate_limit],
)
async def register_user(user: UserCreate, db: AsyncSessionDependency):
    """Endpoint to register a new user."""
    if not settings.allow_registration:
        raise AppError(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Registration is disabled",
            code="REGISTRATION_DISABLED",
        )
    try:
        if settings.email_enabled:
            created = await crud_user.create_user(db=db, user_data=user, email_verified=False)
        else:
            created = await crud_user.create_user(db=db, user_data=user)
    except crud_user.DuplicateUsernameError as exc:
        raise AppError(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this username already exists",
            code="USERNAME_ALREADY_EXISTS",
        ) from exc
    except crud_user.DuplicateEmailError as exc:
        raise AppError(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists",
            code="EMAIL_ALREADY_EXISTS",
        ) from exc

    if settings.email_enabled:
        raw_token = await auth_lib.issue_action_token(
            db=db,
            user_uid=created.uid,
            purpose=UserActionTokenPurpose.EMAIL_VERIFICATION,
            target_email=created.email,
            expires_delta=timedelta(hours=settings.email_verification_token_expire_hours),
        )
        if raw_token is not None:
            try:
                await email_lib.send_verification_email(
                    to_email=created.email,
                    recipient_name=created.display_name or created.username,
                    token=raw_token,
                )
            except email_lib.EmailDeliveryError as exc:
                logger.exception("Failed to send registration verification email to %s", created.email)
                await crud_user.delete_unverified_user(db=db, user_uid=created.uid)
                raise AppError(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Unable to send verification email. Please try again later.",
                    code="EMAIL_DELIVERY_FAILED",
                ) from exc

    return created


@router.post("/login", response_model=TokenPairResponse, dependencies=[auth_rate_limit])
async def login_user(user: UserLogin, db: AsyncSessionDependency):
    """Endpoint to authenticate a user and issue access and refresh tokens."""
    try:
        tokens = await auth_lib.authenticate_user(db=db, email=user.email, password=user.password)
    except auth_lib.EmailNotVerifiedError as exc:
        raise AppError(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Please verify your email address before signing in",
            code="EMAIL_NOT_VERIFIED",
        ) from exc
    if not tokens:
        raise AppError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            code="INVALID_LOGIN",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return tokens


@router.post("/refresh", response_model=TokenPairResponse, dependencies=[auth_rate_limit])
async def refresh_tokens(body: RefreshTokenRequest, db: AsyncSessionDependency):
    """Endpoint to rotate a refresh token and issue a fresh token pair."""
    tokens = await auth_lib.rotate_refresh_token(db=db, refresh_token_str=body.refresh_token)
    if not tokens:
        raise AppError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token",
            code="INVALID_REFRESH_TOKEN",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return tokens


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT, dependencies=[auth_rate_limit])
async def logout_user(body: RefreshTokenRequest, db: AsyncSessionDependency):
    """Revoke the provided refresh token on logout."""
    await auth_lib.revoke_refresh_token(db=db, refresh_token_str=body.refresh_token)


@router.post("/verify-email", response_model=VerifyEmailResponse, dependencies=[auth_rate_limit])
async def verify_email(body: VerifyEmailRequest, db: AsyncSessionDependency):
    """Verify an email verification or email change token."""
    try:
        purpose, verified_email = await auth_lib.verify_email_token(db=db, raw_token=body.token)
    except auth_lib.InvalidActionTokenError as exc:
        raise AppError(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This verification link is invalid or has expired",
            code="INVALID_VERIFICATION_TOKEN",
        ) from exc
    except crud_user.DuplicateEmailError as exc:
        raise AppError(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists",
            code="EMAIL_ALREADY_EXISTS",
        ) from exc

    detail = (
        "Your email address has been updated and verified."
        if purpose == UserActionTokenPurpose.EMAIL_CHANGE
        else "Your email address has been verified. You can now sign in."
    )
    response_purpose = (
        "email_change"
        if purpose == UserActionTokenPurpose.EMAIL_CHANGE
        else "email_verification"
    )
    return VerifyEmailResponse(
        purpose=response_purpose,
        email=verified_email,
        detail=detail,
    )


@router.post("/resend-verification", response_model=MessageResponse, dependencies=[email_rate_limit])
async def resend_verification(body: ResendVerificationRequest, db: AsyncSessionDependency):
    """Re-send an email verification link for an unverified account without enumerating users."""
    if not settings.email_enabled:
        raise AppError(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email support is disabled",
            code="EMAIL_DISABLED",
        )

    user = await crud_user.get_user_by_email(db=db, email=body.email)
    if user is not None and user.is_active and not user.email_verified:
        raw_token = await auth_lib.issue_action_token(
            db=db,
            user_uid=user.uid,
            purpose=UserActionTokenPurpose.EMAIL_VERIFICATION,
            target_email=user.email,
            expires_delta=timedelta(hours=settings.email_verification_token_expire_hours),
            enforce_cooldown=True,
        )
        if raw_token is not None:
            try:
                await email_lib.send_verification_email(
                    to_email=user.email,
                    recipient_name=user.display_name or user.username,
                    token=raw_token,
                )
            except email_lib.EmailDeliveryError:
                logger.exception("Failed to resend verification email to %s", user.email)

    return MessageResponse(
        detail="If an unverified account exists for that email, a new verification link has been sent."
    )


@router.post("/forgot-password", response_model=MessageResponse, dependencies=[email_rate_limit])
async def forgot_password(body: ForgotPasswordRequest, db: AsyncSessionDependency):
    """Send a password reset link if an active account exists, without enumerating users."""
    if not settings.email_enabled:
        raise AppError(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email support is disabled",
            code="EMAIL_DISABLED",
        )

    user = await crud_user.get_user_by_email(db=db, email=body.email)
    if user is not None and user.is_active:
        raw_token = await auth_lib.issue_action_token(
            db=db,
            user_uid=user.uid,
            purpose=UserActionTokenPurpose.PASSWORD_RESET,
            target_email=user.email,
            expires_delta=timedelta(minutes=settings.password_reset_token_expire_minutes),
            enforce_cooldown=True,
        )
        if raw_token is not None:
            try:
                await email_lib.send_password_reset_email(
                    to_email=user.email,
                    recipient_name=user.display_name or user.username,
                    token=raw_token,
                )
            except email_lib.EmailDeliveryError:
                logger.exception("Failed to send password reset email to %s", user.email)

    return MessageResponse(
        detail="If an account exists for that email, a password reset link has been sent."
    )


@router.post("/reset-password", response_model=MessageResponse, dependencies=[auth_rate_limit])
async def reset_password(body: ResetPasswordRequest, db: AsyncSessionDependency):
    """Complete a password reset using a single-use reset token."""
    if not settings.email_enabled:
        raise AppError(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email support is disabled",
            code="EMAIL_DISABLED",
        )

    try:
        await auth_lib.reset_user_password(
            db=db,
            raw_token=body.token,
            new_password=body.new_password,
        )
    except auth_lib.InvalidActionTokenError as exc:
        raise AppError(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This password reset link is invalid or has expired",
            code="INVALID_RESET_TOKEN",
        ) from exc

    return MessageResponse(detail="Your password has been reset. You can now sign in.")


@router.get("/config", response_model=AuthConfigResponse)
async def get_auth_config():
    """Endpoint returning public authentication configuration."""
    return AuthConfigResponse(
        allow_registration=settings.allow_registration,
        email_enabled=settings.email_enabled,
        require_email_verification=settings.email_enabled,
    )
