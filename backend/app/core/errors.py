from fastapi import HTTPException

_STATUS_TO_CODE: dict[int, str] = {
    400: "BAD_REQUEST",
    401: "UNAUTHORIZED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    409: "CONFLICT",
    413: "PAYLOAD_TOO_LARGE",
    422: "VALIDATION_ERROR",
    429: "RATE_LIMIT_EXCEEDED",
    500: "INTERNAL_SERVER_ERROR",
    503: "SERVICE_UNAVAILABLE",
}


def default_error_code(status_code: int) -> str:
    """Return a default machine-readable error code for an HTTP status code."""
    return _STATUS_TO_CODE.get(status_code, f"HTTP_{status_code}")


class AppError(HTTPException):
    """HTTPException carrying a machine-readable `code` alongside `detail`."""

    def __init__(
        self,
        status_code: int,
        detail: str,
        code: str | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(status_code=status_code, detail=detail, headers=headers)
        self.code = code or default_error_code(status_code)
