import uuid
from unittest.mock import AsyncMock

from httpx import ASGITransport, AsyncClient
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError
from sqlalchemy.schema import CreateIndex

from app.core.database import get_db_session
from app.crud import race as crud_race
from app.lib.slugs import DEFAULT_RACE_SLUG, pick_unique_slug, slugify_race_name
from app.main import app
from app.models.race import Race, RaceStatus
from app.models.user import User
from app.schemas.race import RaceCreate, RaceUpdate


def test_slugify_race_name_handles_accents_punctuation_truncation_and_empty():
    assert slugify_race_name("Amsterdam Marathon 2026!") == "amsterdam-marathon-2026"
    assert slugify_race_name("  Café du Mont-Blanc — 50K  ") == "cafe-du-mont-blanc-50k"
    assert slugify_race_name("🏃‍♂️🔥") == DEFAULT_RACE_SLUG
    assert slugify_race_name("   ---   ") == DEFAULT_RACE_SLUG

    truncated = slugify_race_name("a-" * 50, max_length=10)
    assert len(truncated) <= 10
    assert not truncated.endswith("-")


def test_pick_unique_slug_deduplicates_with_numeric_suffix():
    assert pick_unique_slug("city-10k", set()) == "city-10k"
    assert pick_unique_slug("city-10k", {"city-10k"}) == "city-10k-2"
    assert pick_unique_slug("city-10k", {"city-10k", "city-10k-2"}) == "city-10k-3"
    assert pick_unique_slug("city-10k", {"city-10k", "city-10k-3"}) == "city-10k-2"


def test_user_model_defines_case_insensitive_unique_username_index():
    username_indexes = [idx for idx in User.__table__.indexes if idx.name == "ix_users_username_lower"]
    assert len(username_indexes) == 1
    ddl = str(CreateIndex(username_indexes[0]).compile(dialect=postgresql.dialect()))
    assert "UNIQUE INDEX ix_users_username_lower" in ddl
    assert "lower(username)" in ddl.lower()


async def test_create_race_generates_unique_per_user_slug_and_retries_on_conflict(monkeypatch):
    user_uid = uuid.uuid4()
    added_races: list[Race] = []

    class _SlugResult:
        def __init__(self, slugs: list[str]):
            self._slugs = slugs

        def scalars(self):
            return self

        def all(self):
            return self._slugs

    class _ConstraintOrig(Exception):
        constraint_name = "uq_races_user_uid_slug"

    execute_calls = 0

    async def fake_execute(stmt):
        nonlocal execute_calls
        execute_calls += 1
        if execute_calls == 1:
            return _SlugResult(["amsterdam-marathon"])
        return _SlugResult(["amsterdam-marathon", "amsterdam-marathon-2"])

    commit_calls = 0

    async def fake_commit():
        nonlocal commit_calls
        commit_calls += 1
        if commit_calls == 1:
            raise IntegrityError("stmt", {}, _ConstraintOrig("duplicate slug"))

    fake_db = AsyncMock()
    fake_db.execute = fake_execute
    fake_db.add = lambda obj: added_races.append(obj)
    fake_db.commit = fake_commit
    fake_db.rollback = AsyncMock()
    fake_db.refresh = AsyncMock()

    monkeypatch.setattr(crud_race, "get_race", AsyncMock(return_value=None))

    created = await crud_race.create_race(
        fake_db,
        RaceCreate(name="Amsterdam Marathon"),
        user_uid=user_uid,
    )

    assert commit_calls == 2
    assert fake_db.rollback.await_count == 1
    assert created.slug == "amsterdam-marathon-3"
    assert len(added_races) == 2


async def test_update_race_keeps_slug_immutable_on_rename(monkeypatch):
    race_uid = uuid.uuid4()
    owner_uid = uuid.uuid4()
    captured = {}

    class _ReturningResult:
        def scalar_one_or_none(self):
            return race_uid

    async def fake_execute(stmt):
        captured["sql"] = str(stmt.compile(dialect=postgresql.dialect()))
        return _ReturningResult()

    fake_db = AsyncMock()
    fake_db.execute = fake_execute
    fake_db.commit = AsyncMock()

    expected = Race(
        uid=race_uid,
        slug="original-slug",
        name="Completely New Name",
        status=RaceStatus.INACTIVE.value,
        user_uid=owner_uid,
        route=[],
    )
    monkeypatch.setattr(crud_race, "get_race", AsyncMock(return_value=expected))

    updated = await crud_race.update_race(
        fake_db,
        race_uid,
        RaceUpdate(name="Completely New Name"),
    )

    assert updated is expected
    assert "slug" not in captured["sql"].lower()


async def test_get_user_race_endpoint_resolves_case_insensitively_and_returns_404(monkeypatch):
    owner_uid = uuid.uuid4()
    race_uid = uuid.uuid4()
    owner = User(
        uid=owner_uid,
        username="Trail_Runner-1",
        email="trail@example.com",
        hashed_password="x",
        is_active=True,
    )
    race = Race(
        uid=race_uid,
        slug="berlin-marathon",
        name="Berlin Marathon",
        status=RaceStatus.ACTIVE.value,
        user_uid=owner_uid,
        user=owner,
        route=[],
    )

    calls: list[tuple[str, str]] = []

    async def fake_lookup(db, username: str, slug: str):
        calls.append((username, slug))
        if username.strip().lower() == "trail_runner-1" and slug.strip().lower() == "berlin-marathon":
            return race
        return None

    app.dependency_overrides[get_db_session] = lambda: AsyncMock()
    monkeypatch.setattr(crud_race, "get_race_by_username_and_slug", fake_lookup)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        ok_resp = await client.get("/api/user/TRAIL_RUNNER-1/race/Berlin-Marathon")
        missing_resp = await client.get("/api/user/unknown/race/berlin-marathon")

    assert ok_resp.status_code == 200
    body = ok_resp.json()
    assert body["uid"] == str(race_uid)
    assert body["slug"] == "berlin-marathon"
    assert body["username"] == "Trail_Runner-1"
    assert calls == [
        ("TRAIL_RUNNER-1", "Berlin-Marathon"),
        ("unknown", "berlin-marathon"),
    ]

    assert missing_resp.status_code == 404
    assert missing_resp.json()["code"] == "RACE_NOT_FOUND"


async def test_get_race_by_username_and_slug_compiles_case_insensitive_query():
    captured = {}

    class _EmptyResult:
        def scalars(self):
            return self

        def first(self):
            return None

    async def fake_execute(stmt):
        captured["sql"] = str(stmt.compile(dialect=postgresql.dialect()))
        return _EmptyResult()

    fake_db = AsyncMock()
    fake_db.execute = fake_execute

    res = await crud_race.get_race_by_username_and_slug(
        fake_db,
        "Trail_Runner-1",
        "Berlin-Marathon",
    )
    assert res is None
    sql = captured["sql"].lower()
    assert "join users" in sql
    assert "lower(users.username)" in sql
    assert "races.slug" in sql
