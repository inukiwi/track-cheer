import json
import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError
from sqlalchemy.dialects import postgresql

from app.api import race as race_api
from app.api.deps import get_current_user
from app.core.database import get_db_session
from app.crud import cheer as crud_cheer
from app.crud import race as crud_race
from app.crud.race import (
    RaceTelemetrySnapshot,
    TelemetryIngestResult,
    TelemetrySequenceConflictError,
)
from app.lib.audio import get_cheer_audio_dir
from app.lib.telemetry import (
    build_status_event,
    build_telemetry_events,
    compute_sequence_gaps,
    normalize_telemetry_batch,
)
from app.main import app
from app.models.cheer import CheerMessage
from app.models.race import Race, RaceSessionType, RaceStatus
from app.models.user import User
from app.schemas.race import (
    RaceCreate,
    RaceTelemetryPayload,
    RaceUpdate,
    TelemetrySessionSyncState,
    TelemetrySyncResponse,
)


def test_telemetry_schema_validation_bounds():
    batch_id = uuid.uuid4()
    ok = RaceTelemetryPayload(
        batch_id=batch_id,
        client_session_id="run-1",
        seq=1,
        gps_data=[(1000, 48.85, 2.35)],
        hr_data=[(1000, 155)],
        wearable_battery_pct=90,
        phone_battery_pct=75,
        acked_cheer_ids=[uuid.uuid4()],
    )
    assert len(ok.gps_data) == 1
    assert ok.batch_id == batch_id
    assert ok.seq == 1

    with pytest.raises(ValidationError):
        RaceTelemetryPayload(gps_data=[(1000, 48.85, 2.35)])

    with pytest.raises(ValidationError):
        RaceTelemetryPayload(
            batch_id=batch_id,
            client_session_id="   ",
            seq=1,
        )

    with pytest.raises(ValidationError):
        RaceTelemetryPayload(
            batch_id=batch_id,
            client_session_id="run-1",
            seq=0,
        )

    with pytest.raises(ValidationError):
        RaceTelemetryPayload(
            batch_id=batch_id,
            client_session_id="run-1",
            seq=1,
            gps_data=[(1000, 95.0, 2.35)],
        )

    with pytest.raises(ValidationError):
        RaceTelemetryPayload(
            batch_id=batch_id,
            client_session_id="run-1",
            seq=1,
            gps_data=[(1000, float("nan"), 2.35)],
        )

    with pytest.raises(ValidationError):
        RaceTelemetryPayload(
            batch_id=batch_id,
            client_session_id="run-1",
            seq=1,
            hr_data=[(1000, 350)],
        )


def test_telemetry_lib_lossless_normalization_gaps_and_event_serialization():
    # Preserves collinear GPS and flat HR; deduplicates identical timestamps last-write-wins
    gps_in = [
        (3000, 48.852, 2.352),
        (1000, 48.850, 2.350),
        (2000, 48.851, 2.351),
        (2000, 48.8515, 2.3515),
    ]
    hr_in = [(3000, 140), (1000, 140), (2000, 140), (2000, 142)]
    norm_gps, norm_hr = normalize_telemetry_batch(gps_in, hr_in)
    assert norm_gps == [
        (1000, 48.850, 2.350),
        (2000, 48.8515, 2.3515),
        (3000, 48.852, 2.352),
    ]
    assert norm_hr == [(1000, 140), (2000, 142), (3000, 140)]

    assert compute_sequence_gaps([]) == (0, [], False)
    assert compute_sequence_gaps([1, 2, 3]) == (3, [], False)
    assert compute_sequence_gaps([2, 4]) == (0, [1, 3], False)
    assert compute_sequence_gaps([1, 2, 5, 6]) == (2, [3, 4], False)
    assert compute_sequence_gaps([1, 10], max_missing=3) == (1, [2, 3, 4], True)

    assert json.loads(build_status_event("inactive")) == {"type": "status", "status": "inactive"}

    ts = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
    events = [
        json.loads(e)
        for e in build_telemetry_events(
            previous_status="inactive",
            new_status="active",
            gps_points=[(1000, 48.85, 2.35), (2000, 48.86, 2.36)],
            hr_points=[(1000, 155), (2000, 158)],
            last_telemetry_at=ts,
            wearable_battery_pct=88,
            phone_battery_pct=None,
            chunk_size=1,
        )
    ]
    assert events == [
        {"type": "status", "status": "active"},
        {"type": "gps_batch", "points": [[1000, 48.85, 2.35]]},
        {"type": "gps_batch", "points": [[2000, 48.86, 2.36]]},
        {"type": "hr_batch", "points": [[1000, 155]]},
        {"type": "hr_batch", "points": [[2000, 158]]},
        {
            "type": "battery",
            "timestamp": int(ts.timestamp() * 1000),
            "wearable_battery_pct": 88,
            "phone_battery_pct": None,
        },
    ]

    # Empty GPS/HR should not emit empty batch events
    empty_events = [
        json.loads(e)
        for e in build_telemetry_events(
            previous_status="active",
            new_status="active",
            gps_points=[],
            hr_points=[],
            last_telemetry_at=ts,
            wearable_battery_pct=None,
            phone_battery_pct=None,
        )
    ]
    assert empty_events == []


async def test_ingest_race_telemetry_chunks_and_uses_on_conflict_do_nothing(monkeypatch):
    captured_sqls: list[str] = []
    now = datetime.now(UTC)
    batch_id = uuid.uuid4()
    race_uid = uuid.uuid4()

    class _BatchResult:
        def scalar_one_or_none(self):
            return batch_id

    class _GpsInsertResult:
        def __init__(self, rows):
            self._rows = rows

        def all(self):
            return self._rows

    class _HrInsertResult:
        def __init__(self, rows):
            self._rows = rows

        def all(self):
            return self._rows

    class _RaceUpdateResult:
        def first(self):
            return type("_Row", (), {"status": RaceStatus.ACTIVE.value, "last_telemetry_at": now})()

    class _ScalarResult:
        def __init__(self, value):
            self._value = value

        def scalar_one_or_none(self):
            return self._value

    class _SeqResult:
        def scalars(self):
            return self

        def all(self):
            return [1, 3]

    gps_points = [(1000 + i, 48.85, 2.35) for i in range(1005)]
    hr_points = [(1000, 150)]
    gps_chunk_sizes = [1000, 5]
    gps_call_idx = 0

    async def fake_execute(stmt):
        nonlocal gps_call_idx
        sql = str(stmt.compile(dialect=postgresql.dialect()))
        captured_sqls.append(sql)
        if "INSERT INTO telemetry_batches" in sql:
            return _BatchResult()
        if "INSERT INTO race_gps_points" in sql:
            size = gps_chunk_sizes[gps_call_idx]
            offset = 1000 if gps_call_idx == 1 else 0
            gps_call_idx += 1
            rows = [
                type(
                    "_GpsRow",
                    (),
                    {"timestamp": 1000 + offset + i, "latitude": 48.85, "longitude": 2.35},
                )()
                for i in range(size)
            ]
            return _GpsInsertResult(rows)
        if "INSERT INTO race_hr_points" in sql:
            return _HrInsertResult([type("_HrRow", (), {"timestamp": 1000, "bpm": 150})()])
        if "UPDATE races SET" in sql:
            return _RaceUpdateResult()
        if "max(race_gps_points.timestamp)" in sql:
            return _ScalarResult(2004)
        if "max(race_hr_points.timestamp)" in sql:
            return _ScalarResult(1000)
        if "FROM telemetry_batches" in sql:
            return _SeqResult()
        raise AssertionError(f"Unexpected SQL: {sql}")

    fake_db = AsyncMock()
    fake_db.execute = fake_execute
    monkeypatch.setattr(crud_cheer, "ack_cheers", AsyncMock(return_value=1))
    monkeypatch.setattr(crud_cheer, "list_pending_cheers", AsyncMock(return_value=[]))

    result = await crud_race.ingest_race_telemetry(
        db=fake_db,
        race_uid=race_uid,
        batch_id=batch_id,
        client_session_id="watch-1",
        seq=3,
        new_gps=gps_points,
        new_hr=hr_points,
        wearable_battery_pct=88,
        acked_cheer_ids=[uuid.uuid4()],
    )

    assert result is not None
    assert result.duplicate is False
    assert len(result.inserted_gps) == 1005
    assert result.inserted_hr == [(1000, 150)]
    assert result.highest_contiguous_seq == 1
    assert result.missing_seqs == [2]
    assert result.last_gps_timestamp == 2004
    assert result.last_hr_timestamp == 1000
    assert sum("INSERT INTO race_gps_points" in s for s in captured_sqls) == 2
    assert all("ON CONFLICT" in s for s in captured_sqls if s.startswith("INSERT INTO"))
    fake_db.commit.assert_awaited_once()


async def test_ingest_race_telemetry_raises_sequence_conflict():
    from sqlalchemy.exc import IntegrityError

    orig = type("_Orig", (), {"constraint_name": "uq_telemetry_batches_race_session_seq"})()
    exc = IntegrityError("INSERT INTO telemetry_batches", {}, orig)

    fake_db = AsyncMock()
    fake_db.execute = AsyncMock(side_effect=exc)

    with pytest.raises(TelemetrySequenceConflictError):
        await crud_race.ingest_race_telemetry(
            db=fake_db,
            race_uid=uuid.uuid4(),
            batch_id=uuid.uuid4(),
            client_session_id="phone-1",
            seq=2,
            new_gps=[],
            new_hr=[],
        )
    fake_db.rollback.assert_awaited_once()


async def test_submit_telemetry_route_handles_new_duplicate_and_conflict(monkeypatch):
    owner_uid = uuid.uuid4()
    race_uid = uuid.uuid4()
    batch_id = uuid.uuid4()
    cheer_id = uuid.uuid4()
    now = datetime.now(UTC)

    race_meta = Race(uid=race_uid, user_uid=owner_uid, status=RaceStatus.INACTIVE.value)
    pending_cheer = CheerMessage(
        id=cheer_id,
        race_uid=race_uid,
        sender_name="Fan",
        message_text="Keep pushing!",
        timestamp=now,
        is_delivered=False,
    )

    app.dependency_overrides[get_db_session] = lambda: AsyncMock()
    app.dependency_overrides[get_current_user] = lambda: User(
        uid=owner_uid,
        username="Owner",
        email="owner@example.com",
        hashed_password="x",
        is_active=True,
    )
    monkeypatch.setattr(crud_race, "get_race_metadata", AsyncMock(return_value=race_meta))
    mock_broadcast = AsyncMock()
    monkeypatch.setattr(race_api.viewer_hub, "broadcast_batch", mock_broadcast)

    new_result = TelemetryIngestResult(
        status=RaceStatus.ACTIVE.value,
        last_telemetry_at=now,
        duplicate=False,
        inserted_gps=[(1000, 48.85, 2.35)],
        inserted_hr=[(1000, 152)],
        highest_contiguous_seq=1,
        missing_seqs=[],
        missing_seqs_truncated=False,
        last_gps_timestamp=1000,
        last_hr_timestamp=1000,
        pending_cheers=[pending_cheer],
    )
    monkeypatch.setattr(crud_race, "ingest_race_telemetry", AsyncMock(return_value=new_result))

    payload = {
        "batch_id": str(batch_id),
        "client_session_id": "phone-1",
        "seq": 1,
        "gps_data": [[1000, 48.85, 2.35]],
        "hr_data": [[1000, 152]],
        "wearable_battery_pct": 85,
    }
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp_new = await client.post(f"/api/race/{race_uid}/telemetry", json=payload)

    assert resp_new.status_code == 200
    body_new = resp_new.json()
    assert body_new["duplicate"] is False
    assert body_new["gps_inserted"] == 1
    assert body_new["hr_inserted"] == 1
    assert body_new["highest_contiguous_seq"] == 1
    assert len(body_new["pending_messages"]) == 1
    assert body_new["pending_messages"][0]["is_delivered"] is False
    mock_broadcast.assert_awaited_once()

    # Duplicate batch should return 200 OK with duplicate=True and skip WS broadcast
    mock_broadcast.reset_mock()
    dup_result = TelemetryIngestResult(
        status=RaceStatus.ACTIVE.value,
        last_telemetry_at=now,
        duplicate=True,
        inserted_gps=[],
        inserted_hr=[],
        highest_contiguous_seq=1,
        missing_seqs=[],
        missing_seqs_truncated=False,
        last_gps_timestamp=1000,
        last_hr_timestamp=1000,
        pending_cheers=[pending_cheer],
    )
    monkeypatch.setattr(crud_race, "ingest_race_telemetry", AsyncMock(return_value=dup_result))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp_dup = await client.post(f"/api/race/{race_uid}/telemetry", json=payload)

    assert resp_dup.status_code == 200
    assert resp_dup.json()["duplicate"] is True
    assert resp_dup.json()["gps_inserted"] == 0
    mock_broadcast.assert_not_awaited()

    # Sequence conflict returns 409 TELEMETRY_SEQUENCE_CONFLICT
    monkeypatch.setattr(
        crud_race,
        "ingest_race_telemetry",
        AsyncMock(side_effect=TelemetrySequenceConflictError("conflict")),
    )
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp_conflict = await client.post(f"/api/race/{race_uid}/telemetry", json=payload)

    assert resp_conflict.status_code == 409
    assert resp_conflict.json()["code"] == "TELEMETRY_SEQUENCE_CONFLICT"


async def test_live_and_sync_and_cheer_ack_endpoints(monkeypatch):
    owner_uid = uuid.uuid4()
    race_uid = uuid.uuid4()
    cheer_id = uuid.uuid4()
    now = datetime.now(UTC)
    race_meta = Race(uid=race_uid, user_uid=owner_uid, status=RaceStatus.ACTIVE.value)

    app.dependency_overrides[get_db_session] = lambda: AsyncMock()
    app.dependency_overrides[get_current_user] = lambda: User(
        uid=owner_uid,
        username="Owner",
        email="owner@example.com",
        hashed_password="x",
        is_active=True,
    )
    monkeypatch.setattr(crud_race, "get_race_metadata", AsyncMock(return_value=race_meta))

    mock_get_telemetry = AsyncMock(
        return_value=RaceTelemetrySnapshot(
            gps_data=[(2000, 48.86, 2.36)],
            hr_data=[(2000, 155)],
            wearable_battery_pct=80,
            phone_battery_pct=70,
            total_gps_count=2,
            total_hr_count=2,
        )
    )
    monkeypatch.setattr(crud_race, "get_race_telemetry", mock_get_telemetry)

    mock_sync = AsyncMock(
        return_value=TelemetrySyncResponse(
            race_uid=race_uid,
            status=RaceStatus.ACTIVE,
            last_telemetry_at=now,
            gps_count=2,
            hr_count=2,
            last_gps_timestamp=2000,
            last_hr_timestamp=2000,
            sessions=[
                TelemetrySessionSyncState(
                    client_session_id="watch-1",
                    batch_count=2,
                    max_seq=3,
                    highest_contiguous_seq=1,
                    missing_seqs=[2],
                    missing_seqs_truncated=False,
                )
            ],
        )
    )
    monkeypatch.setattr(crud_race, "get_telemetry_sync_state", mock_sync)

    cheer_obj = CheerMessage(
        id=cheer_id,
        race_uid=race_uid,
        sender_name="Fan",
        message_text="Go!",
        timestamp=now,
        is_delivered=False,
    )
    monkeypatch.setattr(crud_cheer, "list_pending_cheers", AsyncMock(return_value=[cheer_obj]))
    mock_ack = AsyncMock(return_value=1)
    monkeypatch.setattr(crud_cheer, "ack_cheers", mock_ack)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        live_resp = await client.get(
            f"/api/race/{race_uid}/live",
            params={"since_gps_ts": 1000, "since_hr_ts": 1000},
        )
        sync_resp = await client.get(
            f"/api/race/{race_uid}/telemetry/sync",
            params={"client_session_id": "watch-1"},
        )
        cheers_resp = await client.get(f"/api/races/{race_uid}/cheers/")
        ack_resp = await client.post(
            f"/api/races/{race_uid}/cheers/ack",
            json={"cheer_ids": [str(cheer_id)]},
        )

    assert live_resp.status_code == 200
    assert live_resp.json()["total_gps_count"] == 2
    assert mock_get_telemetry.await_args.kwargs["since_gps_ts"] == 1000
    assert mock_get_telemetry.await_args.kwargs["since_hr_ts"] == 1000

    assert sync_resp.status_code == 200
    assert sync_resp.json()["sessions"][0]["missing_seqs"] == [2]

    assert cheers_resp.status_code == 200
    assert cheers_resp.json()[0]["is_delivered"] is False

    assert ack_resp.status_code == 200
    assert ack_resp.json() == {"acked_count": 1}


async def test_list_pending_and_ack_cheers_crud():
    t1 = datetime.now(UTC) - timedelta(seconds=10)
    t2 = datetime.now(UTC)
    race_uid = uuid.uuid4()
    c1 = CheerMessage(
        id=uuid.uuid4(),
        race_uid=race_uid,
        sender_name="A",
        timestamp=t1,
        is_delivered=False,
    )
    c2 = CheerMessage(
        id=uuid.uuid4(),
        race_uid=race_uid,
        sender_name="B",
        timestamp=t2,
        is_delivered=False,
    )

    captured: list[str] = []

    class _ListResult:
        def scalars(self):
            return self

        def all(self):
            return [c1, c2]

    class _AckResult:
        def scalars(self):
            return self

        def all(self):
            return [c1.id, c2.id]

    async def fake_execute(stmt):
        sql = str(stmt.compile(dialect=postgresql.dialect()))
        captured.append(sql)
        if sql.startswith("SELECT"):
            return _ListResult()
        return _AckResult()

    fake_db = AsyncMock()
    fake_db.execute = fake_execute

    cheers = await crud_cheer.list_pending_cheers(fake_db, race_uid)
    assert [c.sender_name for c in cheers] == ["A", "B"]
    assert "ORDER BY cheer_messages.timestamp ASC" in captured[0]
    fake_db.commit.assert_not_awaited()

    acked = await crud_cheer.ack_cheers(fake_db, race_uid, [c1.id, c1.id, c2.id])
    assert acked == 2
    assert "UPDATE cheer_messages SET is_delivered" in captured[1]
    fake_db.commit.assert_awaited_once()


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


def test_race_scheduled_start_schema_normalization_and_validation():
    created = RaceCreate(name="City Marathon", scheduled_start_at="2026-10-18T09:30:00+02:00")
    assert created.scheduled_start_at == datetime(2026, 10, 18, 7, 30, tzinfo=UTC)

    created_none = RaceCreate(name="City Marathon")
    assert created_none.scheduled_start_at is None

    updated = RaceUpdate(scheduled_start_at="2026-10-18T08:00:00Z")
    assert updated.scheduled_start_at == datetime(2026, 10, 18, 8, 0, tzinfo=UTC)

    cleared = RaceUpdate(scheduled_start_at=None)
    assert "scheduled_start_at" in cleared.model_fields_set
    assert cleared.scheduled_start_at is None

    with pytest.raises(ValidationError):
        RaceCreate(name="Naive Start", scheduled_start_at="2026-10-18T09:30:00")

    with pytest.raises(ValidationError):
        RaceUpdate(scheduled_start_at="2026-10-18T09:30:00")


async def test_post_race_with_and_without_scheduled_start(monkeypatch):
    owner_uid = uuid.uuid4()
    captured_payloads: list[RaceCreate] = []

    async def fake_create_race(db, race_data: RaceCreate, user_uid=None):
        captured_payloads.append(race_data)
        return Race(
            uid=uuid.uuid4(),
            slug="city-marathon",
            name=race_data.name,
            status=RaceStatus.INACTIVE.value,
            scheduled_start_at=race_data.scheduled_start_at,
            user_uid=user_uid,
            route=[],
        )

    app.dependency_overrides[get_db_session] = lambda: AsyncMock()
    app.dependency_overrides[get_current_user] = lambda: User(
        uid=owner_uid,
        username="Owner",
        email="owner@example.com",
        hashed_password="x",
        is_active=True,
    )
    monkeypatch.setattr(crud_race, "create_race", fake_create_race)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        with_schedule = await client.post(
            "/api/race/",
            json={
                "name": "City Marathon",
                "scheduled_start_at": "2026-10-18T09:30:00+02:00",
            },
        )
        without_schedule = await client.post(
            "/api/race/",
            json={"name": "Unscheduled Run"},
        )

    assert with_schedule.status_code == 201
    assert with_schedule.json()["scheduled_start_at"] == "2026-10-18T07:30:00Z"
    assert captured_payloads[0].scheduled_start_at == datetime(2026, 10, 18, 7, 30, tzinfo=UTC)

    assert without_schedule.status_code == 201
    assert without_schedule.json()["scheduled_start_at"] is None
    assert captured_payloads[1].scheduled_start_at is None


async def test_crud_update_race_preserves_and_clears_scheduled_start(monkeypatch):
    race_uid = uuid.uuid4()
    captured_sqls: list[str] = []
    captured_params: list[dict] = []

    class _UpdateResult:
        def scalar_one_or_none(self):
            return race_uid

    async def fake_execute(stmt):
        compiled = stmt.compile(dialect=postgresql.dialect())
        captured_sqls.append(str(compiled))
        captured_params.append(dict(compiled.params))
        return _UpdateResult()

    fake_db = AsyncMock()
    fake_db.execute = fake_execute
    monkeypatch.setattr(
        crud_race,
        "get_race",
        AsyncMock(
            return_value=Race(
                uid=race_uid,
                slug="city-run",
                name="City Run",
                status=RaceStatus.INACTIVE.value,
                route=[],
            )
        ),
    )

    scheduled_dt = datetime(2026, 10, 18, 7, 30, tzinfo=UTC)
    await crud_race.update_race(fake_db, race_uid, RaceUpdate(scheduled_start_at=scheduled_dt))
    await crud_race.update_race(fake_db, race_uid, RaceUpdate(scheduled_start_at=None))
    await crud_race.update_race(fake_db, race_uid, RaceUpdate(name="Renamed"))

    assert "scheduled_start_at" in captured_sqls[0]
    assert scheduled_dt in captured_params[0].values()

    assert "scheduled_start_at" in captured_sqls[1]
    assert None in captured_params[1].values()

    assert "scheduled_start_at" not in captured_sqls[2]
    assert "name" in captured_sqls[2]


async def test_put_race_sets_and_clears_scheduled_start(monkeypatch):
    owner_uid = uuid.uuid4()
    race_uid = uuid.uuid4()
    race_meta = Race(uid=race_uid, user_uid=owner_uid, status=RaceStatus.INACTIVE.value)
    captured_updates: list[RaceUpdate] = []

    async def fake_update_race(db, race_uid, race_data: RaceUpdate):
        captured_updates.append(race_data)
        return Race(
            uid=race_uid,
            slug="city-run",
            name="City Run",
            status=RaceStatus.INACTIVE.value,
            scheduled_start_at=race_data.scheduled_start_at,
            user_uid=owner_uid,
            route=[],
        )

    app.dependency_overrides[get_db_session] = lambda: AsyncMock()
    app.dependency_overrides[get_current_user] = lambda: User(
        uid=owner_uid,
        username="Owner",
        email="owner@example.com",
        hashed_password="x",
        is_active=True,
    )
    monkeypatch.setattr(crud_race, "get_race_metadata", AsyncMock(return_value=race_meta))
    monkeypatch.setattr(crud_race, "update_race", fake_update_race)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        set_resp = await client.put(
            f"/api/race/{race_uid}",
            json={"scheduled_start_at": "2026-10-18T09:30:00+02:00"},
        )
        clear_resp = await client.put(
            f"/api/race/{race_uid}",
            json={"scheduled_start_at": None},
        )

    assert set_resp.status_code == 200
    assert set_resp.json()["scheduled_start_at"] == "2026-10-18T07:30:00Z"
    assert captured_updates[0].scheduled_start_at == datetime(2026, 10, 18, 7, 30, tzinfo=UTC)

    assert clear_resp.status_code == 200
    assert clear_resp.json()["scheduled_start_at"] is None
    assert "scheduled_start_at" in captured_updates[1].model_fields_set
    assert captured_updates[1].scheduled_start_at is None


def test_practice_session_create_schema_defaults_and_rejects_schedule():
    default_practice = RaceCreate(session_type=RaceSessionType.PRACTICE)
    assert default_practice.session_type == RaceSessionType.PRACTICE
    assert default_practice.name == "Practice Session"
    assert default_practice.scheduled_start_at is None

    named_practice = RaceCreate(session_type=RaceSessionType.PRACTICE, name="  Track Intervals  ")
    assert named_practice.name == "Track Intervals"

    with pytest.raises(ValidationError):
        RaceCreate(
            session_type=RaceSessionType.PRACTICE,
            name="Scheduled Practice",
            scheduled_start_at="2026-10-18T09:30:00+02:00",
        )


async def test_post_and_put_practice_session_reject_schedule_and_allow_optional_name(monkeypatch):
    owner_uid = uuid.uuid4()
    race_uid = uuid.uuid4()
    captured: list[RaceCreate] = []

    async def fake_create_race(db, race_data: RaceCreate, user_uid=None):
        captured.append(race_data)
        return Race(
            uid=race_uid,
            slug="practice-session",
            name=race_data.name or "Practice Session",
            session_type=race_data.session_type.value,
            status=RaceStatus.INACTIVE.value,
            user_uid=user_uid,
            route=[],
        )

    app.dependency_overrides[get_db_session] = lambda: AsyncMock()
    app.dependency_overrides[get_current_user] = lambda: User(
        uid=owner_uid,
        username="Owner",
        email="owner@example.com",
        hashed_password="x",
        is_active=True,
    )
    monkeypatch.setattr(crud_race, "create_race", fake_create_race)
    monkeypatch.setattr(
        crud_race,
        "get_race_metadata",
        AsyncMock(
            return_value=Race(
                uid=race_uid,
                user_uid=owner_uid,
                status=RaceStatus.INACTIVE.value,
                session_type=RaceSessionType.PRACTICE.value,
            )
        ),
    )

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        create_resp = await client.post("/api/race/", json={"session_type": "practice"})
        bad_create = await client.post(
            "/api/race/",
            json={
                "session_type": "practice",
                "scheduled_start_at": "2026-10-18T09:30:00Z",
            },
        )
        bad_put = await client.put(
            f"/api/race/{race_uid}",
            json={"scheduled_start_at": "2026-10-18T09:30:00Z"},
        )

    assert create_resp.status_code == 201
    assert create_resp.json()["session_type"] == "practice"
    assert create_resp.json()["name"] == "Practice Session"
    assert captured[0].session_type == RaceSessionType.PRACTICE
    assert bad_create.status_code == 422
    assert bad_put.status_code == 422
    assert bad_put.json()["code"] == "VALIDATION_ERROR"
