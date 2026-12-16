import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.lib.validators import NormalizedEmail

SettingsSection = Literal["general", "email", "webpush", "limits"]
SmtpSecurity = Literal["starttls", "ssl", "none"]


class GeneralSettingsPayload(BaseModel):
    app_base_url: str
    allow_registration: bool


class EmailSettingsPayload(BaseModel):
    email_enabled: bool
    email_from_address: str
    email_from_name: str
    smtp_host: str
    smtp_port: int
    smtp_security: SmtpSecurity
    smtp_username: str
    smtp_password_set: bool
    smtp_validate_certs: bool
    smtp_timeout_seconds: float
    email_verification_token_expire_hours: int
    password_reset_token_expire_minutes: int


class WebPushSettingsPayload(BaseModel):
    webpush_enabled: bool
    vapid_public_key: str
    vapid_private_key_set: bool
    vapid_subject: str
    webpush_timeout_seconds: float
    prerace_notification_minutes: int


class LimitsSettingsPayload(BaseModel):
    telemetry_timeout_seconds: int
    practice_session_retention_hours: int
    max_telemetry_batch_size: int
    cheer_text_max_length: int
    cheer_audio_max_duration_seconds: float
    cheer_audio_max_file_size_bytes: int
    gpx_max_file_size_bytes: int
    gpx_max_points: int


class AdminSettingsResponse(BaseModel):
    general: GeneralSettingsPayload
    email: EmailSettingsPayload
    webpush: WebPushSettingsPayload
    limits: LimitsSettingsPayload
    env_overrides: list[str]
    push_subscription_count: int = 0


class AdminSettingsUpdate(BaseModel):
    app_base_url: str | None = None
    allow_registration: bool | None = None

    email_enabled: bool | None = None
    email_from_address: str | None = None
    email_from_name: str | None = None
    smtp_host: str | None = None
    smtp_port: int | None = None
    smtp_security: SmtpSecurity | None = None
    smtp_username: str | None = None
    smtp_password: str | None = None
    clear_smtp_password: bool = False
    smtp_validate_certs: bool | None = None
    smtp_timeout_seconds: float | None = None
    email_verification_token_expire_hours: int | None = None
    password_reset_token_expire_minutes: int | None = None

    webpush_enabled: bool | None = None
    vapid_public_key: str | None = None
    vapid_private_key: str | None = None
    clear_vapid_private_key: bool = False
    vapid_subject: str | None = None
    webpush_timeout_seconds: float | None = None
    prerace_notification_minutes: int | None = None

    telemetry_timeout_seconds: int | None = None
    practice_session_retention_hours: int | None = None
    max_telemetry_batch_size: int | None = None
    cheer_text_max_length: int | None = None
    cheer_audio_max_duration_seconds: float | None = None
    cheer_audio_max_file_size_bytes: int | None = None
    gpx_max_file_size_bytes: int | None = None
    gpx_max_points: int | None = None


class TestEmailRequest(BaseModel):
    to_email: NormalizedEmail | None = None
    email_from_address: str | None = None
    email_from_name: str | None = None
    smtp_host: str | None = None
    smtp_port: int | None = Field(default=None, ge=1, le=65535)
    smtp_security: SmtpSecurity | None = None
    smtp_username: str | None = None
    smtp_password: str | None = None
    clear_smtp_password: bool = False
    smtp_validate_certs: bool | None = None
    smtp_timeout_seconds: float | None = Field(default=None, gt=0)


class GenerateVapidResponse(BaseModel):
    vapid_public_key: str
    vapid_private_key_set: bool
    cleared_subscriptions: int
    settings: AdminSettingsResponse


class AdminUserResponse(BaseModel):
    uid: uuid.UUID
    username: str
    display_name: str | None = None
    email: str
    is_active: bool
    is_admin: bool = False
    email_verified: bool
    email_verified_at: datetime | None = None
    pending_email: str | None = None

    @field_validator("is_admin", mode="before")
    @classmethod
    def coerce_is_admin(cls, value: object) -> bool:
        return bool(value)

    model_config = ConfigDict(from_attributes=True)


class AdminUserListResponse(BaseModel):
    users: list[AdminUserResponse]


class AdminUserUpdate(BaseModel):
    is_admin: bool | None = None
    is_active: bool | None = None
    email_verified: bool | None = None
