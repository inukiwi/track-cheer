import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import jwt
from httpx import ASGITransport, AsyncClient

from app.core.config import settings
from app.core.database import get_db_session
from app.core.security import (
    create_access_token,
    create_refresh_token,
    hash_password,
    hash_token,
)
from app.crud import user as crud_user
from app.lib import auth as auth_lib
from app.main import app
from app.models.refresh_token import RefreshToken
from app.models.user import User


class _ScalarResult:
    def __init__(self, item=None):
        self._item = item

    def scalars(self):
        return self

    def first(self):
        return self._item


def _make_user(is_active: bool = True) -> User:
    return User(
        uid=uuid.uuid4(),
        username="Runner",
        email="runner@example.com",
        hashed_password=hash_password("CorrectPass123!"),
        is_active=is_active,
    )


async def test_register_success_and_normalization(monkeypatch):
    captured = {}

    async def fake_create_user(db, user_data):
        captured["email"] = user_data.email
        captured["username"] = user_data.username
        return User(
            uid=uuid.uuid4(),
            username=user_data.username,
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
                "username": "  Runner One ",
                "email": "  Runner@Example.COM ",
                "password": "StrongPassword123",
            },
        )

    assert resp.status_code == 201
    assert captured["email"] == "runner@example.com"
    assert captured["username"] == "Runner One"
    assert resp.json()["email"] == "runner@example.com"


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


async def test_register_rejects_invalid_inputs():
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

    assert bad_email.status_code == 422
    assert short_pw.status_code == 422
    assert long_pw.status_code == 422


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
        r1 = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {refresh_jwt}"})
        r2 = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {no_type_jwt}"})
        r3 = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {access_jwt}"})

    assert r1.status_code == 401
    assert r2.status_code == 401
    assert r3.status_code == 200
    assert r3.json()["email"] == user.email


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
