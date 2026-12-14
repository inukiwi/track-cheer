import io
import os
import struct
import tempfile
import wave
from pathlib import Path

import pytest

# Configure deterministic test environment before importing app modules.
_TEST_UPLOAD_DIR = tempfile.mkdtemp(prefix="track_cheer_test_uploads_")
os.environ["POSTGRES_USER"] = "test_user"
os.environ["POSTGRES_PASSWORD"] = "test_password"
os.environ["POSTGRES_DB"] = "test_db"
os.environ["POSTGRES_HOST"] = "localhost"
os.environ["POSTGRES_PORT"] = "5432"
os.environ["SECRET_KEY"] = "test-secret-key-at-least-32-characters-long"
os.environ["DEBUG"] = "false"
os.environ["ENABLE_DOCS"] = "false"
os.environ["ALLOW_REGISTRATION"] = "true"
os.environ["EMAIL_ENABLED"] = "false"
os.environ["RATE_LIMIT_ENABLED"] = "true"
os.environ["UPLOAD_DIR"] = _TEST_UPLOAD_DIR

from app.core.config import settings  # noqa: E402
from app.core.rate_limit import rate_limiter  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(autouse=True)
def reset_state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Reset rate limiter, dependency overrides, and upload dir per test."""
    rate_limiter.reset()
    app.dependency_overrides.clear()
    upload_dir = tmp_path / "uploads"
    (upload_dir / "cheer_recordings").mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(settings, "upload_dir", str(upload_dir))
    yield
    app.dependency_overrides.clear()
    rate_limiter.reset()


def make_wav_bytes(duration_seconds: float = 1.0, sample_rate: int = 8000) -> bytes:
    """Generate valid PCM WAV bytes of exact duration using Python's stdlib wave module."""
    buf = io.BytesIO()
    frame_count = int(duration_seconds * sample_rate)
    with wave.open(buf, "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(sample_rate)
        wav_file.writeframes(b"\x00\x00" * frame_count)
    return buf.getvalue()


def _ogg_crc32(data: bytes) -> int:
    crc = 0
    for byte in data:
        crc ^= byte << 24
        for _ in range(8):
            if crc & 0x80000000:
                crc = ((crc << 1) ^ 0x04C11DB7) & 0xFFFFFFFF
            else:
                crc = (crc << 1) & 0xFFFFFFFF
    return crc


def _build_ogg_page(
    packet: bytes,
    header_type: int,
    granule_position: int,
    serial: int,
    sequence: int,
) -> bytes:
    segments = []
    remaining = len(packet)
    while remaining >= 255:
        segments.append(255)
        remaining -= 255
    segments.append(remaining)
    lacing = bytes(segments)

    header = struct.pack(
        "<4sBBqIIIB",
        b"OggS",
        0,
        header_type,
        granule_position,
        serial,
        sequence,
        0,
        len(lacing),
    )
    page_without_crc = header + lacing + packet
    crc = _ogg_crc32(page_without_crc)
    return page_without_crc[:22] + struct.pack("<I", crc) + page_without_crc[26:]


def make_ogg_opus_bytes(duration_seconds: float = 1.0) -> bytes:
    """Generate a valid minimal 3-page Ogg Opus stream with exact duration."""
    serial = 0x12345678
    pre_skip = 312
    opus_head = struct.pack("<8sBBHIhB", b"OpusHead", 1, 1, pre_skip, 48000, 0, 0)
    opus_tags = struct.pack("<8sI", b"OpusTags", 0) + struct.pack("<I", 0)
    audio_packet = b"\xf8\xff\xfe"
    granule_pos = pre_skip + int(duration_seconds * 48000)

    return b"".join(
        [
            _build_ogg_page(opus_head, header_type=0x02, granule_position=0, serial=serial, sequence=0),
            _build_ogg_page(opus_tags, header_type=0x00, granule_position=0, serial=serial, sequence=1),
            _build_ogg_page(
                audio_packet,
                header_type=0x04,
                granule_position=granule_pos,
                serial=serial,
                sequence=2,
            ),
        ]
    )
