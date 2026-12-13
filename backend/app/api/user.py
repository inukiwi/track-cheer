from fastapi import APIRouter, status

from app.api.deps import AsyncSessionDependency, CurrentUserDependency, auth_rate_limit
from app.core.errors import AppError
from app.core.security import verify_password_async
from app.crud import race as crud_race
from app.crud import user as crud_user
from app.lib import auth as auth_lib
from app.schemas.auth import TokenPairResponse
from app.schemas.race import RaceResponse
from app.schemas.user import UserPasswordChange, UserResponse, UserUpdate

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
