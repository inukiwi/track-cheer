import json
import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError
from sqlalchemy.dialects import postgresql

from app.api.deps import get_current_user
from app.core.database import get_db_session
from app.crud import cheer as crud_cheer
from app.crud import race as crud_race
from app.lib.audio import get_cheer_audio_dir
from app.lib.telemetry import (
    build_status_event,
    build_telemetry_events,
    compress_heart_rate_series,
    simplify_gps_track,
)
from app.main import app
from app.models.cheer import CheerMessage
from app.models.race import Race, RaceStatus
from app.models.user import User
from app.schemas.race import RaceTelemetryPayload


def test_telemetry_schema_validation_bounds():
    ok = RaceTelemetryPayload(
        gps_data=[(1000, 48.85, 2.35)],
        hr_data=[(1000, 155)],
        wearable_battery_pct=90,
        phone_battery_pct=75,
    )
    assert len(ok.gps_data) == 1

    with pytest.raises(ValidationError):
        RaceTelemetryPayload(gps_data=[(1000, 95.0, 2.35)])

    with pytest.raises(ValidationError):
        RaceTelemetryPayload(gps_data=[(1000, float("nan"), 2.35)])

    with pytest.raises(ValidationError):
        RaceTelemetryPayload(hr_data=[(1000, 350)])


def test_telemetry_lib_simplification_and_event_serialization():
    assert simplify_gps_track([]) == []
    assert simplify_gps_track([(1, 10.0, 20.0)]) == [(1, 10.0, 20.0)]
    two = [(1, 10.0, 20.0), (2, 10.1, 20.1)]
    assert simplify_gps_track(two) == two
    three = [(1, 10.0, 20.0), (2, 10.0, 20.0), (3, 10.1, 20.1)]
    assert len(simplify_gps_track(three)) >= 2

    hr = [(1, 140), (2, 140), (3, 140), (4, 150)]
    assert compress_heart_rate_series(hr) == [(1, 140), (3, 140), (4, 150)]

    assert json.loads(build_status_event("inactive")) == {"type": "status", "status": "inactive"}

    ts = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
    events = [
        json.loads(e)
        for e in build_telemetry_events(
            previous_status="inactive",
            new_status="active",
            gps_points=[(1000, 48.85, 2.35)],
            hr_points=[(1000, 155)],
            last_telemetry_at=ts,
            wearable_battery_pct=88,
            phone_battery_pct=None,
        )
    ]
    assert events == [
        {"type": "status", "status": "active"},
        {"type": "gps", "timestamp": 1000, "lat": 48.85, "lon": 2.35},
        {"type": "hr", "timestamp": 1000, "bpm": 155},
        {
            "type": "battery",
            "timestamp": int(ts.timestamp() * 1000),
            "wearable_battery_pct": 88,
            "phone_battery_pct": None,
        },
    ]


async def test_append_race_telemetry_uses_atomic_jsonb_concatenation():
    captured_stmt = {}
    now = datetime.now(UTC)

    class _Row:
        status = RaceStatus.ACTIVE.value
        last_telemetry_at = now

    class _Result:
        def first(self):
            return _Row()

    async def fake_execute(stmt):
        captured_stmt["sql"] = str(stmt.compile(dialect=postgresql.dialect()))
        return _Result()

    fake_db = AsyncMock()
    fake_db.execute = fake_execute

    res = await crud_race.append_race_telemetry(
        db=fake_db,
        race_uid=uuid.uuid4(),
        new_gps=[(1000, 48.85, 2.35)],
        new_hr=[(1000, 150)],
        wearable_battery_pct=88,
    )

    assert res == (RaceStatus.ACTIVE.value, now)
    sql = captured_stmt["sql"]
    assert "UPDATE races SET" in sql
    assert "||" in sql
    assert "CASE WHEN" in sql
    assert "RETURNING races.status, races.last_telemetry_at" in sql


async def test_deactivate_timed_out_races_returns_uids_in_single_query():
    uid1, uid2 = uuid.uuid4(), uuid.uuid4()
    captured = {}

    class _Result:
        def scalars(self):
            return self

        def all(self):
            return [uid1, uid2]

    async def fake_execute(stmt):
        captured["sql"] = str(stmt.compile(dialect=postgresql.dialect()))
        return _Result()

    fake_db = AsyncMock()
    fake_db.execute = fake_execute

    uids = await crud_race.deactivate_timed_out_races(fake_db, timeout_seconds=900)
    assert uids == [uid1, uid2]
    assert "UPDATE races SET status" in captured["sql"]
    assert "RETURNING races.uid" in captured["sql"]
    fake_db.commit.assert_awaited_once()


async def test_claim_pending_cheers_atomic_lock_and_order():
    t1 = datetime.now(UTC) - timedelta(seconds=10)
    t2 = datetime.now(UTC)
    c2 = CheerMessage(
        id=uuid.uuid4(),
        race_uid=uuid.uuid4(),
        sender_name="B",
        timestamp=t2,
        is_delivered=True,
    )
    c1 = CheerMessage(
        id=uuid.uuid4(),
        race_uid=c2.race_uid,
        sender_name="A",
        timestamp=t1,
        is_delivered=True,
    )

    captured = {}

    class _Result:
        def scalars(self):
            return self

        def all(self):
            return [c2, c1]

    async def fake_execute(stmt):
        captured["sql"] = str(stmt.compile(dialect=postgresql.dialect()))
        return _Result()

    fake_db = AsyncMock()
    fake_db.execute = fake_execute

    cheers = await crud_cheer.claim_pending_cheers(fake_db, c2.race_uid)
    assert [c.sender_name for c in cheers] == ["A", "B"]
    assert "FOR UPDATE SKIP LOCKED" in captured["sql"]
    assert "RETURNING" in captured["sql"]


async def test_put_race_accepts_partial_update_and_delete_unlinks_audio(monkeypatch):
    owner_uid = uuid.uuid4()
    race_uid = uuid.uuid4()
    race_meta = Race(uid=race_uid, user_uid=owner_uid, status=RaceStatus.INACTIVE.value)
    updated = Race(
        uid=race_uid,
        slug="renamed",
        name="Renamed",
        status=RaceStatus.INACTIVE.value,
        user_uid=owner_uid,
        route=[],
    )

    audio_file = get_cheer_audio_dir() / f"{race_uid}_clip.opus"
    audio_file.write_bytes(b"audio-bytes")

    app.dependency_overrides[get_db_session] = lambda: AsyncMock()
    app.dependency_overrides[get_current_user] = lambda: User(
        uid=owner_uid,
        username="Owner",
        email="owner@example.com",
        hashed_password="x",
        is_active=True,
    )
    monkeypatch.setattr(crud_race, "get_race_metadata", AsyncMock(return_value=race_meta))
    monkeypatch.setattr(crud_race, "update_race", AsyncMock(return_value=updated))
    monkeypatch.setattr(
        crud_cheer,
        "list_cheer_audio_filenames",
        AsyncMock(return_value=[audio_file.name]),
    )
    monkeypatch.setattr(crud_race, "delete_race", AsyncMock(return_value=True))

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        put_resp = await client.put(f"/api/race/{race_uid}", json={"name": "Renamed"})
        del_resp = await client.delete(f"/api/race/{race_uid}")

    assert put_resp.status_code == 200
    assert put_resp.json()["name"] == "Renamed"
    assert del_resp.status_code == 204
    assert not audio_file.exists()


async def test_owned_race_dependency_rejects_missing_and_non_owner(monkeypatch):
    owner_uid = uuid.uuid4()
    other_uid = uuid.uuid4()
    race_uid = uuid.uuid4()

    app.dependency_overrides[get_db_session] = lambda: AsyncMock()
    app.dependency_overrides[get_current_user] = lambda: User(
        uid=other_uid,
        username="Other",
        email="other@example.com",
        hashed_password="x",
        is_active=True,
    )

    monkeypatch.setattr(crud_race, "get_race_metadata", AsyncMock(return_value=None))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        missing = await client.delete(f"/api/race/{race_uid}")
    assert missing.status_code == 404

    race_meta = Race(uid=race_uid, user_uid=owner_uid, status=RaceStatus.INACTIVE.value)
    monkeypatch.setattr(crud_race, "get_race_metadata", AsyncMock(return_value=race_meta))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        forbidden = await client.delete(f"/api/race/{race_uid}")
    assert forbidden.status_code == 403


async def test_delete_race_gpx_clears_route_for_owner_and_rejects_non_owner(monkeypatch):
    owner_uid = uuid.uuid4()
    other_uid = uuid.uuid4()
    race_uid = uuid.uuid4()
    race_meta = Race(uid=race_uid, user_uid=owner_uid, status=RaceStatus.INACTIVE.value)
    cleared = Race(
        uid=race_uid,
        slug="city-run",
        name="City Run",
        status=RaceStatus.INACTIVE.value,
        user_uid=owner_uid,
        route=[],
    )

    mock_db = AsyncMock()
    mock_update_route = AsyncMock(return_value=cleared)
    app.dependency_overrides[get_db_session] = lambda: mock_db
    app.dependency_overrides[get_current_user] = lambda: User(
        uid=owner_uid,
        username="Owner",
        email="owner@example.com",
        hashed_password="x",
        is_active=True,
    )
    monkeypatch.setattr(crud_race, "get_race_metadata", AsyncMock(return_value=race_meta))
    monkeypatch.setattr(crud_race, "update_race_route", mock_update_route)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        owner_resp = await client.delete(f"/api/race/{race_uid}/gpx")

    assert owner_resp.status_code == 200
    assert owner_resp.json()["route"] == []
    mock_update_route.assert_awaited_once_with(db=mock_db, race_uid=race_uid, route=[])

    app.dependency_overrides[get_current_user] = lambda: User(
        uid=other_uid,
        username="Other",
        email="other@example.com",
        hashed_password="x",
        is_active=True,
    )
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        non_owner_resp = await client.delete(f"/api/race/{race_uid}/gpx")

    assert non_owner_resp.status_code == 403
