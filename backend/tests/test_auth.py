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
from app.lib import email as email_lib
from app.main import app
from app.models.refresh_token import RefreshToken
from app.models.user import User
from app.models.user_action_token import UserActionToken, UserActionTokenPurpose
from app.schemas.user import UserCreate, UserUpdate


class _ScalarResult:
    def __init__(self, item=None):
        self._item = item

    def scalars(self):
        return self

    def first(self):
        return self._item


def _make_user(
    is_active: bool = True,
    display_name: str | None = None,
    email_verified: bool = True,
    pending_email: str | None = None,
) -> User:
    return User(
        uid=uuid.uuid4(),
        username="Runner",
        display_name=display_name,
        email="runner@example.com",
        hashed_password=hash_password("CorrectPass123!"),
        is_active=is_active,
        email_verified=email_verified,
        pending_email=pending_email,
    )


async def test_register_success_and_normalization(monkeypatch):
    captured = {}

    async def fake_create_user(db, user_data, *, email_verified=True):
        captured["email"] = user_data.email
        captured["username"] = user_data.username
        captured["display_name"] = user_data.display_name
        captured["email_verified"] = email_verified
        return User(
            uid=uuid.uuid4(),
            username=user_data.username,
            display_name=user_data.display_name,
            email=user_data.email,
            hashed_password="hashed",
            is_active=True,
            email_verified=email_verified,
            pending_email=None,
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
    fake_db.execute = AsyncMock(return_value=_ScalarResult(None))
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


async def test_app_config_returns_capabilities(monkeypatch):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        monkeypatch.setattr(settings, "allow_registration", True)
        monkeypatch.setattr(settings, "email_enabled", False)
        monkeypatch.setattr(settings, "webpush_enabled", False)
        monkeypatch.setattr(settings, "vapid_public_key", "")
        monkeypatch.setattr(settings, "prerace_notification_minutes", 15)
        monkeypatch.setattr(settings, "practice_session_retention_hours", 24)
        monkeypatch.setattr(settings, "cheer_text_max_length", 140)
        monkeypatch.setattr(settings, "cheer_audio_max_duration_seconds", 30.0)
        monkeypatch.setattr(settings, "cheer_audio_max_file_size_bytes", 500 * 1024)
        monkeypatch.setattr(settings, "gpx_max_file_size_bytes", 10 * 1024 * 1024)
        monkeypatch.setattr(settings, "gpx_max_points", 100_000)
        enabled_resp = await client.get("/api/config")

        monkeypatch.setattr(settings, "allow_registration", False)
        monkeypatch.setattr(settings, "email_enabled", True)
        monkeypatch.setattr(settings, "webpush_enabled", True)
        monkeypatch.setattr(settings, "vapid_public_key", "BTestPublicKey")
        monkeypatch.setattr(settings, "prerace_notification_minutes", 30)
        monkeypatch.setattr(settings, "practice_session_retention_hours", 48)
        monkeypatch.setattr(settings, "cheer_text_max_length", 200)
        monkeypatch.setattr(settings, "cheer_audio_max_duration_seconds", 45.0)
        monkeypatch.setattr(settings, "cheer_audio_max_file_size_bytes", 1024 * 1024)
        monkeypatch.setattr(settings, "gpx_max_file_size_bytes", 20 * 1024 * 1024)
        monkeypatch.setattr(settings, "gpx_max_points", 200_000)
        disabled_resp = await client.get("/api/config")

    assert enabled_resp.status_code == 200
    assert enabled_resp.json() == {
        "allow_registration": True,
        "email_enabled": False,
        "require_email_verification": False,
        "webpush_enabled": False,
        "vapid_public_key": None,
        "prerace_notification_minutes": 15,
        "practice_retention_hours": 24,
        "cheer_text_max_length": 140,
        "cheer_audio_max_duration_seconds": 30.0,
        "cheer_audio_max_file_size_bytes": 512000,
        "gpx_max_file_size_bytes": 10485760,
        "gpx_max_points": 100000,
    }
    assert disabled_resp.status_code == 200
    assert disabled_resp.json() == {
        "allow_registration": False,
        "email_enabled": True,
        "require_email_verification": True,
        "webpush_enabled": True,
        "vapid_public_key": "BTestPublicKey",
        "prerace_notification_minutes": 30,
        "practice_retention_hours": 48,
        "cheer_text_max_length": 200,
        "cheer_audio_max_duration_seconds": 45.0,
        "cheer_audio_max_file_size_bytes": 1048576,
        "gpx_max_file_size_bytes": 20971520,
        "gpx_max_points": 200000,
    }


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
    fake_db.execute = AsyncMock(return_value=_ScalarResult(None))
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


async def test_register_with_email_enabled_sends_verification_and_cleans_up_on_failure(monkeypatch):
    monkeypatch.setattr(settings, "email_enabled", True)
    created_uid = uuid.uuid4()

    async def fake_create_user(db, user_data, *, email_verified=True):
        return User(
            uid=created_uid,
            username=user_data.username,
            display_name=user_data.display_name,
            email=user_data.email,
            hashed_password="hashed",
            is_active=True,
            email_verified=email_verified,
            pending_email=None,
        )

    issue_mock = AsyncMock(return_value="raw-verify-token")
    send_mock = AsyncMock()
    delete_mock = AsyncMock()
    monkeypatch.setattr(crud_user, "create_user", fake_create_user)
    monkeypatch.setattr(crud_user, "delete_unverified_user", delete_mock)
    monkeypatch.setattr(auth_lib, "issue_action_token", issue_mock)
    monkeypatch.setattr(email_lib, "send_verification_email", send_mock)
    app.dependency_overrides[get_db_session] = lambda: AsyncMock()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        ok_resp = await client.post(
            "/api/auth/register",
            json={
                "username": "Runner",
                "display_name": "Jane",
                "email": "runner@example.com",
                "password": "StrongPassword123",
            },
        )
        assert ok_resp.status_code == 201
        assert ok_resp.json()["email_verified"] is False
        send_mock.assert_awaited_once_with(
            to_email="runner@example.com",
            recipient_name="Jane",
            token="raw-verify-token",
        )
        delete_mock.assert_not_awaited()

        monkeypatch.setattr(
            email_lib,
            "send_verification_email",
            AsyncMock(side_effect=email_lib.EmailDeliveryError("smtp down")),
        )
        fail_resp = await client.post(
            "/api/auth/register",
            json={
                "username": "Runner2",
                "email": "runner2@example.com",
                "password": "StrongPassword123",
            },
        )
        assert fail_resp.status_code == 503
        assert fail_resp.json()["code"] == "EMAIL_DELIVERY_FAILED"
        delete_mock.assert_awaited_once()


async def test_login_requires_verified_email_only_after_password_check(monkeypatch):
    monkeypatch.setattr(settings, "email_enabled", True)
    unverified_user = _make_user(is_active=True, email_verified=False)
    verified_user = _make_user(is_active=True, email_verified=True)

    fake_db = AsyncMock()
    fake_db.add = lambda obj: None
    fake_db.commit = AsyncMock()
    app.dependency_overrides[get_db_session] = lambda: fake_db

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        fake_db.execute = AsyncMock(return_value=_ScalarResult(unverified_user))
        wrong_pw = await client.post(
            "/api/auth/login",
            json={"email": "runner@example.com", "password": "WrongPassword!"},
        )
        assert wrong_pw.status_code == 401
        assert wrong_pw.json()["code"] == "INVALID_LOGIN"

        right_pw_unverified = await client.post(
            "/api/auth/login",
            json={"email": "runner@example.com", "password": "CorrectPass123!"},
        )
        assert right_pw_unverified.status_code == 403
        assert right_pw_unverified.json()["code"] == "EMAIL_NOT_VERIFIED"

        fake_db.execute = AsyncMock(return_value=_ScalarResult(verified_user))
        right_pw_verified = await client.post(
            "/api/auth/login",
            json={"email": "runner@example.com", "password": "CorrectPass123!"},
        )
        assert right_pw_verified.status_code == 200
        assert right_pw_verified.json()["access_token"]


async def test_unverified_user_rejected_by_get_current_user_and_refresh_when_email_enabled(
    monkeypatch,
):
    monkeypatch.setattr(settings, "email_enabled", True)
    unverified = _make_user(is_active=True, email_verified=False)
    monkeypatch.setattr("app.api.deps.get_user_by_id", AsyncMock(return_value=unverified))
    monkeypatch.setattr(crud_user, "get_user_by_id", AsyncMock(return_value=unverified))
    app.dependency_overrides[get_db_session] = lambda: AsyncMock()

    access_jwt = create_access_token({"sub": str(unverified.uid)})
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        me_resp = await client.get("/api/user/me", headers={"Authorization": f"Bearer {access_jwt}"})
    assert me_resp.status_code == 401

    raw_refresh, exp = create_refresh_token({"sub": str(unverified.uid)})
    stored = RefreshToken(
        id=uuid.uuid4(),
        user_uid=unverified.uid,
        token_hash=hash_token(raw_refresh),
        expires_at=exp,
        revoked_at=None,
    )
    fake_db = AsyncMock()
    fake_db.execute = AsyncMock(return_value=_ScalarResult(stored))
    assert await auth_lib.rotate_refresh_token(fake_db, raw_refresh) is None
    assert stored.revoked_at is not None


async def test_verify_email_for_registration_and_email_change_and_edge_cases(monkeypatch):
    user = _make_user(is_active=True, email_verified=False)
    now = datetime.now(UTC)

    verify_token = UserActionToken(
        id=uuid.uuid4(),
        user_uid=user.uid,
        purpose=UserActionTokenPurpose.EMAIL_VERIFICATION.value,
        target_email=user.email,
        token_hash=hash_token("verify-tok"),
        expires_at=now + timedelta(hours=1),
        created_at=now,
        used_at=None,
    )

    fake_db = AsyncMock()
    fake_db.commit = AsyncMock()
    fake_db.rollback = AsyncMock()
    monkeypatch.setattr(crud_user, "get_user_by_id", AsyncMock(return_value=user))
    monkeypatch.setattr(crud_user, "get_user_by_email", AsyncMock(return_value=None))
    app.dependency_overrides[get_db_session] = lambda: fake_db

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        fake_db.execute = AsyncMock(side_effect=[_ScalarResult(verify_token), AsyncMock()])
        ok_verify = await client.post("/api/auth/verify-email", json={"token": "verify-tok"})
        assert ok_verify.status_code == 200
        assert ok_verify.json()["purpose"] == "email_verification"
        assert user.email_verified is True
        assert verify_token.used_at is not None

        # Replay of already-used token rejected
        fake_db.execute = AsyncMock(return_value=_ScalarResult(verify_token))
        replay = await client.post("/api/auth/verify-email", json={"token": "verify-tok"})
        assert replay.status_code == 400
        assert replay.json()["code"] == "INVALID_VERIFICATION_TOKEN"

        # Expired token rejected
        expired_token = UserActionToken(
            id=uuid.uuid4(),
            user_uid=user.uid,
            purpose=UserActionTokenPurpose.EMAIL_VERIFICATION.value,
            target_email=user.email,
            token_hash=hash_token("expired-tok"),
            expires_at=now - timedelta(minutes=1),
            created_at=now - timedelta(hours=2),
            used_at=None,
        )
        fake_db.execute = AsyncMock(return_value=_ScalarResult(expired_token))
        expired = await client.post("/api/auth/verify-email", json={"token": "expired-tok"})
        assert expired.status_code == 400
        assert expired.json()["code"] == "INVALID_VERIFICATION_TOKEN"

        # Email change verification succeeds
        user.pending_email = "new@example.com"
        change_token = UserActionToken(
            id=uuid.uuid4(),
            user_uid=user.uid,
            purpose=UserActionTokenPurpose.EMAIL_CHANGE.value,
            target_email="new@example.com",
            token_hash=hash_token("change-tok"),
            expires_at=now + timedelta(hours=1),
            created_at=now,
            used_at=None,
        )
        fake_db.execute = AsyncMock(side_effect=[_ScalarResult(change_token), AsyncMock()])
        ok_change = await client.post("/api/auth/verify-email", json={"token": "change-tok"})
        assert ok_change.status_code == 200
        assert ok_change.json()["purpose"] == "email_change"
        assert ok_change.json()["email"] == "new@example.com"
        assert user.email == "new@example.com"
        assert user.pending_email is None

        # Email conflict on email change returns 409
        other_user = _make_user(is_active=True, email_verified=True)
        other_user.email = "taken@example.com"
        user.pending_email = "taken@example.com"
        conflict_token = UserActionToken(
            id=uuid.uuid4(),
            user_uid=user.uid,
            purpose=UserActionTokenPurpose.EMAIL_CHANGE.value,
            target_email="taken@example.com",
            token_hash=hash_token("conflict-tok"),
            expires_at=now + timedelta(hours=1),
            created_at=now,
            used_at=None,
        )
        monkeypatch.setattr(crud_user, "get_user_by_email", AsyncMock(return_value=other_user))
        fake_db.execute = AsyncMock(return_value=_ScalarResult(conflict_token))
        conflict_resp = await client.post("/api/auth/verify-email", json={"token": "conflict-tok"})
        assert conflict_resp.status_code == 409
        assert conflict_resp.json()["code"] == "EMAIL_ALREADY_EXISTS"


async def test_resend_verification_anti_enumeration_and_cooldown(monkeypatch):
    app.dependency_overrides[get_db_session] = lambda: AsyncMock()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        monkeypatch.setattr(settings, "email_enabled", False)
        disabled = await client.post(
            "/api/auth/resend-verification",
            json={"email": "runner@example.com"},
        )
        assert disabled.status_code == 400
        assert disabled.json()["code"] == "EMAIL_DISABLED"

        monkeypatch.setattr(settings, "email_enabled", True)
        unverified = _make_user(is_active=True, email_verified=False)
        send_mock = AsyncMock()
        monkeypatch.setattr(email_lib, "send_verification_email", send_mock)

        # Unknown user still gets 200 without sending email
        monkeypatch.setattr(crud_user, "get_user_by_email", AsyncMock(return_value=None))
        unknown_resp = await client.post(
            "/api/auth/resend-verification",
            json={"email": "missing@example.com"},
        )
        assert unknown_resp.status_code == 200
        send_mock.assert_not_awaited()

        # Unverified user: first call sends, second call within cooldown suppressed
        monkeypatch.setattr(crud_user, "get_user_by_email", AsyncMock(return_value=unverified))
        monkeypatch.setattr(
            auth_lib,
            "issue_action_token",
            AsyncMock(side_effect=["tok-1", None]),
        )
        r1 = await client.post(
            "/api/auth/resend-verification",
            json={"email": "runner@example.com"},
        )
        r2 = await client.post(
            "/api/auth/resend-verification",
            json={"email": "runner@example.com"},
        )
        assert r1.status_code == 200
        assert r2.status_code == 200
        assert r1.json() == r2.json()
        send_mock.assert_awaited_once()


async def test_patch_me_pending_email_resend_and_cancel_when_email_enabled(monkeypatch):
    monkeypatch.setattr(settings, "email_enabled", True)
    user = _make_user(is_active=True, email_verified=True)
    fake_db = AsyncMock()
    fake_db.add = lambda obj: None
    fake_db.execute = AsyncMock()
    fake_db.commit = AsyncMock()
    fake_db.refresh = AsyncMock()

    monkeypatch.setattr("app.api.deps.get_user_by_id", AsyncMock(return_value=user))
    monkeypatch.setattr(crud_user, "get_user_by_email", AsyncMock(return_value=None))
    app.dependency_overrides[get_db_session] = lambda: fake_db

    access_jwt = create_access_token({"sub": str(user.uid)})
    headers = {"Authorization": f"Bearer {access_jwt}"}

    send_change_mock = AsyncMock()
    monkeypatch.setattr(email_lib, "send_email_change_verification_email", send_change_mock)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.patch(
            "/api/user/me",
            headers=headers,
            json={
                "email": "  New@Example.COM  ",
                "current_password": "CorrectPass123!",
            },
        )
        assert resp.status_code == 200
        assert resp.json()["email"] == "runner@example.com"
        assert resp.json()["pending_email"] == "new@example.com"
        assert user.pending_email == "new@example.com"
        send_change_mock.assert_awaited_once()

        # Resend cooldown 429 vs success
        monkeypatch.setattr(auth_lib, "resend_email_change", AsyncMock(return_value="resend-tok"))
        resend_ok = await client.post("/api/user/me/resend-email-change", headers=headers)
        assert resend_ok.status_code == 200

        monkeypatch.setattr(auth_lib, "resend_email_change", AsyncMock(return_value=None))
        resend_cooldown = await client.post("/api/user/me/resend-email-change", headers=headers)
        assert resend_cooldown.status_code == 429

        # Cancel pending email
        cancel_resp = await client.delete("/api/user/me/pending-email", headers=headers)
        assert cancel_resp.status_code == 200
        assert cancel_resp.json()["pending_email"] is None
        assert user.pending_email is None

        # SMTP failure reverts pending_email
        user.pending_email = "old-pending@example.com"
        monkeypatch.setattr(
            email_lib,
            "send_email_change_verification_email",
            AsyncMock(side_effect=email_lib.EmailDeliveryError("smtp down")),
        )
        fail_resp = await client.patch(
            "/api/user/me",
            headers=headers,
            json={
                "email": "broken@example.com",
                "current_password": "CorrectPass123!",
            },
        )
        assert fail_resp.status_code == 503
        assert fail_resp.json()["code"] == "EMAIL_DELIVERY_FAILED"
        assert user.pending_email == "old-pending@example.com"


async def test_forgot_password_and_reset_password_flow(monkeypatch):
    user = _make_user(is_active=True, email_verified=False)
    now = datetime.now(UTC)
    fake_db = AsyncMock()
    fake_db.commit = AsyncMock()
    app.dependency_overrides[get_db_session] = lambda: fake_db

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        monkeypatch.setattr(settings, "email_enabled", False)
        disabled = await client.post(
            "/api/auth/forgot-password",
            json={"email": "runner@example.com"},
        )
        assert disabled.status_code == 400
        assert disabled.json()["code"] == "EMAIL_DISABLED"

        monkeypatch.setattr(settings, "email_enabled", True)
        send_reset_mock = AsyncMock()
        monkeypatch.setattr(email_lib, "send_password_reset_email", send_reset_mock)
        monkeypatch.setattr(crud_user, "get_user_by_email", AsyncMock(return_value=user))
        monkeypatch.setattr(
            auth_lib,
            "issue_action_token",
            AsyncMock(side_effect=["reset-tok", None]),
        )

        f1 = await client.post("/api/auth/forgot-password", json={"email": "runner@example.com"})
        f2 = await client.post("/api/auth/forgot-password", json={"email": "runner@example.com"})
        assert f1.status_code == 200
        assert f2.status_code == 200
        send_reset_mock.assert_awaited_once()

        # Reset password consumes token, verifies matching email, updates hash, revokes refresh tokens
        reset_token = UserActionToken(
            id=uuid.uuid4(),
            user_uid=user.uid,
            purpose=UserActionTokenPurpose.PASSWORD_RESET.value,
            target_email=user.email,
            token_hash=hash_token("reset-tok"),
            expires_at=now + timedelta(minutes=30),
            created_at=now,
            used_at=None,
        )
        monkeypatch.setattr(crud_user, "get_user_by_id", AsyncMock(return_value=user))
        fake_db.execute = AsyncMock(
            side_effect=[_ScalarResult(reset_token), AsyncMock(), AsyncMock()]
        )
        reset_resp = await client.post(
            "/api/auth/reset-password",
            json={"token": "reset-tok", "new_password": "BrandNewPassword789!"},
        )
        assert reset_resp.status_code == 200
        assert verify_password("BrandNewPassword789!", user.hashed_password)
        assert user.email_verified is True
        assert reset_token.used_at is not None
        assert fake_db.execute.await_count == 3

        # Replaying used reset token rejected
        fake_db.execute = AsyncMock(return_value=_ScalarResult(reset_token))
        replay_resp = await client.post(
            "/api/auth/reset-password",
            json={"token": "reset-tok", "new_password": "AnotherPassword999!"},
        )
        assert replay_resp.status_code == 400
        assert replay_resp.json()["code"] == "INVALID_RESET_TOKEN"

        # Wrong-purpose token rejected by reset-password
        fake_db.execute = AsyncMock(return_value=_ScalarResult(None))
        wrong_purpose = await client.post(
            "/api/auth/reset-password",
            json={"token": "verify-only-tok", "new_password": "AnotherPassword999!"},
        )
        assert wrong_purpose.status_code == 400
        assert wrong_purpose.json()["code"] == "INVALID_RESET_TOKEN"


async def test_delete_expired_action_tokens():
    class _RowCountResult:
        def __init__(self, count: int):
            self.rowcount = count

    fake_db = AsyncMock()
    fake_db.execute = AsyncMock(return_value=_RowCountResult(4))
    fake_db.commit = AsyncMock()

    deleted = await auth_lib.delete_expired_action_tokens(fake_db, retention_days=7)
    assert deleted == 4
    fake_db.execute.assert_awaited_once()
    fake_db.commit.assert_awaited_once()
