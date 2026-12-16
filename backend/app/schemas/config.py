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
    cheer_text_max_length: int = 140
    cheer_audio_max_duration_seconds: float = 30.0
    cheer_audio_max_file_size_bytes: int = 500 * 1024
    gpx_max_file_size_bytes: int = 10 * 1024 * 1024
    gpx_max_points: int = 100_000
