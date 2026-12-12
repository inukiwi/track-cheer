import math
import time
from collections import deque
from collections.abc import Callable, Coroutine
from typing import Any

from fastapi import Request, WebSocket, status

from app.core.config import settings
from app.core.errors import AppError


def get_client_ip(connection: Request | WebSocket) -> str:
    """Extract client IP address from ASGI connection (honoring Uvicorn proxy headers)."""
    if connection.client and connection.client.host:
        return connection.client.host
    return "unknown"


class RateLimiter:
    """
    Bounded in-memory sliding-window per-IP rate limiter for single-worker deployments.
    """

    def __init__(self, max_keys: int = 10_000) -> None:
        self._max_keys = max_keys
        self._buckets: dict[tuple[str, str], deque[float]] = {}
        self._last_prune: float = time.monotonic()

    def reset(self) -> None:
        """Clear all recorded hits (intended for unit tests)."""
        self._buckets.clear()
        self._last_prune = time.monotonic()

    def _prune_stale(self, now: float, max_window: int) -> None:
        stale_keys = [
            key
            for key, timestamps in self._buckets.items()
            if not timestamps or (now - timestamps[-1]) >= max_window
        ]
        for key in stale_keys:
            del self._buckets[key]
        while len(self._buckets) >= self._max_keys and self._buckets:
            oldest_key = next(iter(self._buckets))
            del self._buckets[oldest_key]
        self._last_prune = now

    def consume(
        self,
        bucket: str,
        client_ip: str,
        max_requests: int,
        window_seconds: int,
    ) -> tuple[bool, int]:
        """
        Record a request if under the limit.
        Returns (allowed, retry_after_seconds).
        """
        now = time.monotonic()
        if len(self._buckets) >= self._max_keys or (now - self._last_prune) >= 60:
            self._prune_stale(now, max(window_seconds, 60))

        key = (bucket, client_ip)
        timestamps = self._buckets.get(key)
        if timestamps is None:
            timestamps = deque()
            self._buckets[key] = timestamps

        cutoff = now - window_seconds
        while timestamps and timestamps[0] <= cutoff:
            timestamps.popleft()

        if len(timestamps) >= max_requests:
            retry_after = max(1, math.ceil(window_seconds - (now - timestamps[0])))
            return False, retry_after

        timestamps.append(now)
        return True, 0


rate_limiter = RateLimiter()


def require_rate_limit(
    bucket: str,
    max_requests_attr: str,
    window_seconds_attr: str,
) -> Callable[[Request], Coroutine[Any, Any, None]]:
    """Build a FastAPI dependency that enforces per-IP rate limits from settings."""

    async def _dependency(request: Request) -> None:
        if not settings.rate_limit_enabled:
            return
        max_requests = int(getattr(settings, max_requests_attr))
        window_seconds = int(getattr(settings, window_seconds_attr))
        allowed, retry_after = rate_limiter.consume(
            bucket=bucket,
            client_ip=get_client_ip(request),
            max_requests=max_requests,
            window_seconds=window_seconds,
        )
        if not allowed:
            raise AppError(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many requests, please try again later",
                code="RATE_LIMIT_EXCEEDED",
                headers={"Retry-After": str(retry_after)},
            )

    return _dependency


def allow_websocket_connection(websocket: WebSocket) -> bool:
    """Enforce per-IP rate limit on incoming WebSocket connections."""
    if not settings.rate_limit_enabled:
        return True
    allowed, _ = rate_limiter.consume(
        bucket="ws_connect",
        client_ip=get_client_ip(websocket),
        max_requests=settings.rate_limit_ws_requests,
        window_seconds=settings.rate_limit_ws_window_seconds,
    )
    return allowed
