import io
import uuid
from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException, UploadFile
from httpx import ASGITransport, AsyncClient

from app.api.deps import get_current_user
from app.core.config import settings
from app.core.database import get_db_session
from app.crud import cheer as crud_cheer
from app.crud import race as crud_race
from app.lib.audio import (
    AudioDurationExceededError,
    get_cheer_audio_dir,
    inspect_audio_bytes,
    resolve_cheer_audio_path,
)
from app.lib.files import read_upload_within_limit
from app.lib.gpx import extract_route_from_gpx, is_gpx_filename
from app.main import app
from app.models.cheer import CheerMessage
from app.models.race import Race, RaceStatus
from app.models.user import User
from tests.conftest import make_ogg_opus_bytes, make_wav_bytes


async def test_read_upload_within_limit_aborts_when_exceeded():
    upload = UploadFile(file=io.BytesIO(b"x" * 2048), filename="test.bin")
    with pytest.raises(HTTPException) as exc_info:
        await read_upload_within_limit(upload, max_bytes=1024, chunk_size=512)
    assert exc_info.value.status_code == 413


def test_inspect_audio_bytes_accepts_ogg_opus_and_rejects_other_codecs():
    opus_ok = make_ogg_opus_bytes(duration_seconds=1.0)
    ext, media_type = inspect_audio_bytes(opus_ok, max_duration=30.0)
    assert ext == ".opus"
    assert media_type == "audio/ogg"

    with pytest.raises(AudioDurationExceededError):
        inspect_audio_bytes(opus_ok, max_duration=0.5)

    wav_bytes = make_wav_bytes(duration_seconds=1.0)
    with pytest.raises(ValueError, match="Ogg/Opus"):
        inspect_audio_bytes(wav_bytes, max_duration=30.0)

    with pytest.raises(ValueError):
        inspect_audio_bytes(b"not audio at all", max_duration=30.0)


def test_resolve_cheer_audio_path_containment_and_legacy_compatibility():
    storage_dir = get_cheer_audio_dir()
    resolved = resolve_cheer_audio_path("uploads/cheer_recordings/abc.opus")
    assert resolved == (storage_dir / "abc.opus").resolve()

    traversal = resolve_cheer_audio_path("../../etc/passwd")
    assert traversal == (storage_dir / "passwd").resolve()
    assert traversal.is_relative_to(storage_dir)
    assert resolve_cheer_audio_path("") is None


def test_gpx_helpers():
    assert is_gpx_filename("Track.GPX") is True
    assert is_gpx_filename("Track.txt") is False
    assert is_gpx_filename(None) is False

    valid_gpx = (
        b'<?xml version="1.0" encoding="UTF-8"?>'
        b'<gpx version="1.1"><trk><trkseg>'
        b'<trkpt lat="48.8566" lon="2.3522"/>'
        b"</trkseg></trk></gpx>"
    )
    route = extract_route_from_gpx(valid_gpx, max_points=10)
    assert route == [{"latitude": 48.8566, "longitude": 2.3522}]


async def test_post_audio_cheer_validates_defaults_to_supporter_and_cleans_up(monkeypatch):
    race_uid = uuid.uuid4()
    app.dependency_overrides[get_db_session] = lambda: AsyncMock()
    monkeypatch.setattr(crud_race, "race_exists", AsyncMock(return_value=True))

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        bad_resp = await client.post(
            f"/api/race/{race_uid}/cheers/audio",
            files={"file": ("evil.exe", b"MZ-not-audio", "application/octet-stream")},
            data={"sender_name": "Fan"},
        )
        wav_resp = await client.post(
            f"/api/race/{race_uid}/cheers/audio",
            files={"file": ("cheer.wav", make_wav_bytes(1.0), "audio/wav")},
            data={"sender_name": "Fan"},
        )
    assert bad_resp.status_code == 400
    assert bad_resp.json()["detail"] == "Invalid or unsupported audio file"
    assert bad_resp.json()["code"] == "INVALID_AUDIO_FILE"
    assert wav_resp.status_code == 400
    assert wav_resp.json()["detail"] == "Invalid or unsupported audio file"
    assert wav_resp.json()["code"] == "INVALID_AUDIO_FILE"

    monkeypatch.setattr(settings, "cheer_audio_max_file_size_bytes", 1024)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        big_resp = await client.post(
            f"/api/race/{race_uid}/cheers/audio",
            files={"file": ("cheer.opus", b"0" * 2048, "audio/ogg")},
        )
    assert big_resp.status_code == 413

    monkeypatch.setattr(settings, "cheer_audio_max_file_size_bytes", 500 * 1024)
    monkeypatch.setattr(crud_cheer, "create_cheer", AsyncMock(side_effect=RuntimeError("db down")))
    opus_bytes = make_ogg_opus_bytes(duration_seconds=1.0)
    with pytest.raises(RuntimeError):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            await client.post(
                f"/api/race/{race_uid}/cheers/audio",
                files={"file": ("cheer.opus", opus_bytes, "audio/ogg")},
                data={"sender_name": "Fan"},
            )
    assert list(get_cheer_audio_dir().iterdir()) == []

    async def fake_create_cheer(db, race_uid, sender_name, message_text=None, filename=None):
        return CheerMessage(
            id=uuid.uuid4(),
            race_uid=race_uid,
            sender_name=sender_name,
            filename=filename,
            timestamp=datetime.now(UTC),
            is_delivered=False,
        )

    monkeypatch.setattr(crud_cheer, "create_cheer", fake_create_cheer)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        ok_resp = await client.post(
            f"/api/race/{race_uid}/cheers/audio",
            files={"file": ("cheer.ogg", opus_bytes, "audio/ogg")},
            data={"sender_name": "   "},
        )
    assert ok_resp.status_code == 201
    assert ok_resp.json()["sender_name"] == "Supporter"
    assert ok_resp.json()["audio_url"] == f"/api/race/{race_uid}/cheers/audio/{ok_resp.json()['id']}"
    saved_files = list(get_cheer_audio_dir().iterdir())
    assert len(saved_files) == 1
    assert saved_files[0].suffix == ".opus"


async def test_download_audio_cheer_enforces_ownership_and_streams(monkeypatch):
    owner_uid = uuid.uuid4()
    other_uid = uuid.uuid4()
    race_uid = uuid.uuid4()
    cheer_id = uuid.uuid4()

    audio_path = get_cheer_audio_dir() / f"{race_uid}_{cheer_id}.opus"
    audio_path.write_bytes(make_ogg_opus_bytes(1.0))

    race_meta = Race(uid=race_uid, user_uid=owner_uid, status=RaceStatus.ACTIVE.value)
    cheer = CheerMessage(
        id=cheer_id,
        race_uid=race_uid,
        sender_name="Fan",
        filename=audio_path.name,
        timestamp=datetime.now(UTC),
        is_delivered=False,
    )

    app.dependency_overrides[get_db_session] = lambda: AsyncMock()
    monkeypatch.setattr(crud_race, "get_race_metadata", AsyncMock(return_value=race_meta))
    monkeypatch.setattr(crud_cheer, "get_race_cheer", AsyncMock(return_value=cheer))

    app.dependency_overrides[get_current_user] = lambda: User(
        uid=other_uid, username="Other", email="o@example.com", hashed_password="x", is_active=True
    )
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        forbidden = await client.get(f"/api/race/{race_uid}/cheers/audio/{cheer_id}")
    assert forbidden.status_code == 403

    app.dependency_overrides[get_current_user] = lambda: User(
        uid=owner_uid, username="Owner", email="owner@example.com", hashed_password="x", is_active=True
    )
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        allowed = await client.get(f"/api/race/{race_uid}/cheers/audio/{cheer_id}")
    assert allowed.status_code == 200
    assert allowed.headers["content-type"].startswith("audio/ogg")


async def test_gpx_upload_validation_and_xxe_rejection(monkeypatch):
    owner_uid = uuid.uuid4()
    race_uid = uuid.uuid4()
    race_meta = Race(uid=race_uid, user_uid=owner_uid, status=RaceStatus.INACTIVE.value)

    app.dependency_overrides[get_db_session] = lambda: AsyncMock()
    app.dependency_overrides[get_current_user] = lambda: User(
        uid=owner_uid, username="Owner", email="owner@example.com", hashed_password="x", is_active=True
    )
    monkeypatch.setattr(crud_race, "get_race_metadata", AsyncMock(return_value=race_meta))

    xxe_gpx = b'<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><gpx/>'
    valid_gpx = (
        b'<?xml version="1.0" encoding="UTF-8"?>'
        b'<gpx version="1.1"><trk><trkseg>'
        b'<trkpt lat="48.8566" lon="2.3522"/>'
        b'<trkpt lat="48.8570" lon="2.3530"/>'
        b"</trkseg></trk></gpx>"
    )

    updated_race = Race(
        uid=race_uid,
        slug="city-10k",
        name="City 10K",
        status=RaceStatus.INACTIVE.value,
        user_uid=owner_uid,
        route=[
            {"latitude": 48.8566, "longitude": 2.3522},
            {"latitude": 48.8570, "longitude": 2.3530},
        ],
    )
    monkeypatch.setattr(crud_race, "update_race_route", AsyncMock(return_value=updated_race))

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        xxe_resp = await client.post(
            f"/api/race/{race_uid}/gpx",
            files={"file": ("route.GPX", xxe_gpx, "application/gpx+xml")},
        )
        ok_resp = await client.post(
            f"/api/race/{race_uid}/gpx",
            files={"file": ("route.GPX", valid_gpx, "application/gpx+xml")},
        )

    assert xxe_resp.status_code == 400
    assert ok_resp.status_code == 200
    assert len(ok_resp.json()["route"]) == 2
