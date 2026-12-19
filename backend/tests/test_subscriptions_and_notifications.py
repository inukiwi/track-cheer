import base64
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError
from pywebpush import WebPushException

from app.api import race as race_api
from app.api.deps import get_current_user, get_optional_current_user
from app.core.config import Settings, settings
from app.core.database import get_db_session
from app.crud import race as crud_race
from app.crud import user as crud_user
from app.crud.race import TelemetryIngestResult
from app.lib import email as email_lib
from app.lib import maintenance as maintenance_lib
from app.lib import notifications as notifications_lib
from app.lib import webpush as webpush_lib
from app.main import app
from app.models.race import Race, RaceSessionType, RaceStatus
from app.models.subscription import PushSubscription, UserSubscription
from app.models.user import User
from app.schemas.race import RaceUpdate


def _base_settings_kwargs(**overrides):
    data = {
        "postgres_user": "tc_user",
        "postgres_password": "secret",
        "postgres_db": "track_cheer",
        "secret_key": "a" * 32,
        "debug": False,
        "enable_docs": None,
        "_env_file": None,
    }
    data.update(overrides)
    return data


def _make_user(
    *,
    uid: uuid.UUID | None = None,
    username: str = "runner1",
    display_name: str | None = "Runner One",
    email: str | None = None,
    is_active: bool = True,
    email_verified: bool = True,
    notify_email: bool = True,
    notify_web_push: bool = False,
    notify_race_starting_soon: bool = True,
    notify_race_started: bool = True,
) -> User:
    user_uid = uid or uuid.uuid4()
    return User(
        uid=user_uid,
        username=username,
        display_name=display_name,
        email=email or f"{username}@example.com",
        hashed_password="hashed-password",
        is_active=is_active,
        email_verified=email_verified,
        notify_email=notify_email,
        notify_web_push=notify_web_push,
        notify_race_starting_soon=notify_race_starting_soon,
        notify_race_started=notify_race_started,
    )


def _make_race(
    *,
    uid: uuid.UUID | None = None,
    user: User | None = None,
    slug: str = "spring-10k",
    name: str = "Spring 10K",
    session_type: str = RaceSessionType.RACE.value,
    status: str = RaceStatus.INACTIVE.value,
    scheduled_start_at: datetime | None = None,
) -> Race:
    owner = user or _make_user()
    race = Race(
        uid=uid or uuid.uuid4(),
        slug=slug,
        name=name,
        session_type=session_type,
        status=status,
        scheduled_start_at=scheduled_start_at,
        user_uid=owner.uid,
        route=[],
    )
    race.user = owner
    return race


def test_webpush_settings_validation_and_keygen():
    disabled_cfg = Settings(**_base_settings_kwargs(webpush_enabled=False))
    assert disabled_cfg.webpush_enabled is False
    assert disabled_cfg.prerace_notification_minutes == 15

    pub, priv = webpush_lib.generate_vapid_keypair()
    padded = pub + "=" * (-len(pub) % 4)
    raw_pub = base64.urlsafe_b64decode(padded.encode("ascii"))
    assert len(raw_pub) == 65
    assert raw_pub[0] == 0x04

    valid_cfg = Settings(
        **_base_settings_kwargs(
            webpush_enabled=True,
            app_base_url="https://track.example.com",
            vapid_public_key=f"  {pub}  ",
            vapid_private_key=f"  {priv}  ",
            vapid_subject="  mailto:admin@example.com  ",
            prerace_notification_minutes=20,
        )
    )
    assert valid_cfg.vapid_public_key == pub
    assert valid_cfg.vapid_private_key == priv
    assert valid_cfg.vapid_subject == "mailto:admin@example.com"
    assert valid_cfg.prerace_notification_minutes == 20

    # Missing required VAPID fields when enabled
    with pytest.raises(ValidationError):
        Settings(
            **_base_settings_kwargs(
                webpush_enabled=True,
                app_base_url="https://track.example.com",
            )
        )

    # Invalid VAPID subject scheme
    with pytest.raises(ValidationError):
        Settings(
            **_base_settings_kwargs(
                webpush_enabled=True,
                app_base_url="https://track.example.com",
                vapid_public_key=pub,
                vapid_private_key=priv,
                vapid_subject="http://insecure.example.com",
            )
        )

    # Invalid public key bytes
    with pytest.raises(ValidationError):
        Settings(
            **_base_settings_kwargs(
                webpush_enabled=True,
                app_base_url="https://track.example.com",
                vapid_public_key="AAAA",
                vapid_private_key=priv,
                vapid_subject="mailto:admin@example.com",
            )
        )

    # Newline injection rejected
    with pytest.raises(ValidationError):
        Settings(
            **_base_settings_kwargs(
                vapid_subject="mailto:admin@example.com\r\nEvil: true",
            )
        )


async def test_send_web_push_success_and_error_mapping(monkeypatch):
    pub, priv = webpush_lib.generate_vapid_keypair()
    monkeypatch.setattr(settings, "webpush_enabled", False)

    with pytest.raises(webpush_lib.WebPushDeliveryError):
        await webpush_lib.send_web_push(
            endpoint="https://push.example.com/1",
            p256dh="p256dh-key",
            auth="auth-key",
            payload={"title": "Test"},
        )

    monkeypatch.setattr(settings, "webpush_enabled", True)
    monkeypatch.setattr(settings, "vapid_public_key", pub)
    monkeypatch.setattr(settings, "vapid_private_key", priv)
    monkeypatch.setattr(settings, "vapid_subject", "mailto:ops@example.com")

    recorded: list[dict] = []

    def fake_webpush(**kwargs):
        recorded.append(kwargs)

    monkeypatch.setattr(webpush_lib, "webpush", fake_webpush)
    await webpush_lib.send_web_push(
        endpoint="https://push.example.com/1",
        p256dh="p256dh-key",
        auth="auth-key",
        payload={"title": "Live!", "url": "/user/alice/race/10k"},
        ttl=900,
    )
    assert len(recorded) == 1
    assert recorded[0]["subscription_info"]["endpoint"] == "https://push.example.com/1"
    assert recorded[0]["vapid_claims"] == {"sub": "mailto:ops@example.com"}
    assert recorded[0]["ttl"] == 900
    assert recorded[0]["headers"] == {"Urgency": "high"}

    # 410 Gone maps to WebPushSubscriptionExpiredError
    def fake_gone(**_kwargs):
        raise WebPushException("Gone", response=SimpleNamespace(status_code=410))

    monkeypatch.setattr(webpush_lib, "webpush", fake_gone)
    with pytest.raises(webpush_lib.WebPushSubscriptionExpiredError):
        await webpush_lib.send_web_push(
            endpoint="https://push.example.com/expired",
            p256dh="p256dh-key",
            auth="auth-key",
            payload={"title": "Test"},
        )

    # 500 maps to generic WebPushDeliveryError (not ExpiredError)
    def fake_server_err(**_kwargs):
        raise WebPushException("Server error", response=SimpleNamespace(status_code=500))

    monkeypatch.setattr(webpush_lib, "webpush", fake_server_err)
    with pytest.raises(webpush_lib.WebPushDeliveryError) as exc_info:
        await webpush_lib.send_web_push(
            endpoint="https://push.example.com/err",
            p256dh="p256dh-key",
            auth="auth-key",
            payload={"title": "Test"},
        )
    assert not isinstance(exc_info.value, webpush_lib.WebPushSubscriptionExpiredError)


async def test_public_user_profile_privacy_and_subscription_state(monkeypatch):
    target = _make_user(
        username="Alice_Runner",
        display_name="Alice <Runner>",
        email="secret@example.com",
    )
    viewer = _make_user(username="bob", display_name="Bob")
    race = _make_race(user=target, status=RaceStatus.ACTIVE.value)

    monkeypatch.setattr(crud_user, "get_user_by_username", AsyncMock(return_value=target))
    monkeypatch.setattr(crud_user, "count_user_subscribers", AsyncMock(return_value=7))
    monkeypatch.setattr(
        crud_user,
        "get_user_subscription",
        AsyncMock(
            return_value=UserSubscription(
                subscriber_uid=viewer.uid,
                subscribed_user_uid=target.uid,
                subscribe_races=True,
                subscribe_practice=True,
            )
        ),
    )
    monkeypatch.setattr(crud_race, "get_active_session_for_user", AsyncMock(return_value=race))
    monkeypatch.setattr(crud_race, "list_public_races_for_user", AsyncMock(return_value=[race]))

    fake_db = AsyncMock()
    app.dependency_overrides[get_db_session] = lambda: fake_db
    app.dependency_overrides[get_optional_current_user] = lambda: None

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        anon_resp = await client.get("/api/user/alice_runner")
        assert anon_resp.status_code == 200
        anon_data = anon_resp.json()
        assert anon_data["username"] == "Alice_Runner"
        assert anon_data["subscriber_count"] == 7
        assert anon_data["is_subscribed"] is False
        assert anon_data["is_self"] is False
        assert "email" not in anon_data
        assert "pending_email" not in anon_data
        assert anon_data["active_session"]["slug"] == race.slug
        assert anon_data["active_session"]["session_type"] == "race"
        assert len(anon_data["races"]) == 1
        assert anon_data["races"][0]["user_display_name"] == "Alice <Runner>"

        # Active practice session is surfaced on active_session even when races list is empty
        active_practice = _make_race(
            user=target,
            slug="practice-session",
            name="Morning Intervals",
            session_type=RaceSessionType.PRACTICE.value,
            status=RaceStatus.ACTIVE.value,
        )
        monkeypatch.setattr(
            crud_race,
            "get_active_session_for_user",
            AsyncMock(return_value=active_practice),
        )
        monkeypatch.setattr(crud_race, "list_public_races_for_user", AsyncMock(return_value=[]))
        practice_resp = await client.get("/api/user/alice_runner")
        assert practice_resp.status_code == 200
        practice_data = practice_resp.json()
        assert practice_data["races"] == []
        assert practice_data["active_session"]["slug"] == "practice-session"
        assert practice_data["active_session"]["name"] == "Morning Intervals"
        assert practice_data["active_session"]["session_type"] == "practice"

        # When no session is active, active_session is null
        monkeypatch.setattr(crud_race, "get_active_session_for_user", AsyncMock(return_value=None))
        idle_resp = await client.get("/api/user/alice_runner")
        assert idle_resp.status_code == 200
        assert idle_resp.json()["active_session"] is None

        monkeypatch.setattr(crud_race, "list_public_races_for_user", AsyncMock(return_value=[race]))

        app.dependency_overrides[get_optional_current_user] = lambda: viewer
        auth_resp = await client.get("/api/user/alice_runner")
        assert auth_resp.status_code == 200
        assert auth_resp.json()["is_subscribed"] is True
        assert auth_resp.json()["subscribe_races"] is True
        assert auth_resp.json()["subscribe_practice"] is True
        assert auth_resp.json()["is_self"] is False

        app.dependency_overrides[get_optional_current_user] = lambda: target
        self_resp = await client.get("/api/user/alice_runner")
        assert self_resp.status_code == 200
        assert self_resp.json()["is_self"] is True
        assert self_resp.json()["is_subscribed"] is False

        # Inactive user returns 404
        monkeypatch.setattr(
            crud_user,
            "get_user_by_username",
            AsyncMock(return_value=_make_user(is_active=False)),
        )
        missing_resp = await client.get("/api/user/inactive_user")
        assert missing_resp.status_code == 404
        assert missing_resp.json()["code"] == "USER_NOT_FOUND"


async def test_user_subscription_crud_endpoints(monkeypatch):
    me = _make_user(username="bob")
    alice = _make_user(username="alice", display_name="Alice")
    live_race = _make_race(user=alice, slug="city-10k", name="City 10K", status=RaceStatus.ACTIVE.value)

    sub_info = crud_user.UserSubscriptionInfo(
        user_uid=alice.uid,
        username=alice.username,
        display_name=alice.display_name,
        subscribe_races=True,
        subscribe_practice=False,
        created_at=datetime.now(UTC),
        live_race=live_race,
        next_scheduled_race=None,
    )

    fake_db = AsyncMock()
    app.dependency_overrides[get_db_session] = lambda: fake_db
    app.dependency_overrides[get_current_user] = lambda: me

    monkeypatch.setattr(crud_user, "list_user_subscriptions", AsyncMock(return_value=[sub_info]))
    monkeypatch.setattr(crud_user, "subscribe_to_user", AsyncMock(return_value=sub_info))
    monkeypatch.setattr(crud_user, "unsubscribe_from_user", AsyncMock(return_value=True))

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        list_resp = await client.get("/api/user/me/subscriptions")
        assert list_resp.status_code == 200
        items = list_resp.json()
        assert len(items) == 1
        assert items[0]["username"] == "alice"
        assert items[0]["live_race"]["slug"] == "city-10k"

        # Self-subscription rejected
        monkeypatch.setattr(crud_user, "get_user_by_username", AsyncMock(return_value=me))
        self_resp = await client.post("/api/user/me/subscriptions/bob")
        assert self_resp.status_code == 400
        assert self_resp.json()["code"] == "SELF_SUBSCRIPTION_NOT_ALLOWED"

        # Unknown user returns 404
        monkeypatch.setattr(crud_user, "get_user_by_username", AsyncMock(return_value=None))
        not_found_resp = await client.post("/api/user/me/subscriptions/nobody")
        assert not_found_resp.status_code == 404

        # Valid subscription (default races=True, practice=False)
        monkeypatch.setattr(crud_user, "get_user_by_username", AsyncMock(return_value=alice))
        create_resp = await client.post("/api/user/me/subscriptions/alice")
        assert create_resp.status_code == 201
        assert create_resp.json()["username"] == "alice"
        assert create_resp.json()["subscribe_races"] is True
        assert create_resp.json()["subscribe_practice"] is False

        # Reject creating subscription with both flags false
        both_false_resp = await client.post(
            "/api/user/me/subscriptions/alice",
            json={"subscribe_races": False, "subscribe_practice": False},
        )
        assert both_false_resp.status_code == 422

        # PATCH subscription scope flags
        monkeypatch.setattr(crud_user, "get_user_subscription", AsyncMock(return_value=None))
        patch_missing = await client.patch(
            "/api/user/me/subscriptions/alice",
            json={"subscribe_practice": True},
        )
        assert patch_missing.status_code == 404

        monkeypatch.setattr(
            crud_user,
            "get_user_subscription",
            AsyncMock(
                return_value=UserSubscription(
                    subscriber_uid=me.uid,
                    subscribed_user_uid=alice.uid,
                    subscribe_races=True,
                    subscribe_practice=False,
                )
            ),
        )
        updated_sub_info = crud_user.UserSubscriptionInfo(
            user_uid=alice.uid,
            username=alice.username,
            display_name=alice.display_name,
            subscribe_races=False,
            subscribe_practice=True,
            created_at=sub_info.created_at,
            live_race=None,
            next_scheduled_race=None,
        )
        monkeypatch.setattr(crud_user, "subscribe_to_user", AsyncMock(return_value=updated_sub_info))
        patch_ok = await client.patch(
            "/api/user/me/subscriptions/alice",
            json={"subscribe_races": False, "subscribe_practice": True},
        )
        assert patch_ok.status_code == 200
        assert patch_ok.json()["subscribe_races"] is False
        assert patch_ok.json()["subscribe_practice"] is True

        patch_both_false = await client.patch(
            "/api/user/me/subscriptions/alice",
            json={"subscribe_races": False},
        )
        assert patch_both_false.status_code == 422

        # Unsubscribe
        del_resp = await client.delete("/api/user/me/subscriptions/alice")
        assert del_resp.status_code == 204


async def test_notification_preferences_and_push_endpoints(monkeypatch):
    me = _make_user(username="bob", notify_email=True, notify_web_push=False)
    push_row = PushSubscription(
        uid=uuid.uuid4(),
        user_uid=me.uid,
        endpoint="https://push.example.com/sub/abc",
        p256dh="BKeyValue123456",
        auth="AuthValue123",
        user_agent="TestBrowser/1.0",
        created_at=datetime.now(UTC),
    )

    fake_db = AsyncMock()
    app.dependency_overrides[get_db_session] = lambda: fake_db
    app.dependency_overrides[get_current_user] = lambda: me

    monkeypatch.setattr(crud_user, "count_push_subscriptions", AsyncMock(return_value=1))

    async def fake_update_prefs(*, db, user, updates):
        if updates.notify_web_push is not None:
            user.notify_web_push = updates.notify_web_push
        return user

    monkeypatch.setattr(crud_user, "update_notification_preferences", fake_update_prefs)
    monkeypatch.setattr(crud_user, "list_push_subscriptions", AsyncMock(return_value=[push_row]))
    monkeypatch.setattr(crud_user, "upsert_push_subscription", AsyncMock(return_value=push_row))
    monkeypatch.setattr(crud_user, "delete_push_subscription_by_endpoint", AsyncMock(return_value=True))
    monkeypatch.setattr(crud_user, "delete_push_subscription_by_uid", AsyncMock(return_value=True))

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        prefs_resp = await client.get("/api/user/me/notifications")
        assert prefs_resp.status_code == 200
        assert prefs_resp.json() == {
            "notify_email": True,
            "notify_web_push": False,
            "notify_race_starting_soon": True,
            "notify_race_started": True,
            "push_subscription_count": 1,
        }

        patch_resp = await client.patch(
            "/api/user/me/notifications",
            json={"notify_web_push": True},
        )
        assert patch_resp.status_code == 200
        assert patch_resp.json()["notify_web_push"] is True

        # Registering push while disabled fails with 400 WEBPUSH_DISABLED
        monkeypatch.setattr(settings, "webpush_enabled", False)
        disabled_push = await client.post(
            "/api/user/me/push-subscriptions",
            json={
                "endpoint": "https://push.example.com/sub/abc",
                "keys": {"p256dh": "BKeyValue123456", "auth": "AuthValue123"},
            },
        )
        assert disabled_push.status_code == 400
        assert disabled_push.json()["code"] == "WEBPUSH_DISABLED"

        # Non-HTTPS push endpoint rejected by validation
        monkeypatch.setattr(settings, "webpush_enabled", True)
        bad_endpoint = await client.post(
            "/api/user/me/push-subscriptions",
            json={
                "endpoint": "http://insecure.example.com/sub/abc",
                "keys": {"p256dh": "BKeyValue123456", "auth": "AuthValue123"},
            },
        )
        assert bad_endpoint.status_code == 422

        created_push = await client.post(
            "/api/user/me/push-subscriptions",
            json={
                "endpoint": "https://push.example.com/sub/abc",
                "keys": {"p256dh": "BKeyValue123456", "auth": "AuthValue123"},
            },
        )
        assert created_push.status_code == 201
        assert created_push.json()["endpoint"] == "https://push.example.com/sub/abc"

        list_push = await client.get("/api/user/me/push-subscriptions")
        assert list_push.status_code == 200
        assert len(list_push.json()) == 1

        unsub_ep = await client.post(
            "/api/user/me/push-subscriptions/unsubscribe",
            json={"endpoint": "https://push.example.com/sub/abc"},
        )
        assert unsub_ep.status_code == 204

        del_push = await client.delete(f"/api/user/me/push-subscriptions/{push_row.uid}")
        assert del_push.status_code == 204


async def test_race_notification_email_templates(monkeypatch):
    sent: list[dict] = []

    async def fake_send_email(**kwargs):
        sent.append(kwargs)

    monkeypatch.setattr(settings, "app_base_url", "https://track.example.com")
    monkeypatch.setattr(email_lib, "send_email", fake_send_email)

    await email_lib.send_race_starting_soon_email(
        to_email="fan@example.com",
        recipient_name="Fan <1>",
        owner_name="Alice & Bob",
        race_name='City "10K"',
        race_url="https://track.example.com/user/alice/race/city-10k",
        minutes_until_start=15,
    )
    await email_lib.send_race_started_email(
        to_email="fan@example.com",
        recipient_name="Fan <1>",
        owner_name="Alice",
        race_name="City 10K",
        race_url="https://track.example.com/user/alice/race/city-10k",
    )

    assert len(sent) == 2
    assert "starting soon" in sent[0]["subject"]
    assert "in about 15 minutes" in sent[0]["text_body"]
    assert "https://track.example.com/subscriptions" in sent[0]["text_body"]
    assert "Fan &lt;1&gt;" in sent[0]["html_body"]
    assert "Alice &amp; Bob" in sent[0]["html_body"]

    assert "started" in sent[1]["subject"]
    assert "https://track.example.com/user/alice/race/city-10k" in sent[1]["text_body"]
    assert "https://track.example.com/subscriptions" in sent[1]["html_body"]


async def test_dispatch_race_notification_fanout_and_expired_pruning(monkeypatch):
    owner = _make_user(username="Alice", display_name="Alice Runner")
    race = _make_race(
        user=owner,
        slug="trail-50k",
        name="Trail 50K",
        status=RaceStatus.ACTIVE.value,
        scheduled_start_at=datetime.now(UTC) + timedelta(minutes=10),
    )

    class _DummySessionCtx:
        async def __aenter__(self):
            return AsyncMock()

        async def __aexit__(self, *_args):
            return False

    monkeypatch.setattr(settings, "email_enabled", True)
    monkeypatch.setattr(settings, "webpush_enabled", True)
    monkeypatch.setattr(settings, "app_base_url", "https://track.example.com")
    monkeypatch.setattr(notifications_lib, "AsyncSessionLocal", lambda: _DummySessionCtx())
    monkeypatch.setattr(crud_race, "get_race", AsyncMock(return_value=race))

    sub1_uid = uuid.uuid4()
    sub2_uid = uuid.uuid4()
    expired_push_uid = uuid.uuid4()
    ok_push_uid = uuid.uuid4()

    targets = crud_user.UserNotificationTargets(
        email_targets=[
            crud_user.EmailNotificationTarget(
                user_uid=sub1_uid,
                email="fail@example.com",
                recipient_name="Fail User",
            ),
            crud_user.EmailNotificationTarget(
                user_uid=sub2_uid,
                email="ok@example.com",
                recipient_name="OK User",
            ),
        ],
        push_targets=[
            crud_user.PushNotificationTarget(
                subscription_uid=expired_push_uid,
                user_uid=sub1_uid,
                endpoint="https://push.example.com/expired",
                p256dh="k1",
                auth="a1",
            ),
            crud_user.PushNotificationTarget(
                subscription_uid=ok_push_uid,
                user_uid=sub2_uid,
                endpoint="https://push.example.com/ok",
                p256dh="k2",
                auth="a2",
            ),
        ],
    )
    monkeypatch.setattr(
        crud_user,
        "list_notification_targets_for_user",
        AsyncMock(return_value=targets),
    )

    email_calls: list[str] = []

    async def fake_started_email(**kwargs):
        email_calls.append(kwargs["to_email"])
        if kwargs["to_email"] == "fail@example.com":
            raise email_lib.EmailDeliveryError("SMTP temporary failure")

    monkeypatch.setattr(email_lib, "send_race_started_email", fake_started_email)

    push_calls: list[tuple[str, dict]] = []

    async def fake_send_push(**kwargs):
        push_calls.append((kwargs["endpoint"], kwargs["payload"]))
        if kwargs["endpoint"].endswith("/expired"):
            raise webpush_lib.WebPushSubscriptionExpiredError("410")

    monkeypatch.setattr(webpush_lib, "send_web_push", fake_send_push)
    prune_mock = AsyncMock(return_value=1)
    touch_mock = AsyncMock()
    monkeypatch.setattr(crud_user, "delete_push_subscriptions_by_uids", prune_mock)
    monkeypatch.setattr(crud_user, "touch_push_subscriptions", touch_mock)

    await notifications_lib.dispatch_race_notification(race.uid, "started")

    assert set(email_calls) == {"fail@example.com", "ok@example.com"}
    assert len(push_calls) == 2
    assert push_calls[0][1]["url"] == "/user/alice/race/trail-50k"
    assert push_calls[0][1]["event"] == "started"

    prune_mock.assert_awaited_once()
    assert prune_mock.call_args.args[1] == [expired_push_uid]
    touch_mock.assert_awaited_once()
    assert touch_mock.call_args.args[1] == [ok_push_uid]


async def test_race_start_triggers_notification_once(monkeypatch):
    owner = _make_user(username="alice")
    race_inactive = _make_race(user=owner, status=RaceStatus.INACTIVE.value)
    race_active = _make_race(uid=race_inactive.uid, user=owner, status=RaceStatus.ACTIVE.value)

    fake_db = AsyncMock()
    app.dependency_overrides[get_db_session] = lambda: fake_db
    app.dependency_overrides[get_current_user] = lambda: owner

    monkeypatch.setattr(settings, "email_enabled", True)
    monkeypatch.setattr(crud_race, "get_race_metadata", AsyncMock(return_value=race_inactive))
    monkeypatch.setattr(crud_race, "update_race_status", AsyncMock(return_value=race_active))
    monkeypatch.setattr(crud_race, "update_race", AsyncMock(return_value=race_active))
    monkeypatch.setattr(race_api.viewer_hub, "broadcast", AsyncMock())
    monkeypatch.setattr(race_api.viewer_hub, "broadcast_batch", AsyncMock())

    scheduled: list[tuple[uuid.UUID, str]] = []
    monkeypatch.setattr(
        race_api,
        "schedule_race_notification",
        lambda uid, evt: scheduled.append((uid, evt)),
    )

    claim_mock = AsyncMock(side_effect=[True, False])
    monkeypatch.setattr(crud_race, "claim_race_started_notification", claim_mock)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp1 = await client.patch(
            f"/api/race/{race_inactive.uid}/status",
            json={"status": "active"},
        )
        assert resp1.status_code == 200

        # Second claim returns False (already notified), so no duplicate notification
        resp2 = await client.put(
            f"/api/race/{race_inactive.uid}",
            json=RaceUpdate(status=RaceStatus.ACTIVE).model_dump(mode="json"),
        )
        assert resp2.status_code == 200

    assert scheduled == [(race_inactive.uid, "started")]

    # Telemetry ingest inactive -> active also triggers notification
    scheduled.clear()
    monkeypatch.setattr(crud_race, "claim_race_started_notification", AsyncMock(return_value=True))
    monkeypatch.setattr(
        crud_race,
        "ingest_race_telemetry",
        AsyncMock(
            return_value=TelemetryIngestResult(
                status=RaceStatus.ACTIVE.value,
                last_telemetry_at=datetime.now(UTC),
                duplicate=False,
                inserted_gps=[(1000, 48.85, 2.35)],
                inserted_hr=[],
                highest_contiguous_seq=1,
                missing_seqs=[],
                missing_seqs_truncated=False,
                last_gps_timestamp=1000,
                last_hr_timestamp=None,
                pending_cheers=[],
            )
        ),
    )

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        tel_resp = await client.post(
            f"/api/race/{race_inactive.uid}/telemetry",
            json={
                "batch_id": str(uuid.uuid4()),
                "client_session_id": "run-1",
                "seq": 1,
                "gps_data": [[1000, 48.85, 2.35]],
                "hr_data": [],
            },
        )
        assert tel_resp.status_code == 200

    assert scheduled == [(race_inactive.uid, "started")]


async def test_maintenance_notify_starting_soon_races(monkeypatch):
    race_uid = uuid.uuid4()
    fake_db = AsyncMock()

    monkeypatch.setattr(settings, "email_enabled", False)
    monkeypatch.setattr(settings, "webpush_enabled", False)
    assert await maintenance_lib.notify_starting_soon_races(fake_db) == []

    monkeypatch.setattr(settings, "email_enabled", True)
    monkeypatch.setattr(settings, "prerace_notification_minutes", 15)
    monkeypatch.setattr(crud_race, "claim_starting_soon_races", AsyncMock(return_value=[race_uid]))

    scheduled: list[tuple[uuid.UUID, str]] = []
    monkeypatch.setattr(
        maintenance_lib,
        "schedule_race_notification",
        lambda uid, evt: scheduled.append((uid, evt)),
    )

    claimed = await maintenance_lib.notify_starting_soon_races(fake_db)
    assert claimed == [race_uid]
    assert scheduled == [(race_uid, "starting_soon")]


def test_normalize_vapid_subject_and_upsert_env(tmp_path):
    assert (
        webpush_lib.normalize_vapid_subject("  MAILTO:Admin@Example.COM ")
        == "mailto:admin@example.com"
    )
    assert (
        webpush_lib.normalize_vapid_subject("admin@example.com")
        == "mailto:admin@example.com"
    )
    assert (
        webpush_lib.normalize_vapid_subject("https://track.example.com")
        == "https://track.example.com"
    )

    for bad in ("", "http://track.example.com", "mailto:", "not-an-url", "a@b.com\nX=1"):
        with pytest.raises(ValueError):
            webpush_lib.normalize_vapid_subject(bad)

    env_file = tmp_path / ".env"
    env_file.write_text(
        "# Existing comment\n"
        "APP_BASE_URL=https://track.example.com\n"
        "WEBPUSH_ENABLED=false\n"
        "VAPID_PUBLIC_KEY=old-pub\n",
        encoding="utf-8",
    )
    webpush_lib.upsert_env_values(
        env_file,
        {
            "WEBPUSH_ENABLED": "true",
            "VAPID_PUBLIC_KEY": "new-pub",
            "VAPID_PRIVATE_KEY": "new-priv",
            "VAPID_SUBJECT": "mailto:ops@example.com",
        },
    )
    content = env_file.read_text(encoding="utf-8")
    assert "# Existing comment" in content
    assert "APP_BASE_URL=https://track.example.com" in content
    assert "WEBPUSH_ENABLED=true" in content
    assert "VAPID_PUBLIC_KEY=new-pub" in content
    assert "VAPID_PRIVATE_KEY=new-priv" in content
    assert "VAPID_SUBJECT=mailto:ops@example.com" in content
    assert "old-pub" not in content


def test_vapid_setup_cli_raw_and_interactive(tmp_path):
    raw_lines: list[str] = []
    rc = webpush_lib.run_vapid_setup_cli(
        ["--raw"],
        print_fn=lambda *args: raw_lines.append(" ".join(str(a) for a in args)),
        is_tty=False,
    )
    assert rc == 0
    assert len(raw_lines) == 2
    assert raw_lines[0].startswith("VAPID_PUBLIC_KEY=")
    assert raw_lines[1].startswith("VAPID_PRIVATE_KEY=")

    # Interactive: re-prompts on invalid subject, writes .env when confirmed
    env_file = tmp_path / ".env"
    env_file.write_text("EMAIL_FROM_ADDRESS=noreply@example.com\n", encoding="utf-8")
    answers = iter(["http://invalid", "ops@example.com", "y"])
    out_lines: list[str] = []
    rc2 = webpush_lib.run_vapid_setup_cli(
        [],
        env_path=env_file,
        input_fn=lambda _prompt: next(answers),
        print_fn=lambda *args: out_lines.append(" ".join(str(a) for a in args)),
        is_tty=True,
    )
    assert rc2 == 0
    assert any("Invalid value:" in line for line in out_lines)
    parsed = webpush_lib.read_env_values(env_file)
    assert parsed["WEBPUSH_ENABLED"] == "true"
    assert parsed["VAPID_SUBJECT"] == "mailto:ops@example.com"
    assert parsed["VAPID_PUBLIC_KEY"]
    assert parsed["VAPID_PRIVATE_KEY"]

    # Interactive: warns when keys already exist and aborts without overwriting on 'n'
    answers_abort = iter(["n"])
    abort_lines: list[str] = []
    rc3 = webpush_lib.run_vapid_setup_cli(
        [],
        env_path=env_file,
        input_fn=lambda _prompt: next(answers_abort),
        print_fn=lambda *args: abort_lines.append(" ".join(str(a) for a in args)),
        is_tty=True,
    )
    assert rc3 == 0
    assert any("already contains VAPID key settings" in line for line in abort_lines)
    assert webpush_lib.read_env_values(env_file)["VAPID_PUBLIC_KEY"] == parsed["VAPID_PUBLIC_KEY"]


async def test_dispatch_practice_notification_uses_practice_copy_and_ignores_starting_soon(
    monkeypatch,
):
    owner = _make_user(username="alice", display_name="Alice")
    practice = _make_race(
        user=owner,
        slug="practice-session",
        name="Track Intervals",
        session_type=RaceSessionType.PRACTICE.value,
        status=RaceStatus.ACTIVE.value,
    )

    class _DummySessionCtx:
        async def __aenter__(self):
            return AsyncMock()

        async def __aexit__(self, *_args):
            return False

    monkeypatch.setattr(settings, "email_enabled", True)
    monkeypatch.setattr(settings, "webpush_enabled", True)
    monkeypatch.setattr(settings, "app_base_url", "https://track.example.com")
    monkeypatch.setattr(notifications_lib, "AsyncSessionLocal", lambda: _DummySessionCtx())
    monkeypatch.setattr(crud_race, "get_race", AsyncMock(return_value=practice))

    target_uid = uuid.uuid4()
    list_targets_mock = AsyncMock(
        return_value=crud_user.UserNotificationTargets(
            email_targets=[
                crud_user.EmailNotificationTarget(
                    user_uid=target_uid,
                    email="fan@example.com",
                    recipient_name="Fan",
                )
            ],
            push_targets=[
                crud_user.PushNotificationTarget(
                    subscription_uid=uuid.uuid4(),
                    user_uid=target_uid,
                    endpoint="https://push.example.com/p1",
                    p256dh="k",
                    auth="a",
                )
            ],
        )
    )
    monkeypatch.setattr(crud_user, "list_notification_targets_for_user", list_targets_mock)

    practice_emails: list[dict] = []
    race_emails: list[dict] = []
    push_payloads: list[dict] = []

    monkeypatch.setattr(
        email_lib,
        "send_practice_started_email",
        AsyncMock(side_effect=lambda **kw: practice_emails.append(kw)),
    )
    monkeypatch.setattr(
        email_lib,
        "send_race_started_email",
        AsyncMock(side_effect=lambda **kw: race_emails.append(kw)),
    )
    monkeypatch.setattr(
        webpush_lib,
        "send_web_push",
        AsyncMock(side_effect=lambda **kw: push_payloads.append(kw["payload"])),
    )
    monkeypatch.setattr(crud_user, "delete_push_subscriptions_by_uids", AsyncMock(return_value=0))
    monkeypatch.setattr(crud_user, "touch_push_subscriptions", AsyncMock())

    # starting_soon is ignored for practice sessions
    await notifications_lib.dispatch_race_notification(practice.uid, "starting_soon")
    assert list_targets_mock.await_count == 0

    await notifications_lib.dispatch_race_notification(practice.uid, "started")
    assert list_targets_mock.await_args.kwargs["session_type"] == RaceSessionType.PRACTICE
    assert len(practice_emails) == 1
    assert len(race_emails) == 0
    assert practice_emails[0]["race_name"] == "Track Intervals"
    assert len(push_payloads) == 1
    assert push_payloads[0]["title"] == "Alice started a practice session"
    assert push_payloads[0]["session_type"] == "practice"


async def test_list_notification_targets_for_practice_ignores_notify_race_started(monkeypatch):
    from sqlalchemy.dialects import postgresql

    captured_sql: list[str] = []

    class _EmptyScalars:
        def all(self):
            return []

    class _EmptyResult:
        def scalars(self):
            return _EmptyScalars()

    async def fake_execute(stmt):
        captured_sql.append(str(stmt.compile(dialect=postgresql.dialect())))
        return _EmptyResult()

    fake_db = AsyncMock()
    fake_db.execute = fake_execute

    await crud_user.list_notification_targets_for_user(
        fake_db,
        uuid.uuid4(),
        "started",
        session_type=RaceSessionType.PRACTICE,
        email_enabled=True,
        webpush_enabled=False,
    )
    practice_where = captured_sql[0].split("WHERE", 1)[1]
    assert "subscribe_practice" in practice_where
    assert "notify_race_started" not in practice_where

    await crud_user.list_notification_targets_for_user(
        fake_db,
        uuid.uuid4(),
        "started",
        session_type=RaceSessionType.RACE,
        email_enabled=True,
        webpush_enabled=False,
    )
    race_where = captured_sql[1].split("WHERE", 1)[1]
    assert "subscribe_races" in race_where
    assert "notify_race_started" in race_where


async def test_maintenance_delete_expired_practice_sessions_cleans_files_and_ws(
    tmp_path,
    monkeypatch,
):
    expired_uid = uuid.uuid4()
    audio_dir = tmp_path / "uploads" / "cheer_recordings"
    audio_dir.mkdir(parents=True, exist_ok=True)
    audio_file = audio_dir / "cheer-practice.ogg"
    audio_file.write_bytes(b"OGG")

    monkeypatch.setattr(settings, "upload_dir", str(tmp_path / "uploads"))
    monkeypatch.setattr(settings, "practice_session_retention_hours", 24)
    monkeypatch.setattr(
        crud_race,
        "delete_expired_practice_sessions",
        AsyncMock(return_value=([expired_uid], ["cheer-practice.ogg"])),
    )
    close_race_mock = AsyncMock()
    monkeypatch.setattr(maintenance_lib.viewer_hub, "close_race", close_race_mock)

    deleted = await maintenance_lib.delete_expired_practice_sessions(AsyncMock())
    assert deleted == [expired_uid]
    close_race_mock.assert_awaited_once_with(str(expired_uid), code=4004)
    assert not audio_file.exists()


async def test_active_session_queries_include_practice_and_keep_next_scheduled_races_only():
    from sqlalchemy.dialects import postgresql

    user = _make_user(username="alice")
    active_practice = _make_race(
        user=user,
        slug="practice-session",
        name="Track Practice",
        session_type=RaceSessionType.PRACTICE.value,
        status=RaceStatus.ACTIVE.value,
    )
    upcoming_race = _make_race(
        user=user,
        slug="sunday-10k",
        name="Sunday 10K",
        session_type=RaceSessionType.RACE.value,
        status=RaceStatus.INACTIVE.value,
        scheduled_start_at=datetime.now(UTC) + timedelta(days=2),
    )

    captured_sql: list[str] = []

    class _DummyScalars:
        def __init__(self, rows):
            self._rows = rows

        def first(self):
            return self._rows[0] if self._rows else None

        def all(self):
            return self._rows

    class _DummyResult:
        def __init__(self, rows):
            self._rows = rows

        def scalars(self):
            return _DummyScalars(self._rows)

    responses = [[active_practice], [active_practice, upcoming_race]]

    async def fake_execute(stmt):
        captured_sql.append(str(stmt.compile(dialect=postgresql.dialect())))
        return _DummyResult(responses.pop(0))

    fake_db = AsyncMock()
    fake_db.execute = fake_execute

    active = await crud_race.get_active_session_for_user(fake_db, user.uid)
    assert active is active_practice
    active_where = captured_sql[0].split("WHERE", 1)[1].split("ORDER BY", 1)[0]
    assert "races.status =" in active_where
    assert "races.session_type =" not in active_where

    live_by_user, next_by_user = await crud_user._load_race_highlights_by_user(
        fake_db,
        [user.uid],
    )
    assert live_by_user[user.uid] is active_practice
    assert next_by_user[user.uid] is upcoming_race
    highlights_where = captured_sql[1].split("WHERE", 1)[1].split("ORDER BY", 1)[0]
    assert "races.status =" in highlights_where


async def test_crud_delete_expired_practice_sessions_queries_cheer_filename():
    from sqlalchemy.dialects import postgresql

    expired_uid = uuid.uuid4()
    captured_sql: list[str] = []

    class _DummyScalars:
        def __init__(self, rows):
            self._rows = rows

        def all(self):
            return self._rows

    class _DummyResult:
        def __init__(self, rows):
            self._rows = rows

        def scalars(self):
            return _DummyScalars(self._rows)

    responses = [[expired_uid], ["cheer-1.ogg", None], [expired_uid]]

    async def fake_execute(stmt):
        captured_sql.append(str(stmt.compile(dialect=postgresql.dialect())))
        return _DummyResult(responses.pop(0))

    fake_db = AsyncMock()
    fake_db.execute = fake_execute

    deleted_uids, audio_filenames = await crud_race.delete_expired_practice_sessions(
        fake_db,
        retention_hours=24,
    )
    assert deleted_uids == [expired_uid]
    assert audio_filenames == ["cheer-1.ogg"]
    assert "cheer_messages.filename" in captured_sql[1]
    fake_db.commit.assert_awaited_once()


async def test_subscribe_to_user_refreshes_existing_identity_map_row(monkeypatch):
    subscriber_uid = uuid.uuid4()
    target = _make_user(username="alice", display_name="Alice")
    updated_row = UserSubscription(
        subscriber_uid=subscriber_uid,
        subscribed_user_uid=target.uid,
        subscribe_races=False,
        subscribe_practice=True,
        created_at=datetime.now(UTC),
    )

    class _DummyResult:
        def scalar_one(self):
            return updated_row

    captured_stmts = []

    async def fake_execute(stmt):
        captured_stmts.append(stmt)
        if len(captured_stmts) == 2:
            return _DummyResult()
        return None

    fake_db = AsyncMock()
    fake_db.execute = fake_execute
    monkeypatch.setattr(
        crud_user,
        "_load_race_highlights_by_user",
        AsyncMock(return_value=({}, {})),
    )

    info = await crud_user.subscribe_to_user(
        fake_db,
        subscriber_uid=subscriber_uid,
        subscribed_user=target,
        subscribe_races=False,
        subscribe_practice=True,
    )

    assert len(captured_stmts) == 2
    assert captured_stmts[1].get_execution_options().get("populate_existing") is True
    assert info.subscribe_races is False
    assert info.subscribe_practice is True
    fake_db.commit.assert_awaited_once()
