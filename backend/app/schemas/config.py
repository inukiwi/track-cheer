from pydantic import BaseModel


class AppConfigResponse(BaseModel):
    """Public application configuration and feature capabilities."""

    allow_registration: bool
    email_enabled: bool
    require_email_verification: bool
    webpush_enabled: bool
    vapid_public_key: str | None = None
    prerace_notification_minutes: int
    practice_retention_hours: int = 24
