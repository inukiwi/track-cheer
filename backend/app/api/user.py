from fastapi import APIRouter, status

from app.api.deps import AsyncSessionDependency
from app.core.errors import AppError
from app.crud import race as crud_race
from app.schemas.race import RaceResponse

router = APIRouter(prefix="/user", tags=["User"])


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
