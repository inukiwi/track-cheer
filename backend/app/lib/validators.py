import re
from typing import Annotated

from pydantic import AfterValidator

MAX_SENDER_NAME_LENGTH = 50
DEFAULT_SENDER_NAME = "Supporter"

_EMAIL_REGEX = re.compile(
    r"^[^@\s<>()\[\],;:\\\"]+@[^@\s<>()\[\],;:\\\"]+\.[^@\s<>()\[\],;:\\\"]+$"
)


def normalize_email(value: str) -> str:
    """Trim, lowercase, and validate basic email structure without external dependencies."""
    normalized = value.strip().lower()
    if (
        not normalized
        or len(normalized) > 254
        or ".." in normalized
        or not _EMAIL_REGEX.match(normalized)
    ):
        raise ValueError("Invalid email address")
    return normalized


def require_non_blank(value: str) -> str:
    """Strip whitespace and ensure the resulting string is non-empty."""
    stripped = value.strip()
    if not stripped:
        raise ValueError("Value must not be blank")
    return stripped


def normalize_sender_name(
    value: str | None,
    default: str = DEFAULT_SENDER_NAME,
    max_length: int = MAX_SENDER_NAME_LENGTH,
) -> str:
    """Strip sender name, substitute default if blank/None, and enforce max length."""
    cleaned = (value or "").strip() or default
    if len(cleaned) > max_length:
        raise ValueError(f"Sender name cannot exceed {max_length} characters.")
    return cleaned


NormalizedEmail = Annotated[str, AfterValidator(normalize_email)]
NonBlankStr = Annotated[str, AfterValidator(require_non_blank)]
SenderName = Annotated[str, AfterValidator(normalize_sender_name)]
