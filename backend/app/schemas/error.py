from pydantic import BaseModel


class ValidationIssue(BaseModel):
    """Single field validation error."""

    field: str
    message: str


class ErrorResponse(BaseModel):
    """Standardized error response payload."""

    detail: str
    code: str
    request_id: str | None = None
    errors: list[ValidationIssue] | None = None
