import asyncio
import uuid
from pathlib import Path
from unittest.mock import AsyncMock

from httpx import ASGITransport, AsyncClient
from starlette.websockets import WebSocket

from app.core.config import settings
from app.core.database import get_db_session
from app.lib import auth as auth_lib
from app.lib.viewer_hub import RaceViewerHub
from app.main import app


class _HealthySocket(WebSocket):
    def __init__(self):
        self.sent: list[str] = []
        self.closed_code: int | None = None
        self.accepted = False

    async def accept(self, subprotocol=None, headers=None):
        self.accepted = True

    async def send_text(self, data: str):
        self.sent.append(data)

    async def close(self, code: int = 1000, reason: str | None = None):
        self.closed_code = code


class _BrokenSocket(_HealthySocket):
    async def send_text(self, data: str):
        raise RuntimeError("broken pipe")


class _SlowSocket(_HealthySocket):
    async def send_text(self, data: str):
        await asyncio.sleep(5.0)


async def test_viewer_hub_survives_broken_and_slow_viewers(monkeypatch):
    monkeypatch.setattr(settings, "ws_send_timeout_seconds", 0.05)
    hub = RaceViewerHub()
    race_id = str(uuid.uuid4())

    healthy = _HealthySocket()
    broken = _BrokenSocket()
    slow = _SlowSocket()

    assert await hub.connect(healthy, race_id) is True
    assert await hub.connect(broken, race_id) is True
    assert await hub.connect(slow, race_id) is True

    await hub.broadcast_batch(race_id, ["msg-1", "msg-2"])

    assert healthy.sent == ["msg-1", "msg-2"]
    assert hub.active_viewers[race_id] == {healthy}
    assert broken.closed_code == 1001
    assert slow.closed_code == 1001

    hub.disconnect(healthy, race_id)
    assert race_id not in hub.active_viewers


async def test_viewer_hub_enforces_capacity_limits(monkeypatch):
    monkeypatch.setattr(settings, "ws_max_connections_per_race", 1)
    hub = RaceViewerHub()
    race_id = str(uuid.uuid4())

    s1 = _HealthySocket()
    s2 = _HealthySocket()
    assert await hub.connect(s1, race_id) is True
    assert await hub.connect(s2, race_id) is False
    assert s2.closed_code == 1013


async def test_http_security_headers_docs_hidden_and_spa_routing(tmp_path: Path, monkeypatch):
    static_root = tmp_path / "static"
    static_root.mkdir()
    (static_root / "index.html").write_text("<html>SPA</html>", encoding="utf-8")
    outside_secret = tmp_path / "secret.txt"
    outside_secret.write_text("TOP_SECRET", encoding="utf-8")

    monkeypatch.setattr("app.main._STATIC_ROOT", static_root.resolve())

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        health = await client.get("/api")
        missing_api = await client.get("/api/does-not-exist")
        docs = await client.get("/docs")
        openapi = await client.get("/openapi.json")
        traversal = await client.get("/../secret.txt")
        spa = await client.get("/races/some-view")

    assert health.status_code == 200
    assert health.headers["X-Content-Type-Options"] == "nosniff"
    assert health.headers["X-Frame-Options"] == "DENY"
    assert "X-Request-ID" in health.headers

    assert missing_api.status_code == 404
    assert missing_api.json()["detail"] == "Not found"
    assert missing_api.json()["code"] == "NOT_FOUND"
    assert missing_api.json()["request_id"] == missing_api.headers["X-Request-ID"]

    assert app.docs_url is None
    assert app.openapi_url is None
    assert "Swagger" not in docs.text
    assert "paths" not in openapi.text

    assert "TOP_SECRET" not in traversal.text
    assert spa.status_code == 200
    assert "SPA" in spa.text


async def test_static_manifest_sw_and_icons_served_directly(tmp_path: Path, monkeypatch):
    static_root = tmp_path / "static"
    icons_dir = static_root / "icons"
    icons_dir.mkdir(parents=True)
    (static_root / "index.html").write_text("<html>SPA</html>", encoding="utf-8")
    (static_root / "manifest.json").write_text('{"name": "Track & Cheer"}', encoding="utf-8")
    (static_root / "sw.js").write_text("// sw", encoding="utf-8")
    (static_root / "favicon.ico").write_bytes(b"ICO_BYTES")
    (icons_dir / "icon-192.png").write_bytes(b"PNG_BYTES")

    monkeypatch.setattr("app.main._STATIC_ROOT", static_root.resolve())

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        manifest_resp = await client.get("/manifest.json")
        sw_resp = await client.get("/sw.js")
        ico_resp = await client.get("/favicon.ico")
        icon_resp = await client.get("/icons/icon-192.png")

    assert manifest_resp.status_code == 200
    assert manifest_resp.headers["content-type"].startswith("application/manifest+json")
    assert manifest_resp.headers["cache-control"] == "no-cache"
    assert manifest_resp.json() == {"name": "Track & Cheer"}

    assert sw_resp.status_code == 200
    assert sw_resp.headers["cache-control"] == "no-cache"
    assert sw_resp.text == "// sw"

    assert ico_resp.status_code == 200
    assert ico_resp.content == b"ICO_BYTES"

    assert icon_resp.status_code == 200
    assert icon_resp.content == b"PNG_BYTES"


async def test_readiness_endpoint_ok_and_degraded(monkeypatch):
    class _OkSession:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def execute(self, _stmt):
            return 1

    monkeypatch.setattr("app.main.AsyncSessionLocal", lambda: _OkSession())
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        ok = await client.get("/api/health/ready")
    assert ok.status_code == 200
    assert ok.json()["status"] == "ready"

    class _FailSession(_OkSession):
        async def execute(self, _stmt):
            raise RuntimeError("db unreachable")

    monkeypatch.setattr("app.main.AsyncSessionLocal", lambda: _FailSession())
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        degraded = await client.get("/api/health/ready")
    assert degraded.status_code == 503
    assert degraded.json()["status"] == "degraded"
    assert degraded.json()["database"] == "error"


async def test_auth_rate_limit_returns_429(monkeypatch):
    monkeypatch.setattr(settings, "rate_limit_auth_requests", 2)
    monkeypatch.setattr(settings, "rate_limit_auth_window_seconds", 60)
    app.dependency_overrides[get_db_session] = lambda: AsyncMock()
    monkeypatch.setattr(auth_lib, "authenticate_user", AsyncMock(return_value=None))

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        r1 = await client.post("/api/auth/login", json={"email": "a@b.com", "password": "pw"})
        r2 = await client.post("/api/auth/login", json={"email": "a@b.com", "password": "pw"})
        r3 = await client.post("/api/auth/login", json={"email": "a@b.com", "password": "pw"})

    assert r1.status_code == 401
    assert r1.json()["code"] == "INVALID_LOGIN"
    assert r2.status_code == 401
    assert r3.status_code == 429
    assert r3.json()["code"] == "RATE_LIMIT_EXCEEDED"
    assert int(r3.headers["Retry-After"]) >= 1


async def test_validation_error_uses_standardized_error_schema():
    app.dependency_overrides[get_db_session] = lambda: AsyncMock()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(
            "/api/auth/register",
            json={"username": "Runner", "email": "not-an-email", "password": "short"},
        )

    assert resp.status_code == 422
    body = resp.json()
    assert isinstance(body["detail"], str)
    assert body["code"] == "VALIDATION_ERROR"
    assert body["request_id"] == resp.headers["X-Request-ID"]
    assert isinstance(body["errors"], list)
    assert len(body["errors"]) == 2
    assert all("field" in issue and "message" in issue for issue in body["errors"])
