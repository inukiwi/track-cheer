import re
from typing import Annotated

from pydantic import AfterValidator

MAX_DISPLAY_NAME_LENGTH = 24
MAX_SENDER_NAME_LENGTH = 24
MAX_USERNAME_LENGTH = 64
DEFAULT_SENDER_NAME = "Supporter"
RESERVED_USERNAMES = frozenset({"me"})

_EMAIL_REGEX = re.compile(
    r"^[^@\s<>()\[\],;:\\\"]+@[^@\s<>()\[\],;:\\\"]+\.[^@\s<>()\[\],;:\\\"]+$"
)
_USERNAME_REGEX = re.compile(r"^[A-Za-z0-9_-]+$")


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


def normalize_optional_display_name(value: str | None) -> str | None:
    """Strip whitespace, convert blank strings to None, and enforce max length."""
    if value is None:
        return None
    stripped = value.strip()
    if not stripped:
        return None
    if len(stripped) > MAX_DISPLAY_NAME_LENGTH:
        raise ValueError(f"Display name cannot exceed {MAX_DISPLAY_NAME_LENGTH} characters")
    return stripped


def normalize_username(value: str) -> str:
    """Trim whitespace (preserving case) and validate URL-safe username characters."""
    normalized = value.strip()
    if (
        not normalized
        or len(normalized) > MAX_USERNAME_LENGTH
        or not _USERNAME_REGEX.match(normalized)
    ):
        raise ValueError(
            "Username may only contain letters, numbers, hyphens, and underscores "
            f"(max {MAX_USERNAME_LENGTH} characters)"
        )
    if normalized.lower() in RESERVED_USERNAMES:
        raise ValueError("This username is reserved")
    return normalized


NormalizedEmail = Annotated[str, AfterValidator(normalize_email)]
NonBlankStr = Annotated[str, AfterValidator(require_non_blank)]
SenderName = Annotated[str, AfterValidator(normalize_sender_name)]
OptionalDisplayName = Annotated[str | None, AfterValidator(normalize_optional_display_name)]
NormalizedUsername = Annotated[str, AfterValidator(normalize_username)]
