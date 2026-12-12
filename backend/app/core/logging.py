import logging

from app.core.config import settings


def configure_logging() -> None:
    """Configure application logging with timestamps for request and debug output."""
    log_level = logging.DEBUG if settings.debug else logging.INFO
    logging.basicConfig(
        level=log_level,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    uvicorn_access_logger = logging.getLogger("uvicorn.access")
    uvicorn_access_logger.disabled = True
    uvicorn_access_logger.propagate = False
    logging.getLogger("uvicorn.error").setLevel(log_level)
    logging.getLogger("track_cheer").setLevel(log_level)
