import smtplib
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import (
    MANAGED_SETTING_KEYS,
    detect_env_overrides,
    settings,
)
from app.core.database import get_db_session
from app.core.secrets import SecretDecryptionError, decrypt_secret, encrypt_secret
from app.core.security import create_access_token, hash_password
from app.crud import user as crud_user
from app.lib import admin as admin_cli
from app.lib import settings_service
from app.main import app
from app.models.app_setting import AppSetting
from app.models.user import User
from app.schemas.user import UserCreate


class _ScalarResult:
    def __init__(self, items=None):
        self._items = items if isinstance(items, list) else ([] if items is None else [items])

    def scalars(self):
        return self

    def all(self):
        return list(self._items)

    def first(self):
        return self._items[0] if self._items else None

    def scalar_one(self):
        return self._items[0]


@pytest.fixture(autouse=True)
def restore_managed_settings():
    snapshot = {key: getattr(settings, key) for key in MANAGED_SETTING_KEYS}
    orig_admin_email = settings.admin_email
    yield
    for key, value in snapshot.items():
        object.__setattr__(settings, key, value)
    object.__setattr__(settings, "admin_email", orig_admin_email)


def _make_user(
    *,
    is_admin: bool = False,
    is_active: bool = True,
    email_verified: bool = True,
    username: str = "runner",
    email: str = "runner@example.com",
) -> User:
    return User(
        uid=uuid.uuid4(),
        username=username,
        display_name=username.title(),
        email=email,
        hashed_password=hash_password("CorrectPass123!"),
        is_active=is_active,
        is_admin=is_admin,
        email_verified=email_verified,
    )


def test_secret_encryption_roundtrip_and_wrong_key_failure():
    assert encrypt_secret("") == ""
    assert decrypt_secret("") == ""

    encrypted = encrypt_secret("my-smtp-secret", secret_key="key-one-" + "x" * 32)
    assert encrypted.startswith("enc:v1:")
    assert "my-smtp-secret" not in encrypted
    assert decrypt_secret(encrypted, secret_key="key-one-" + "x" * 32) == "my-smtp-secret"

    with pytest.raises(SecretDecryptionError):
        decrypt_secret(encrypted, secret_key="key-two-" + "y" * 32)

    with pytest.raises(SecretDecryptionError):
        decrypt_secret("plaintext-not-encrypted")


def test_detect_env_overrides_ignores_blank_values(tmp_path: Path):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(
            [
                "APP_BASE_URL=https://track.example.com",
                "SMTP_HOST=",
                "SMTP_USERNAME=   ",
                "ALLOW_REGISTRATION=false",
            ]
        ),
        encoding="utf-8",
    )

    locked = detect_env_overrides(
        ["app_base_url", "smtp_host", "smtp_username", "allow_registration", "email_enabled"],
        env_files=[env_file],
        environ={"EMAIL_ENABLED": "true", "SMTP_PORT": ""},
    )

    assert locked == frozenset({"app_base_url", "allow_registration", "email_enabled"})


async def test_first_user_becomes_admin_and_admin_email_promotes(monkeypatch):
    monkeypatch.setattr(crud_user, "hash_password_async", AsyncMock(return_value="hashed"))
    monkeypatch.setattr(settings, "admin_email", "boss@example.com")

    db_first = AsyncMock()
    db_first.add = lambda obj: None
    db_first.execute = AsyncMock(return_value=_ScalarResult([]))
    db_first.commit = AsyncMock()
    db_first.refresh = AsyncMock()

    first_user = await crud_user.create_user(
        db_first,
        UserCreate(username="FirstUser", email="first@example.com", password="Password123!"),
    )
    assert first_user.is_admin is True

    db_second = AsyncMock()
    db_second.add = lambda obj: None
    db_second.execute = AsyncMock(return_value=_ScalarResult([uuid.uuid4()]))
    db_second.commit = AsyncMock()
    db_second.refresh = AsyncMock()

    second_user = await crud_user.create_user(
        db_second,
        UserCreate(username="SecondUser", email="second@example.com", password="Password123!"),
    )
    assert second_user.is_admin is False

    promoted_user = await crud_user.create_user(
        db_second,
        UserCreate(username="BossUser", email="boss@example.com", password="Password123!"),
    )
    assert promoted_user.is_admin is True


async def test_startup_load_falls_back_cleanly_when_secret_cannot_decrypt(monkeypatch):
    monkeypatch.setattr(settings_service, "get_env_locked_keys", lambda: frozenset())
    monkeypatch.setattr(settings_service, "get_env_snapshot", lambda: {})

    rows = [
        AppSetting(key="email_enabled", value="true", is_secret=False),
        AppSetting(key="email_from_address", value='"noreply@example.com"', is_secret=False),
        AppSetting(key="smtp_host", value='"smtp.example.com"', is_secret=False),
        AppSetting(key="webpush_enabled", value="true", is_secret=False),
        AppSetting(key="vapid_public_key", value='"BPublicKey"', is_secret=False),
        AppSetting(key="vapid_private_key", value="enc:v1:invalid-token", is_secret=True),
        AppSetting(key="vapid_subject", value='"mailto:ops@example.com"', is_secret=False),
        AppSetting(key="cheer_text_max_length", value="220", is_secret=False),
    ]
    fake_db = AsyncMock()
    fake_db.execute = AsyncMock(return_value=_ScalarResult(rows))

    loaded = await settings_service.load_runtime_settings_from_db(fake_db)
    assert loaded["email_enabled"] is True
    assert loaded["webpush_enabled"] is False
    assert loaded["cheer_text_max_length"] == 220
    assert settings.cheer_text_max_length == 220


async def test_non_admin_is_rejected_from_admin_endpoints(monkeypatch):
    user = _make_user(is_admin=False)
    monkeypatch.setattr("app.api.deps.get_user_by_id", AsyncMock(return_value=user))
    app.dependency_overrides[get_db_session] = lambda: AsyncMock()

    token = create_access_token({"sub": str(user.uid)})
    headers = {"Authorization": f"Bearer {token}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res_settings = await client.get("/api/admin/settings", headers=headers)
        res_users = await client.get("/api/admin/users", headers=headers)

    assert res_settings.status_code == 403
    assert res_settings.json()["code"] == "ADMIN_REQUIRED"
    assert res_users.status_code == 403
    assert res_users.json()["code"] == "ADMIN_REQUIRED"


async def test_admin_settings_get_patch_secrets_env_lock_and_reset(monkeypatch):
    admin_user = _make_user(is_admin=True, email_verified=False, email="admin@example.com")
    monkeypatch.setattr("app.api.deps.get_user_by_id", AsyncMock(return_value=admin_user))

    stored_rows: dict[str, AppSetting] = {
        "smtp_username": AppSetting(
            key="smtp_username",
            value='"mailer"',
            is_secret=False,
        ),
        "smtp_password": AppSetting(
            key="smtp_password",
            value=encrypt_secret("existing-pw"),
            is_secret=True,
        ),
    }

    async def fake_read_db(_db):
        out = {}
        for k, row in stored_rows.items():
            out[k] = decrypt_secret(row.value) if row.is_secret else __import__("json").loads(row.value)
        return out

    async def fake_upsert(_db, values, *, actor_uid):
        for k, v in values.items():
            is_secret = k in {"smtp_password", "vapid_private_key"}
            stored_rows[k] = AppSetting(
                key=k,
                value=encrypt_secret(str(v)) if is_secret else __import__("json").dumps(v),
                is_secret=is_secret,
                updated_by_uid=actor_uid,
                updated_at=datetime.now(UTC),
            )

    fake_db = AsyncMock()
    fake_db.execute = AsyncMock(return_value=_ScalarResult([2]))
    fake_db.commit = AsyncMock()
    app.dependency_overrides[get_db_session] = lambda: fake_db

    monkeypatch.setattr(settings_service, "get_env_locked_keys", lambda: frozenset({"app_base_url"}))
    monkeypatch.setattr(
        settings_service,
        "get_env_snapshot",
        lambda: {"app_base_url": "https://locked.example.com"},
    )
    monkeypatch.setattr(settings_service, "_read_db_setting_values", fake_read_db)
    monkeypatch.setattr(settings_service, "_upsert_db_settings", fake_upsert)
    monkeypatch.setattr(settings_service, "_count_push_subscriptions", AsyncMock(return_value=2))

    token = create_access_token({"sub": str(admin_user.uid)})
    headers = {"Authorization": f"Bearer {token}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        get_res = await client.get("/api/admin/settings", headers=headers)
        assert get_res.status_code == 200
        body = get_res.json()
        assert body["general"]["app_base_url"] == "https://locked.example.com"
        assert body["email"]["smtp_password_set"] is True
        assert "smtp_password" not in body["email"]
        assert body["env_overrides"] == ["app_base_url"]
        assert body["push_subscription_count"] == 2

        # Env-locked field rejected with 409
        locked_res = await client.patch(
            "/api/admin/settings",
            headers=headers,
            json={"app_base_url": "https://other.example.com"},
        )
        assert locked_res.status_code == 409
        assert locked_res.json()["code"] == "SETTING_LOCKED_BY_ENV"

        # Invalid cross-field validation -> 422
        invalid_res = await client.patch(
            "/api/admin/settings",
            headers=headers,
            json={"email_enabled": True, "smtp_host": ""},
        )
        assert invalid_res.status_code == 422
        assert invalid_res.json()["code"] == "INVALID_SETTINGS"

        # Valid update enables email, keeps existing smtp_password, updates cheer limit,
        # and auto-verifies the unverified admin so they are not locked out.
        patch_res = await client.patch(
            "/api/admin/settings",
            headers=headers,
            json={
                "email_enabled": True,
                "email_from_address": "NoReply@Example.COM",
                "smtp_host": "smtp.example.com",
                "smtp_username": "mailer",
                "cheer_text_max_length": 180,
            },
        )
        assert patch_res.status_code == 200
        patched = patch_res.json()
        assert patched["email"]["email_enabled"] is True
        assert patched["email"]["email_from_address"] == "noreply@example.com"
        assert patched["email"]["smtp_password_set"] is True
        assert patched["limits"]["cheer_text_max_length"] == 180
        assert settings.cheer_text_max_length == 180
        assert admin_user.email_verified is True

        # Clear password explicitly
        clear_res = await client.patch(
            "/api/admin/settings",
            headers=headers,
            json={"clear_smtp_password": True},
        )
        assert clear_res.status_code == 200
        assert clear_res.json()["email"]["smtp_password_set"] is False
        assert settings.smtp_password == ""

        # Reset limits section removes stored keys from DB
        async def fake_execute_delete(_stmt):
            stored_rows.pop("cheer_text_max_length", None)
            return _ScalarResult([])

        fake_db.execute = fake_execute_delete
        reset_res = await client.post("/api/admin/settings/limits/reset", headers=headers)
        assert reset_res.status_code == 200
        assert reset_res.json()["limits"]["cheer_text_max_length"] == 140
        assert settings.cheer_text_max_length == 140


async def test_send_test_email_uses_draft_values_and_respects_env_lock(monkeypatch):
    admin_user = _make_user(is_admin=True, email="admin@example.com")
    monkeypatch.setattr("app.api.deps.get_user_by_id", AsyncMock(return_value=admin_user))
    app.dependency_overrides[get_db_session] = lambda: AsyncMock()

    monkeypatch.setattr(settings, "email_enabled", False)
    monkeypatch.setattr(settings, "smtp_host", "env-smtp.example.com")
    monkeypatch.setattr(settings_service, "get_env_locked_keys", lambda: frozenset({"smtp_host"}))
    monkeypatch.setattr("app.api.admin.get_env_locked_keys", lambda: frozenset({"smtp_host"}))

    sent_calls = []

    class FakeSMTP:
        def __init__(self, host, port, timeout=None):
            sent_calls.append(("init", host, port))

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def ehlo(self):
            return None

        def starttls(self, context=None):
            return None

        def login(self, username, password):
            sent_calls.append(("login", username, password))

        def send_message(self, message):
            sent_calls.append(("send", message["From"], message["To"], message["Subject"]))

    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)

    token = create_access_token({"sub": str(admin_user.uid)})
    headers = {"Authorization": f"Bearer {token}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/api/admin/settings/email/test",
            headers=headers,
            json={
                "to_email": "test@example.com",
                "email_from_address": "sender@example.com",
                "email_from_name": "Track & Cheer Test",
                "smtp_host": "ignored-draft-host.example.com",
                "smtp_port": 587,
                "smtp_security": "starttls",
                "smtp_username": "mailer",
                "smtp_password": "draft-password",
            },
        )

    assert res.status_code == 200
    assert "test@example.com" in res.json()["detail"]
    assert sent_calls[0] == ("init", "env-smtp.example.com", 587)
    assert sent_calls[1] == ("login", "mailer", "draft-password")
    assert sent_calls[2][1] == "Track & Cheer Test <sender@example.com>"
    assert sent_calls[2][2] == "test@example.com"


async def test_generate_vapid_keys_rotates_and_clears_subscriptions(monkeypatch):
    admin_user = _make_user(is_admin=True)
    monkeypatch.setattr("app.api.deps.get_user_by_id", AsyncMock(return_value=admin_user))

    stored = {}

    async def fake_upsert(_db, values, *, actor_uid):
        stored.update(values)

    fake_db = AsyncMock()
    fake_db.execute = AsyncMock(return_value=_ScalarResult([uuid.uuid4(), uuid.uuid4(), uuid.uuid4()]))
    fake_db.commit = AsyncMock()
    app.dependency_overrides[get_db_session] = lambda: fake_db

    monkeypatch.setattr(settings_service, "get_env_locked_keys", lambda: frozenset())
    monkeypatch.setattr(settings_service, "get_env_snapshot", lambda: {})
    monkeypatch.setattr(settings_service, "_read_db_setting_values", AsyncMock(return_value={}))
    monkeypatch.setattr(settings_service, "_upsert_db_settings", fake_upsert)

    token = create_access_token({"sub": str(admin_user.uid)})
    headers = {"Authorization": f"Bearer {token}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post("/api/admin/settings/webpush/generate-vapid", headers=headers)

    assert res.status_code == 200
    body = res.json()
    assert body["cleared_subscriptions"] == 3
    assert body["vapid_private_key_set"] is True
    assert len(body["vapid_public_key"]) > 20
    assert settings.vapid_public_key == body["vapid_public_key"]
    assert settings.vapid_private_key == stored["vapid_private_key"]
    assert body["settings"]["push_subscription_count"] == 0

    # When env-locked, returns 409
    monkeypatch.setattr(
        settings_service,
        "get_env_locked_keys",
        lambda: frozenset({"vapid_private_key"}),
    )
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        locked_res = await client.post(
            "/api/admin/settings/webpush/generate-vapid",
            headers=headers,
        )
    assert locked_res.status_code == 409
    assert locked_res.json()["code"] == "SETTING_LOCKED_BY_ENV"


async def test_admin_users_list_update_and_safeguards(monkeypatch):
    current_admin = _make_user(is_admin=True, username="admin1", email="admin1@example.com")
    other_user = _make_user(
        is_admin=False,
        is_active=True,
        email_verified=False,
        username="runner2",
        email="runner2@example.com",
    )

    monkeypatch.setattr("app.api.deps.get_user_by_id", AsyncMock(return_value=current_admin))
    fake_db = AsyncMock()
    app.dependency_overrides[get_db_session] = lambda: fake_db

    users_by_uid = {current_admin.uid: current_admin, other_user.uid: other_user}
    monkeypatch.setattr(
        crud_user,
        "list_users_for_admin",
        AsyncMock(return_value=[current_admin, other_user]),
    )
    monkeypatch.setattr(
        crud_user,
        "get_user_by_id",
        AsyncMock(side_effect=lambda _db, uid: users_by_uid.get(uid)),
    )
    monkeypatch.setattr(crud_user, "count_active_admins", AsyncMock(return_value=1))
    revoke_mock = AsyncMock()
    monkeypatch.setattr(crud_user, "revoke_all_user_refresh_tokens", revoke_mock)

    token = create_access_token({"sub": str(current_admin.uid)})
    headers = {"Authorization": f"Bearer {token}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        list_res = await client.get("/api/admin/users?search=runner", headers=headers)
        assert list_res.status_code == 200
        assert len(list_res.json()["users"]) == 2

        # Self-demotion blocked
        demote_self = await client.patch(
            f"/api/admin/users/{current_admin.uid}",
            headers=headers,
            json={"is_admin": False},
        )
        assert demote_self.status_code == 400
        assert demote_self.json()["code"] == "CANNOT_DEMOTE_SELF"

        # Self-deactivation blocked
        deactivate_self = await client.patch(
            f"/api/admin/users/{current_admin.uid}",
            headers=headers,
            json={"is_active": False},
        )
        assert deactivate_self.status_code == 400
        assert deactivate_self.json()["code"] == "CANNOT_DEACTIVATE_SELF"

        # Promote + verify + deactivate other user
        update_other = await client.patch(
            f"/api/admin/users/{other_user.uid}",
            headers=headers,
            json={"is_admin": True, "email_verified": True, "is_active": False},
        )
        assert update_other.status_code == 200
        updated = update_other.json()
        assert updated["is_admin"] is True
        assert updated["email_verified"] is True
        assert updated["is_active"] is False
        revoke_mock.assert_awaited_once_with(fake_db, other_user.uid)

        # Last active admin protection when demoting another active admin while count == 1
        second_admin = _make_user(is_admin=True, is_active=True, username="sole", email="s@x.com")
        users_by_uid[second_admin.uid] = second_admin
        last_admin_res = await client.patch(
            f"/api/admin/users/{second_admin.uid}",
            headers=headers,
            json={"is_admin": False},
        )
        assert last_admin_res.status_code == 400
        assert last_admin_res.json()["code"] == "LAST_ADMIN_REQUIRED"


async def test_admin_cli_promote_and_demote(monkeypatch):
    user = _make_user(is_admin=False, username="cli_user", email="cli@example.com")
    fake_db = AsyncMock()

    @asynccontextmanager
    async def fake_session_local():
        yield fake_db

    monkeypatch.setattr(admin_cli, "AsyncSessionLocal", fake_session_local)
    monkeypatch.setattr(admin_cli, "dispose_engine", AsyncMock())
    monkeypatch.setattr(crud_user, "get_user_by_email", AsyncMock(return_value=user))
    monkeypatch.setattr(crud_user, "count_active_admins", AsyncMock(return_value=1))

    ns_promote = admin_cli._build_parser().parse_args(["promote", "cli@example.com"])
    rc_promote = await admin_cli._run_command(ns_promote)
    assert rc_promote == 0
    assert user.is_admin is True

    ns_demote = admin_cli._build_parser().parse_args(["demote", "cli@example.com"])
    rc_demote = await admin_cli._run_command(ns_demote)
    assert rc_demote == 1
    assert user.is_admin is True
