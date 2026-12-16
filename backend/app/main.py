import asyncio
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api import admin, auth, cheer, race, user, websockets
from app.core.config import settings
from app.core.database import AsyncSessionLocal, dispose_engine
from app.core.errors import AppError
from app.core.logging import configure_logging
from app.core.middleware import (
    http_exception_handler,
    http_logging_and_security_middleware,
    unhandled_exception_handler,
    validation_exception_handler,
)
from app.crud import user as crud_user
from app.lib.audio import ensure_cheer_audio_dir, get_cheer_audio_dir
from app.lib.maintenance import run_maintenance_loop
from app.lib.notifications import shutdown_notifications
from app.lib.settings_service import load_runtime_settings_from_db
from app.lib.viewer_hub import viewer_hub
from app.schemas.config import AppConfigResponse
from app.schemas.health import HealthResponse, ReadinessResponse

logger = logging.getLogger("track_cheer")

_STATIC_ROOT = Path("static").resolve()

configure_logging()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    await asyncio.to_thread(ensure_cheer_audio_dir)
    try:
        async with AsyncSessionLocal() as db:
            await load_runtime_settings_from_db(db)
            if settings.admin_email:
                await crud_user.ensure_admin_by_email(db, settings.admin_email)
    except Exception:
        logger.exception("Failed to initialize database-backed settings on startup")
    maintenance_task = asyncio.create_task(run_maintenance_loop())
    try:
        yield
    finally:
        maintenance_task.cancel()
        try:
            await maintenance_task
        except asyncio.CancelledError:
            pass
        await viewer_hub.close_all()
        await shutdown_notifications()
        await dispose_engine()


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    lifespan=lifespan,
    docs_url="/docs" if settings.docs_enabled else None,
    redoc_url="/redoc" if settings.docs_enabled else None,
    openapi_url="/openapi.json" if settings.docs_enabled else None,
)

app.add_middleware(GZipMiddleware, minimum_size=1000)
if settings.allowed_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

app.middleware("http")(http_logging_and_security_middleware)
app.add_exception_handler(StarletteHTTPException, http_exception_handler)
app.add_exception_handler(RequestValidationError, validation_exception_handler)
app.add_exception_handler(Exception, unhandled_exception_handler)


@app.get("/api", response_model=HealthResponse, tags=["API"])
async def health_check():
    """Liveness endpoint returning the API status and current running version."""
    return HealthResponse(
        status="healthy",
        version=settings.app_version,
        message=f"{settings.app_name} is online",
    )


@app.get("/api/config", response_model=AppConfigResponse, tags=["API"])
async def get_app_config():
    """Public endpoint returning application feature configuration and capabilities."""
    return AppConfigResponse(
        allow_registration=settings.allow_registration,
        email_enabled=settings.email_enabled,
        require_email_verification=settings.email_enabled,
        webpush_enabled=settings.webpush_enabled,
        vapid_public_key=settings.vapid_public_key if settings.webpush_enabled else None,
        prerace_notification_minutes=settings.prerace_notification_minutes,
        practice_retention_hours=settings.practice_session_retention_hours,
        cheer_text_max_length=settings.cheer_text_max_length,
        cheer_audio_max_duration_seconds=settings.cheer_audio_max_duration_seconds,
        cheer_audio_max_file_size_bytes=settings.cheer_audio_max_file_size_bytes,
        gpx_max_file_size_bytes=settings.gpx_max_file_size_bytes,
        gpx_max_points=settings.gpx_max_points,
    )


@app.get("/api/health/ready", response_model=ReadinessResponse, tags=["API"])
async def readiness_check():
    """Readiness probe verifying PostgreSQL connectivity and upload directory writability."""
    db_status = "ok"
    storage_status = "ok"

    try:
        async with AsyncSessionLocal() as db:
            await db.execute(text("SELECT 1"))
    except Exception:
        logger.exception("Database readiness check failed")
        db_status = "error"

    try:
        storage_dir = get_cheer_audio_dir()
        if not await asyncio.to_thread(storage_dir.is_dir) or not await asyncio.to_thread(
            os.access, storage_dir, os.W_OK
        ):
            storage_status = "error"
    except Exception:
        logger.exception("Storage readiness check failed")
        storage_status = "error"

    is_ready = db_status == "ok" and storage_status == "ok"
    payload = ReadinessResponse(
        status="ready" if is_ready else "degraded",
        version=settings.app_version,
        database=db_status,
        storage=storage_status,
    )
    if not is_ready:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=payload.model_dump(),
        )
    return payload


app.include_router(admin.router, prefix="/api")
app.include_router(auth.router, prefix="/api")
app.include_router(user.router, prefix="/api")
app.include_router(race.router, prefix="/api")
app.include_router(cheer.router, prefix="/api")
app.include_router(websockets.router)

if (_STATIC_ROOT / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=_STATIC_ROOT / "assets"), name="assets")


@app.get("/{full_path:path}", include_in_schema=False)
async def serve_spa(full_path: str):
    if full_path == "api" or full_path.startswith("api/"):
        raise AppError(status_code=status.HTTP_404_NOT_FOUND, detail="Not found", code="NOT_FOUND")

    candidate = (_STATIC_ROOT / full_path).resolve()
    if candidate.is_relative_to(_STATIC_ROOT) and candidate.is_file():
        if full_path == "sw.js":
            return FileResponse(candidate, headers={"Cache-Control": "no-cache"})
        if full_path == "manifest.json":
            return FileResponse(
                candidate,
                media_type="application/manifest+json",
                headers={"Cache-Control": "no-cache"},
            )
        return FileResponse(candidate)

    index_file = _STATIC_ROOT / "index.html"
    if not index_file.is_file():
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Frontend bundle not found",
            code="FRONTEND_NOT_FOUND",
        )
    return FileResponse(index_file)
