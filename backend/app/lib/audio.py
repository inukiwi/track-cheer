import asyncio
import io
import uuid
from collections.abc import Iterable
from pathlib import Path

import aiofiles
from mutagen import File as MutagenFile
from mutagen.oggopus import OggOpus

from app.core.config import settings
from app.lib.files import delete_file_if_exists

# Allowlisted Ogg/Opus MIME types -> (canonical extension, HTTP Content-Type)
_ALLOWED_AUDIO_MIMES: dict[str, tuple[str, str]] = {
    "audio/opus": (".opus", "audio/ogg"),
    "audio/ogg; codecs=opus": (".opus", "audio/ogg"),
    "audio/ogg": (".ogg", "audio/ogg"),
    "audio/vorbis": (".ogg", "audio/ogg"),
}

_EXT_TO_MEDIA_TYPE: dict[str, str] = {
    ".opus": "audio/ogg",
    ".ogg": "audio/ogg",
}


class AudioDurationExceededError(Exception):
    """Raised when uploaded audio exceeds the configured maximum duration."""

    def __init__(self, duration: float, max_duration: float) -> None:
        self.duration = duration
        self.max_duration = max_duration
        super().__init__(
            f"Audio duration ({duration:.1f}s) exceeds the maximum allowed {max_duration:.1f} seconds."
        )


def get_cheer_audio_dir() -> Path:
    """Return the resolved directory where cheer audio recordings are stored."""
    return (Path(settings.upload_dir).resolve() / "cheer_recordings").resolve()


def ensure_cheer_audio_dir() -> None:
    """Create the cheer audio directory if it does not exist."""
    get_cheer_audio_dir().mkdir(parents=True, exist_ok=True)


def inspect_audio_bytes(content: bytes, max_duration: float) -> tuple[str, str]:
    """
    Inspect audio bytes using Mutagen, verify format is Ogg/Opus and duration
    is within bounds, and return (canonical_extension, media_type).
    """
    if not content:
        raise ValueError("Uploaded audio file is empty.")

    audio_info = MutagenFile(io.BytesIO(content))
    if audio_info is None or audio_info.info is None:
        raise ValueError("Unsupported or invalid audio format.")

    matched: tuple[str, str] | None = None
    if isinstance(audio_info, OggOpus):
        matched = (".opus", "audio/ogg")
    else:
        mimes = [str(m).lower() for m in (getattr(audio_info, "mime", None) or [])]
        for preferred in ("audio/opus", "audio/ogg; codecs=opus"):
            if preferred in mimes:
                matched = _ALLOWED_AUDIO_MIMES[preferred]
                break
        if matched is None:
            for mime in mimes:
                if mime in _ALLOWED_AUDIO_MIMES:
                    matched = _ALLOWED_AUDIO_MIMES[mime]
                    break

    if matched is None:
        raise ValueError("Unsupported audio format. Only Ogg/Opus audio is allowed.")

    duration = float(getattr(audio_info.info, "length", 0.0) or 0.0)
    if duration <= 0.0:
        raise ValueError("Audio file has invalid or zero duration.")
    if duration > max_duration:
        raise AudioDurationExceededError(duration=duration, max_duration=max_duration)

    return matched


def resolve_cheer_audio_path(stored_filename: str) -> Path | None:
    """
    Safely resolve a stored cheer audio filename inside the cheer audio directory.
    Accepts legacy paths that included directory prefixes by extracting the basename.
    """
    if not stored_filename:
        return None
    basename = Path(stored_filename).name
    if not basename or basename in {".", ".."}:
        return None
    storage_dir = get_cheer_audio_dir()
    candidate = (storage_dir / basename).resolve()
    if not candidate.is_relative_to(storage_dir):
        return None
    return candidate


def guess_audio_media_type(path: Path) -> str:
    """Return an appropriate audio MIME type for the given file path."""
    return _EXT_TO_MEDIA_TYPE.get(path.suffix.lower(), "application/octet-stream")


async def save_cheer_audio_file(
    race_uid: uuid.UUID,
    content: bytes,
    extension: str,
) -> tuple[str, Path]:
    """Persist validated cheer audio bytes to disk and return (filename, full_path)."""
    saved_filename = f"{race_uid}_{uuid.uuid4()}{extension}"
    storage_dir = get_cheer_audio_dir()
    await asyncio.to_thread(storage_dir.mkdir, parents=True, exist_ok=True)
    target_path = storage_dir / saved_filename

    async with aiofiles.open(target_path, "wb") as f:
        await f.write(content)

    return saved_filename, target_path


async def delete_cheer_audio_files(filenames: Iterable[str]) -> None:
    """Best-effort delete all stored cheer audio files for a deleted race."""
    for filename in filenames:
        resolved = resolve_cheer_audio_path(filename)
        if resolved is not None:
            await delete_file_if_exists(resolved)
