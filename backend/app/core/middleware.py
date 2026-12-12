import logging
import time
import uuid

from fastapi import Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.errors import default_error_code
from app.schemas.error import ErrorResponse, ValidationIssue

logger = logging.getLogger("track_cheer")


async def http_logging_and_security_middleware(request: Request, call_next):
    """Attach request ID, security headers, and log method, status, size, and latency."""
    request_id = request.headers.get("x-request-id") or str(uuid.uuid4())
    request.state.request_id = request_id
    request_size = request.headers.get("content-length") or "0"
    start = time.perf_counter()

    response = await call_next(request)

    duration_ms = (time.perf_counter() - start) * 1000.0
    response.headers["X-Request-ID"] = request_id
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), geolocation=()")

    logger.info(
        "HTTP %s %s status=%d duration_ms=%.2f bytes=%s request_id=%s",
        request.method,
        request.url.path,
        response.status_code,
        duration_ms,
        request_size,
        request_id,
    )
    return response


async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    """Format HTTPException and AppError into the standardized ErrorResponse schema."""
    request_id = getattr(request.state, "request_id", None)
    code = getattr(exc, "code", None) or default_error_code(exc.status_code)
    detail = exc.detail if isinstance(exc.detail, str) else str(exc.detail)
    headers = dict(exc.headers) if exc.headers else {}
    if request_id:
        headers.setdefault("X-Request-ID", request_id)

    payload = ErrorResponse(detail=detail, code=code, request_id=request_id)
    return JSONResponse(
        status_code=exc.status_code,
        content=payload.model_dump(exclude_none=True),
        headers=headers,
    )


async def validation_exception_handler(
    request: Request,
    exc: RequestValidationError,
) -> JSONResponse:
    """Format 422 Pydantic validation errors cleanly without leaking raw input values."""
    request_id = getattr(request.state, "request_id", None)
    issues = [
        ValidationIssue(
            field=".".join(str(part) for part in err.get("loc", ())),
            message=str(err.get("msg", "Invalid value")),
        )
        for err in exc.errors()
    ]
    detail = "; ".join(
        f"{issue.field}: {issue.message}" if issue.field else issue.message
        for issue in issues
    ) or "Validation error"

    headers = {"X-Request-ID": request_id} if request_id else {}
    payload = ErrorResponse(
        detail=detail,
        code="VALIDATION_ERROR",
        request_id=request_id,
        errors=issues,
    )
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        content=payload.model_dump(exclude_none=True),
        headers=headers,
    )


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Log unhandled errors with request ID and return a sanitized 500 JSON response."""
    request_id = getattr(request.state, "request_id", "unknown")
    logger.exception(
        "Unhandled error on %s %s request_id=%s",
        request.method,
        request.url.path,
        request_id,
        exc_info=exc,
    )
    payload = ErrorResponse(
        detail="Internal server error",
        code="INTERNAL_SERVER_ERROR",
        request_id=request_id,
    )
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content=payload.model_dump(exclude_none=True),
        headers={"X-Request-ID": request_id},
    )
