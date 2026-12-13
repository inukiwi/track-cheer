import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import jwt
from httpx import ASGITransport, AsyncClient
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError

from app.core.config import settings
from app.core.database import get_db_session
from app.core.security import (
    create_access_token,
    create_refresh_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.crud import user as crud_user
from app.lib import auth as auth_lib
from app.main import app
from app.models.refresh_token import RefreshToken
from app.models.user import User
from app.schemas.user import UserCreate, UserUpdate


class _ScalarResult:
    def __init__(self, item=None):
        self._item = item

    def scalars(self):
        return self

    def first(self):
        return self._item


def _make_user(is_active: bool = True, display_name: str | None = None) -> User:
    return User(
        uid=uuid.uuid4(),
        username="Runner",
        display_name=display_name,
        email="runner@example.com",
        hashed_password=hash_password("CorrectPass123!"),
        is_active=is_active,
    )


async def test_register_success_and_normalization(monkeypatch):
    captured = {}

    async def fake_create_user(db, user_data):
        captured["email"] = user_data.email
        captured["username"] = user_data.username
        captured["display_name"] = user_data.display_name
        return User(
            uid=uuid.uuid4(),
            username=user_data.username,
            display_name=user_data.display_name,
            email=user_data.email,
            hashed_password="hashed",
            is_active=True,
        )

    app.dependency_overrides[get_db_session] = lambda: AsyncMock()
    monkeypatch.setattr(crud_user, "create_user", fake_create_user)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(
            "/api/auth/register",
            json={
                "username": "  Runner_One-1 ",
                "display_name": "  Jane Runner  ",
                "email": "  Runner@Example.COM ",
                "password": "StrongPassword123",
            },
        )
        assert resp.status_code == 201
        assert captured["email"] == "runner@example.com"
        assert captured["username"] == "Runner_One-1"
        assert captured["display_name"] == "Jane Runner"
        assert resp.json()["username"] == "Runner_One-1"
        assert resp.json()["email"] == "runner@example.com"
        assert resp.json()["display_name"] == "Jane Runner"

        omitted_resp = await client.post(
            "/api/auth/register",
            json={
                "username": "Runner-Two",
                "email": "runner2@example.com",
                "password": "StrongPassword123",
            },
        )
        assert omitted_resp.status_code == 201
        assert captured["username"] == "Runner-Two"
        assert captured["display_name"] is None
        assert omitted_resp.json()["display_name"] is None

        blank_resp = await client.post(
            "/api/auth/register",
            json={
                "username": "Runner_Three",
                "display_name": "   ",
                "email": "runner3@example.com",
                "password": "StrongPassword123",
            },
        )
        assert blank_resp.status_code == 201
        assert captured["username"] == "Runner_Three"
        assert captured["display_name"] is None
        assert blank_resp.json()["display_name"] is None


async def test_register_disabled_returns_403(monkeypatch):
    monkeypatch.setattr(settings, "allow_registration", False)
    app.dependency_overrides[get_db_session] = lambda: AsyncMock()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(
            "/api/auth/register",
            json={
                "username": "Runner",
                "email": "runner@example.com",
                "password": "StrongPassword123",
            },
        )
    assert resp.status_code == 403


async def test_register_duplicate_email_returns_409(monkeypatch):
    async def fake_create_user(db, user_data):
        raise crud_user.DuplicateEmailError("exists")

    app.dependency_overrides[get_db_session] = lambda: AsyncMock()
    monkeypatch.setattr(crud_user, "create_user", fake_create_user)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(
            "/api/auth/register",
            json={
                "username": "Runner",
                "email": "runner@example.com",
                "password": "StrongPassword123",
            },
        )
    assert resp.status_code == 409
    assert resp.json()["code"] == "EMAIL_ALREADY_EXISTS"


async def test_register_duplicate_username_returns_409(monkeypatch):
    async def fake_create_user(db, user_data):
        raise crud_user.DuplicateUsernameError("exists")

    app.dependency_overrides[get_db_session] = lambda: AsyncMock()
    monkeypatch.setattr(crud_user, "create_user", fake_create_user)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(
            "/api/auth/register",
            json={
                "username": "Runner",
                "email": "runner@example.com",
                "password": "StrongPassword123",
            },
        )
    assert resp.status_code == 409
    assert resp.json()["code"] == "USERNAME_ALREADY_EXISTS"


async def test_register_rejects_invalid_inputs(monkeypatch):
    monkeypatch.setattr(settings, "rate_limit_auth_requests", 50)
    app.dependency_overrides[get_db_session] = lambda: AsyncMock()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        bad_email = await client.post(
            "/api/auth/register",
            json={"username": "Runner", "email": "not-an-email", "password": "StrongPassword123"},
        )
        short_pw = await client.post(
            "/api/auth/register",
            json={"username": "Runner", "email": "runner@example.com", "password": "short"},
        )
        long_pw = await client.post(
            "/api/auth/register",
            json={"username": "Runner", "email": "runner@example.com", "password": "x" * 129},
        )
        long_display_name = await client.post(
            "/api/auth/register",
            json={
                "username": "Runner",
                "display_name": "x" * 256,
                "email": "runner@example.com",
                "password": "StrongPassword123",
            },
        )
        invalid_usernames = []
        for bad_username in (
            "Runner One",
            "runner.one",
            "runner/one",
            "runner@1",
            "   ",
            "a" * 65,
            "me",
            "ME",
            "  Me  ",
        ):
            invalid_usernames.append(
                await client.post(
                    "/api/auth/register",
                    json={
                        "username": bad_username,
                        "email": "runner@example.com",
                        "password": "StrongPassword123",
                    },
                )
            )

    assert bad_email.status_code == 422
    assert short_pw.status_code == 422
    assert long_pw.status_code == 422
    assert long_display_name.status_code == 422
    assert all(r.status_code == 422 for r in invalid_usernames)


async def test_crud_create_user_maps_username_and_email_integrity_errors(monkeypatch):
    class _ConstraintOrig(Exception):
        def __init__(self, constraint_name: str, msg: str):
            super().__init__(msg)
            self.constraint_name = constraint_name

    fake_db = AsyncMock()
    fake_db.add = lambda obj: None
    fake_db.rollback = AsyncMock()
    monkeypatch.setattr(crud_user, "hash_password_async", AsyncMock(return_value="hashed-pw"))

    fake_db.commit = AsyncMock(
        side_effect=IntegrityError(
            "stmt",
            {},
            _ConstraintOrig("ix_users_username_lower", "duplicate key value"),
        )
    )
    try:
        await crud_user.create_user(
            fake_db,
            UserCreate(
                username="Runner",
                email="runner@example.com",
                password="StrongPassword123",
            ),
        )
        raise AssertionError("Expected DuplicateUsernameError")
    except crud_user.DuplicateUsernameError:
        assert fake_db.rollback.await_count == 1

    fake_db.commit = AsyncMock(
        side_effect=IntegrityError(
            "stmt",
            {},
            _ConstraintOrig("ix_users_email", "duplicate key value"),
        )
    )
    try:
        await crud_user.create_user(
            fake_db,
            UserCreate(
                username="Runner",
                email="runner@example.com",
                password="StrongPassword123",
            ),
        )
        raise AssertionError("Expected DuplicateEmailError")
    except crud_user.DuplicateEmailError:
        assert fake_db.rollback.await_count == 2


async def test_get_user_by_username_queries_lowercase():
    captured = {}

    async def fake_execute(stmt):
        captured["sql"] = str(stmt.compile(dialect=postgresql.dialect()))
        return _ScalarResult(None)

    fake_db = AsyncMock()
    fake_db.execute = fake_execute

    assert await crud_user.get_user_by_username(fake_db, "  Trail_Runner  ") is None
    assert "lower(users.username)" in captured["sql"].lower()


async def test_login_rejects_inactive_user_and_equalizes_missing_user_timing(monkeypatch):
    inactive_user = _make_user(is_active=False)
    fake_db = AsyncMock()
    fake_db.execute = AsyncMock(return_value=_ScalarResult(inactive_user))
    assert await auth_lib.authenticate_user(fake_db, "runner@example.com", "CorrectPass123!") is None

    verify_mock = AsyncMock(return_value=False)
    monkeypatch.setattr(auth_lib, "verify_password_async", verify_mock)
    fake_db.execute = AsyncMock(return_value=_ScalarResult(None))
    assert await auth_lib.authenticate_user(fake_db, "missing@example.com", "anypass") is None
    verify_mock.assert_awaited_once()


async def test_me_rejects_refresh_token_and_missing_token_type(monkeypatch):
    user = _make_user(is_active=True)
    monkeypatch.setattr("app.api.deps.get_user_by_id", AsyncMock(return_value=user))
    app.dependency_overrides[get_db_session] = lambda: AsyncMock()

    refresh_jwt, _ = create_refresh_token({"sub": str(user.uid)})
    no_type_jwt = jwt.encode(
        {"sub": str(user.uid), "exp": datetime.now(UTC) + timedelta(minutes=5)},
        settings.secret_key,
        algorithm=settings.algorithm,
    )
    access_jwt = create_access_token({"sub": str(user.uid)})

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        r1 = await client.get("/api/user/me", headers={"Authorization": f"Bearer {refresh_jwt}"})
        r2 = await client.get("/api/user/me", headers={"Authorization": f"Bearer {no_type_jwt}"})
        r3 = await client.get("/api/user/me", headers={"Authorization": f"Bearer {access_jwt}"})

    assert r1.status_code == 401
    assert r2.status_code == 401
    assert r3.status_code == 200
    assert r3.json()["email"] == user.email
    assert r3.json()["display_name"] is None

    user_with_display = _make_user(is_active=True, display_name="Jane Runner")
    monkeypatch.setattr("app.api.deps.get_user_by_id", AsyncMock(return_value=user_with_display))
    access_jwt_with_display = create_access_token({"sub": str(user_with_display.uid)})
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        r4 = await client.get(
            "/api/user/me",
            headers={"Authorization": f"Bearer {access_jwt_with_display}"},
        )
    assert r4.status_code == 200
    assert r4.json()["display_name"] == "Jane Runner"


async def test_refresh_token_rotation_and_reuse_detection(monkeypatch):
    user = _make_user(is_active=True)
    monkeypatch.setattr(crud_user, "get_user_by_id", AsyncMock(return_value=user))

    raw_token, exp = create_refresh_token({"sub": str(user.uid)})
    stored = RefreshToken(
        id=uuid.uuid4(),
        user_uid=user.uid,
        token_hash=hash_token(raw_token),
        expires_at=exp,
        revoked_at=None,
    )

    fake_db = AsyncMock()
    fake_db.add = lambda obj: None
    fake_db.execute = AsyncMock(return_value=_ScalarResult(stored))

    rotated = await auth_lib.rotate_refresh_token(fake_db, raw_token)
    assert rotated is not None
    assert stored.revoked_at is not None
    assert rotated["refresh_token"] != raw_token

    fake_db.execute = AsyncMock(side_effect=[_ScalarResult(stored), AsyncMock()])
    reused = await auth_lib.rotate_refresh_token(fake_db, raw_token)
    assert reused is None
    assert fake_db.execute.await_count == 2


async def test_logout_endpoint_returns_204(monkeypatch):
    revoke_mock = AsyncMock()
    monkeypatch.setattr(auth_lib, "revoke_refresh_token", revoke_mock)
    app.dependency_overrides[get_db_session] = lambda: AsyncMock()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post("/api/auth/logout", json={"refresh_token": "some-token"})

    assert resp.status_code == 204
    revoke_mock.assert_awaited_once()


async def test_auth_config_returns_allow_registration(monkeypatch):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        monkeypatch.setattr(settings, "allow_registration", True)
        enabled_resp = await client.get("/api/auth/config")

        monkeypatch.setattr(settings, "allow_registration", False)
        disabled_resp = await client.get("/api/auth/config")

    assert enabled_resp.status_code == 200
    assert enabled_resp.json() == {"allow_registration": True}
    assert disabled_resp.status_code == 200
    assert disabled_resp.json() == {"allow_registration": False}


async def test_patch_me_updates_clears_and_validates_display_name(monkeypatch):
    user = _make_user(is_active=True, display_name=None)
    fake_db = AsyncMock()
    fake_db.commit = AsyncMock()
    fake_db.refresh = AsyncMock()
    monkeypatch.setattr("app.api.deps.get_user_by_id", AsyncMock(return_value=user))
    app.dependency_overrides[get_db_session] = lambda: fake_db

    access_jwt = create_access_token({"sub": str(user.uid)})
    headers = {"Authorization": f"Bearer {access_jwt}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        set_resp = await client.patch(
            "/api/user/me",
            headers=headers,
            json={"display_name": "  Jane Runner  "},
        )
        assert set_resp.status_code == 200
        assert set_resp.json()["display_name"] == "Jane Runner"
        assert user.display_name == "Jane Runner"
        assert fake_db.commit.await_count == 1
        assert fake_db.refresh.await_count == 1

        noop_resp = await client.patch("/api/user/me", headers=headers, json={})
        assert noop_resp.status_code == 200
        assert noop_resp.json()["display_name"] == "Jane Runner"
        assert fake_db.commit.await_count == 1

        clear_null_resp = await client.patch(
            "/api/user/me",
            headers=headers,
            json={"display_name": None},
        )
        assert clear_null_resp.status_code == 200
        assert clear_null_resp.json()["display_name"] is None
        assert user.display_name is None
        assert fake_db.commit.await_count == 2
        assert fake_db.refresh.await_count == 2

        user.display_name = "Temp Name"
        clear_blank_resp = await client.patch(
            "/api/user/me",
            headers=headers,
            json={"display_name": "   "},
        )
        assert clear_blank_resp.status_code == 200
        assert clear_blank_resp.json()["display_name"] is None
        assert user.display_name is None
        assert fake_db.commit.await_count == 3

        too_long_resp = await client.patch(
            "/api/user/me",
            headers=headers,
            json={"display_name": "x" * 256},
        )
        assert too_long_resp.status_code == 422

        unauth_resp = await client.patch("/api/user/me", json={"display_name": "Jane"})
        assert unauth_resp.status_code == 401

        bad_token_resp = await client.patch(
            "/api/user/me",
            headers={"Authorization": "Bearer invalid-token"},
            json={"display_name": "Jane"},
        )
        assert bad_token_resp.status_code == 401


async def test_crud_create_user_persists_display_name(monkeypatch):
    added_users: list[User] = []
    fake_db = AsyncMock()
    fake_db.add = lambda obj: added_users.append(obj)
    fake_db.commit = AsyncMock()
    fake_db.refresh = AsyncMock()
    monkeypatch.setattr(crud_user, "hash_password_async", AsyncMock(return_value="hashed-pw"))

    created = await crud_user.create_user(
        fake_db,
        UserCreate(
            username="Runner",
            display_name="  Jane Runner  ",
            email="runner@example.com",
            password="StrongPassword123",
        ),
    )

    assert len(added_users) == 1
    assert added_users[0] is created
    assert created.display_name == "Jane Runner"
    fake_db.commit.assert_awaited_once()
    fake_db.refresh.assert_awaited_once_with(created)


async def test_patch_me_updates_email_with_current_password_and_normalizes(monkeypatch):
    user = _make_user(is_active=True)
    fake_db = AsyncMock()
    fake_db.commit = AsyncMock()
    fake_db.refresh = AsyncMock()
    monkeypatch.setattr("app.api.deps.get_user_by_id", AsyncMock(return_value=user))
    app.dependency_overrides[get_db_session] = lambda: fake_db

    access_jwt = create_access_token({"sub": str(user.uid)})
    headers = {"Authorization": f"Bearer {access_jwt}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        same_email_resp = await client.patch(
            "/api/user/me",
            headers=headers,
            json={"email": "  RUNNER@example.com  "},
        )
        assert same_email_resp.status_code == 200
        assert same_email_resp.json()["email"] == "runner@example.com"
        assert fake_db.commit.await_count == 0

        update_resp = await client.patch(
            "/api/user/me",
            headers=headers,
            json={
                "email": "  New@Example.COM  ",
                "current_password": "CorrectPass123!",
            },
        )
        assert update_resp.status_code == 200
        assert update_resp.json()["email"] == "new@example.com"
        assert user.email == "new@example.com"
        assert fake_db.commit.await_count == 1
        assert fake_db.refresh.await_count == 1


async def test_patch_me_email_validation_and_conflicts(monkeypatch):
    user = _make_user(is_active=True)
    fake_db = AsyncMock()
    fake_db.commit = AsyncMock()
    fake_db.refresh = AsyncMock()
    fake_db.rollback = AsyncMock()
    monkeypatch.setattr("app.api.deps.get_user_by_id", AsyncMock(return_value=user))
    app.dependency_overrides[get_db_session] = lambda: fake_db

    access_jwt = create_access_token({"sub": str(user.uid)})
    headers = {"Authorization": f"Bearer {access_jwt}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        missing_pw = await client.patch(
            "/api/user/me",
            headers=headers,
            json={"email": "new@example.com"},
        )
        assert missing_pw.status_code == 400
        assert missing_pw.json()["code"] == "CURRENT_PASSWORD_REQUIRED"

        wrong_pw = await client.patch(
            "/api/user/me",
            headers=headers,
            json={"email": "new@example.com", "current_password": "WrongPassword!"},
        )
        assert wrong_pw.status_code == 400
        assert wrong_pw.json()["code"] == "INVALID_CURRENT_PASSWORD"
        assert fake_db.commit.await_count == 0

        bad_email = await client.patch(
            "/api/user/me",
            headers=headers,
            json={"email": "not-an-email", "current_password": "CorrectPass123!"},
        )
        assert bad_email.status_code == 422

        null_email = await client.patch(
            "/api/user/me",
            headers=headers,
            json={"email": None, "current_password": "CorrectPass123!"},
        )
        assert null_email.status_code == 422

        with monkeypatch.context() as mp:
            mp.setattr(
                crud_user,
                "update_user",
                AsyncMock(side_effect=crud_user.DuplicateEmailError("exists")),
            )
            conflict_resp = await client.patch(
                "/api/user/me",
                headers=headers,
                json={"email": "taken@example.com", "current_password": "CorrectPass123!"},
            )
            assert conflict_resp.status_code == 409
            assert conflict_resp.json()["code"] == "EMAIL_ALREADY_EXISTS"

    # Also verify crud_user.update_user translates IntegrityError into DuplicateEmailError.
    fake_db.commit = AsyncMock(side_effect=IntegrityError("stmt", {}, Exception("unique")))
    try:
        await crud_user.update_user(
            fake_db,
            user,
            UserUpdate(email="taken@example.com"),
        )
        raise AssertionError("Expected DuplicateEmailError")
    except crud_user.DuplicateEmailError:
        fake_db.rollback.assert_awaited_once()


async def test_put_me_password_changes_password_and_rotates_tokens(monkeypatch):
    user = _make_user(is_active=True)
    added_objects: list[object] = []
    fake_db = AsyncMock()
    fake_db.execute = AsyncMock()
    fake_db.add = lambda obj: added_objects.append(obj)
    fake_db.commit = AsyncMock()
    monkeypatch.setattr("app.api.deps.get_user_by_id", AsyncMock(return_value=user))
    app.dependency_overrides[get_db_session] = lambda: fake_db

    access_jwt = create_access_token({"sub": str(user.uid)})
    headers = {"Authorization": f"Bearer {access_jwt}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.put(
            "/api/user/me/password",
            headers=headers,
            json={
                "current_password": "CorrectPass123!",
                "new_password": "NewStrongPassword456!",
            },
        )

    assert resp.status_code == 200
    body = resp.json()
    assert body["token_type"] == "bearer"
    assert body["access_token"]
    assert body["refresh_token"]
    assert verify_password("NewStrongPassword456!", user.hashed_password)
    assert not verify_password("CorrectPass123!", user.hashed_password)
    fake_db.execute.assert_awaited_once()
    fake_db.commit.assert_awaited_once()
    assert len(added_objects) == 1
    assert isinstance(added_objects[0], RefreshToken)
    assert added_objects[0].user_uid == user.uid
    assert added_objects[0].token_hash == hash_token(body["refresh_token"])


async def test_put_me_password_rejects_invalid_requests(monkeypatch):
    user = _make_user(is_active=True)
    original_hash = user.hashed_password
    fake_db = AsyncMock()
    fake_db.execute = AsyncMock()
    fake_db.commit = AsyncMock()
    monkeypatch.setattr("app.api.deps.get_user_by_id", AsyncMock(return_value=user))
    app.dependency_overrides[get_db_session] = lambda: fake_db

    access_jwt = create_access_token({"sub": str(user.uid)})
    headers = {"Authorization": f"Bearer {access_jwt}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        wrong_pw = await client.put(
            "/api/user/me/password",
            headers=headers,
            json={
                "current_password": "WrongPassword!",
                "new_password": "NewStrongPassword456!",
            },
        )
        assert wrong_pw.status_code == 400
        assert wrong_pw.json()["code"] == "INVALID_CURRENT_PASSWORD"
        assert user.hashed_password == original_hash
        assert fake_db.commit.await_count == 0

        same_pw = await client.put(
            "/api/user/me/password",
            headers=headers,
            json={
                "current_password": "CorrectPass123!",
                "new_password": "CorrectPass123!",
            },
        )
        assert same_pw.status_code == 422

        short_pw = await client.put(
            "/api/user/me/password",
            headers=headers,
            json={
                "current_password": "CorrectPass123!",
                "new_password": "short",
            },
        )
        assert short_pw.status_code == 422

        long_pw = await client.put(
            "/api/user/me/password",
            headers=headers,
            json={
                "current_password": "CorrectPass123!",
                "new_password": "x" * 129,
            },
        )
        assert long_pw.status_code == 422

        unauth = await client.put(
            "/api/user/me/password",
            json={
                "current_password": "CorrectPass123!",
                "new_password": "NewStrongPassword456!",
            },
        )
        assert unauth.status_code == 401

        bad_token = await client.put(
            "/api/user/me/password",
            headers={"Authorization": "Bearer invalid-token"},
            json={
                "current_password": "CorrectPass123!",
                "new_password": "NewStrongPassword456!",
            },
        )
        assert bad_token.status_code == 401
