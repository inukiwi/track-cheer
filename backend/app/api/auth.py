from fastapi import APIRouter, Depends, status

from app.api.deps import AsyncSessionDependency, CurrentUserDependency
from app.core.config import settings
from app.core.errors import AppError
from app.core.rate_limit import require_rate_limit
from app.core.security import verify_password_async
from app.crud import user as crud_user
from app.lib import auth as auth_lib
from app.schemas.auth import AuthConfigResponse, RefreshTokenRequest, TokenPairResponse
from app.schemas.user import UserCreate, UserLogin, UserPasswordChange, UserResponse, UserUpdate

router = APIRouter(prefix="/auth", tags=["Auth"])

auth_rate_limit = Depends(
    require_rate_limit("auth", "rate_limit_auth_requests", "rate_limit_auth_window_seconds")
)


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
        return await crud_user.create_user(db=db, user_data=user)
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


@router.post("/login", response_model=TokenPairResponse, dependencies=[auth_rate_limit])
async def login_user(user: UserLogin, db: AsyncSessionDependency):
    """Endpoint to authenticate a user and issue access and refresh tokens."""
    tokens = await auth_lib.authenticate_user(db=db, email=user.email, password=user.password)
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


@router.get("/config", response_model=AuthConfigResponse)
async def get_auth_config():
    """Endpoint returning public authentication configuration."""
    return AuthConfigResponse(allow_registration=settings.allow_registration)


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

    try:
        return await crud_user.update_user(db=db, user=current_user, user_data=user_update)
    except crud_user.DuplicateEmailError as exc:
        raise AppError(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists",
            code="EMAIL_ALREADY_EXISTS",
        ) from exc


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
