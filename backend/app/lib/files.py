import asyncio
from pathlib import Path

from fastapi import UploadFile, status

from app.core.errors import AppError


async def read_upload_within_limit(
    file: UploadFile,
    max_bytes: int,
    chunk_size: int = 65536,
) -> bytes:
    """
    Stream an UploadFile in chunks and abort immediately if it exceeds max_bytes,
    preventing memory exhaustion on oversized payloads.
    """
    buffer = bytearray()
    while True:
        chunk = await file.read(chunk_size)
        if not chunk:
            break
        buffer.extend(chunk)
        if len(buffer) > max_bytes:
            raise AppError(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail="Uploaded file exceeds the maximum allowed size",
                code="FILE_TOO_LARGE",
            )
    return bytes(buffer)


async def delete_file_if_exists(path: Path) -> None:
    """Best-effort async deletion of a file path if it exists."""
    await asyncio.to_thread(path.unlink, missing_ok=True)
