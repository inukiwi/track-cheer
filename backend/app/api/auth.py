from fastapi import APIRouter, Depends, status

from app.api.deps import AsyncSessionDependency, CurrentUserDependency
from app.core.config import settings
from app.core.errors import AppError
from app.core.rate_limit import require_rate_limit
from app.crud import user as crud_user
from app.lib import auth as auth_lib
from app.schemas.auth import AuthConfigResponse, RefreshTokenRequest, TokenPairResponse
from app.schemas.user import UserCreate, UserLogin, UserResponse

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
