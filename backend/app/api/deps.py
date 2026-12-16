import uuid
from typing import Annotated

import jwt
from fastapi import Depends, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db_session
from app.core.errors import AppError
from app.core.rate_limit import require_rate_limit
from app.core.security import decode_token
from app.crud import race as crud_race
from app.crud.user import get_user_by_id
from app.models.race import Race
from app.models.user import User

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")
oauth2_scheme_optional = OAuth2PasswordBearer(tokenUrl="/api/auth/login", auto_error=False)

AsyncSessionDependency = Annotated[AsyncSession, Depends(get_db_session)]

auth_rate_limit = Depends(
    require_rate_limit("auth", "rate_limit_auth_requests", "rate_limit_auth_window_seconds")
)
email_rate_limit = Depends(
    require_rate_limit("email", "rate_limit_email_requests", "rate_limit_email_window_seconds")
)
subscription_rate_limit = Depends(
    require_rate_limit(
        "subscription",
        "rate_limit_subscription_requests",
        "rate_limit_subscription_window_seconds",
    )
)


async def _resolve_user_from_token(db: AsyncSession, token: str) -> User:
    credentials_exception = AppError(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        code="INVALID_CREDENTIALS",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = decode_token(token)
        user_id: str | None = payload.get("sub")
        token_type: str | None = payload.get("token_type")
        if user_id is None or token_type != "access":
            raise credentials_exception
        user_uuid = uuid.UUID(str(user_id))
    except (jwt.PyJWTError, ValueError) as exc:
        raise credentials_exception from exc

    user = await get_user_by_id(db, user_uuid)
    if (
        user is None
        or not user.is_active
        or (settings.email_enabled and not user.email_verified)
    ):
        raise credentials_exception
    return user


async def get_current_user(
    db: AsyncSessionDependency,
    token: Annotated[str, Depends(oauth2_scheme)],
) -> User:
    return await _resolve_user_from_token(db, token)


async def get_optional_current_user(
    db: AsyncSessionDependency,
    token: Annotated[str | None, Depends(oauth2_scheme_optional)],
) -> User | None:
    if token is None:
        return None
    return await _resolve_user_from_token(db, token)


CurrentUserDependency = Annotated[User, Depends(get_current_user)]
OptionalCurrentUserDependency = Annotated[User | None, Depends(get_optional_current_user)]


async def require_admin_user(current_user: CurrentUserDependency) -> User:
    """Ensure the authenticated user holds admin privileges."""
    if not bool(current_user.is_admin):
        raise AppError(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin access required",
            code="ADMIN_REQUIRED",
        )
    return current_user


AdminUserDependency = Annotated[User, Depends(require_admin_user)]


async def require_owned_race(
    race_uid: uuid.UUID,
    db: AsyncSessionDependency,
    current_user: CurrentUserDependency,
) -> Race:
    """Retrieve minimal race metadata and verify that the current user owns it."""
    race_meta = await crud_race.get_race_metadata(db=db, race_uid=race_uid)
    if not race_meta:
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Race not found",
            code="RACE_NOT_FOUND",
        )
    if race_meta.user_uid != current_user.uid:
        raise AppError(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to access this race",
            code="RACE_ACCESS_DENIED",
        )
    return race_meta


OwnedRaceDependency = Annotated[Race, Depends(require_owned_race)]
