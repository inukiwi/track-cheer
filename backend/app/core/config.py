import base64
import binascii
import json
import os
import tomllib
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import urlparse

from dotenv import dotenv_values
from py_vapid import Vapid
from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
from sqlalchemy.engine import URL

from app.lib.validators import normalize_email


def _get_project_version() -> str:
    try:
        pyproject_path = Path(__file__).resolve().parents[2] / "pyproject.toml"
        if pyproject_path.is_file():
            with open(pyproject_path, "rb") as f:
                data = tomllib.load(f)
                return data.get("project", {}).get("version", "unknown")
    except Exception:
        pass
    return "unknown"


_REPO_ENV_FILE = Path(__file__).resolve().parents[3] / ".env"


class Settings(BaseSettings):
    """
    Application settings and environment variables configuration.
    Pydantic automatically reads these from the .env file and validates the types.
    """

    app_name: str = "Track & Cheer API"
    app_base_url: str = "http://localhost"
    app_version: str = _get_project_version()
    debug: bool = False
    enable_docs: bool | None = None

    postgres_user: str
    postgres_password: str
    postgres_db: str
    postgres_host: str = "localhost"
    postgres_port: int = 5432

    db_pool_size: int = Field(default=10, ge=1)
    db_max_overflow: int = Field(default=20, ge=0)
    db_pool_timeout: int = Field(default=30, ge=1)
    db_pool_recycle: int = Field(default=1800, ge=60)

    secret_key: str
    algorithm: str = "HS256"
    access_token_expire_minutes: int = Field(default=30, ge=1)
    refresh_token_expire_days: int = Field(default=30, ge=1)
    allow_registration: bool = True
    allowed_origins: Annotated[list[str], NoDecode] = Field(default_factory=list)
    admin_email: str = ""

    email_enabled: bool = False
    email_from_address: str = ""
    email_from_name: str = "Track & Cheer"
    smtp_host: str = ""
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_security: Literal["starttls", "ssl", "none"] = "starttls"
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_validate_certs: bool = True
    smtp_timeout_seconds: float = Field(default=10.0, gt=0)
    email_verification_token_expire_hours: int = Field(default=24, ge=1)
    password_reset_token_expire_minutes: int = Field(default=60, ge=5)

    webpush_enabled: bool = False
    vapid_public_key: str = ""
    vapid_private_key: str = ""
    vapid_subject: str = ""
    webpush_timeout_seconds: float = Field(default=10.0, gt=0)
    prerace_notification_minutes: int = Field(default=15, ge=1, le=1440)

    telemetry_timeout_seconds: int = Field(default=15 * 60, ge=10)
    practice_session_retention_hours: int = Field(default=24, ge=1, le=720)
    max_telemetry_batch_size: int = Field(default=5_000, ge=1)

    cheer_text_max_length: int = Field(default=140, ge=1)
    cheer_audio_max_duration_seconds: float = Field(default=30.0, gt=0)
    cheer_audio_max_file_size_bytes: int = Field(default=500 * 1024, ge=1024)

    gpx_max_file_size_bytes: int = Field(default=10 * 1024 * 1024, ge=1024)
    gpx_max_points: int = Field(default=100_000, ge=100)

    ws_max_connections_per_race: int = Field(default=500, ge=1)
    ws_max_total_connections: int = Field(default=2_000, ge=1)
    ws_send_timeout_seconds: float = Field(default=5.0, gt=0)

    rate_limit_enabled: bool = True
    rate_limit_auth_requests: int = Field(default=10, ge=1)
    rate_limit_auth_window_seconds: int = Field(default=60, ge=1)
    rate_limit_email_requests: int = Field(default=5, ge=1)
    rate_limit_email_window_seconds: int = Field(default=300, ge=1)
    rate_limit_cheer_requests: int = Field(default=20, ge=1)
    rate_limit_cheer_window_seconds: int = Field(default=60, ge=1)
    rate_limit_ws_requests: int = Field(default=30, ge=1)
    rate_limit_ws_window_seconds: int = Field(default=60, ge=1)
    rate_limit_subscription_requests: int = Field(default=30, ge=1)
    rate_limit_subscription_window_seconds: int = Field(default=60, ge=1)

    upload_dir: str = "uploads"

    model_config = SettingsConfigDict(
        env_file=(_REPO_ENV_FILE, ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @field_validator("admin_email", mode="before")
    @classmethod
    def normalize_admin_email(cls, value: Any) -> str:
        if value is None:
            return ""
        cleaned = str(value).strip()
        if not cleaned:
            return ""
        return normalize_email(cleaned)

    @field_validator("smtp_security", mode="before")
    @classmethod
    def normalize_smtp_security(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("allowed_origins", mode="before")
    @classmethod
    def parse_allowed_origins(cls, value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                return []
            if stripped.startswith("["):
                parsed = json.loads(stripped)
                if not isinstance(parsed, list):
                    raise ValueError("allowed_origins JSON value must be a list")
                return [str(origin).strip() for origin in parsed if str(origin).strip()]
            return [origin.strip() for origin in stripped.split(",") if origin.strip()]
        if isinstance(value, list):
            return [str(origin).strip() for origin in value if str(origin).strip()]
        raise ValueError("allowed_origins must be a list or comma-separated string")

    @model_validator(mode="after")
    def validate_secret_key(self) -> "Settings":
        if not self.secret_key.strip():
            raise ValueError("SECRET_KEY must not be empty")
        if not self.debug and len(self.secret_key) < 32:
            raise ValueError("SECRET_KEY must be at least 32 characters when DEBUG is false")
        return self

    @model_validator(mode="after")
    def validate_email_settings(self) -> "Settings":
        self.app_base_url = self.app_base_url.strip().rstrip("/")
        self.smtp_host = self.smtp_host.strip()
        self.smtp_username = self.smtp_username.strip()
        self.email_from_address = self.email_from_address.strip()
        self.email_from_name = self.email_from_name.strip()

        for field_name, value in (
            ("EMAIL_FROM_NAME", self.email_from_name),
            ("EMAIL_FROM_ADDRESS", self.email_from_address),
            ("SMTP_HOST", self.smtp_host),
        ):
            if "\r" in value or "\n" in value:
                raise ValueError(f"{field_name} must not contain newline characters")

        if self.smtp_password and not self.smtp_username:
            raise ValueError("SMTP_USERNAME must be set when SMTP_PASSWORD is provided")

        if self.email_enabled:
            if not self.app_base_url:
                raise ValueError("APP_BASE_URL must be set when EMAIL_ENABLED is true")
            parsed_url = urlparse(self.app_base_url)
            if parsed_url.scheme not in {"http", "https"} or not parsed_url.netloc:
                raise ValueError("APP_BASE_URL must be a valid http(s) URL with a hostname")

            if not self.email_from_address:
                raise ValueError("EMAIL_FROM_ADDRESS must be set when EMAIL_ENABLED is true")
            self.email_from_address = normalize_email(self.email_from_address)

            if not self.smtp_host:
                raise ValueError("SMTP_HOST must be set when EMAIL_ENABLED is true")

        return self

    @model_validator(mode="after")
    def validate_webpush_settings(self) -> "Settings":
        self.vapid_public_key = self.vapid_public_key.strip()
        self.vapid_private_key = self.vapid_private_key.strip()
        self.vapid_subject = self.vapid_subject.strip()

        for field_name, value in (
            ("VAPID_PUBLIC_KEY", self.vapid_public_key),
            ("VAPID_PRIVATE_KEY", self.vapid_private_key),
            ("VAPID_SUBJECT", self.vapid_subject),
        ):
            if "\r" in value or "\n" in value:
                raise ValueError(f"{field_name} must not contain newline characters")

        if self.webpush_enabled:
            if not self.app_base_url:
                raise ValueError("APP_BASE_URL must be set when WEBPUSH_ENABLED is true")
            parsed_url = urlparse(self.app_base_url)
            if parsed_url.scheme not in {"http", "https"} or not parsed_url.netloc:
                raise ValueError("APP_BASE_URL must be a valid http(s) URL with a hostname")

            if not self.vapid_public_key:
                raise ValueError("VAPID_PUBLIC_KEY must be set when WEBPUSH_ENABLED is true")
            if not self.vapid_private_key:
                raise ValueError("VAPID_PRIVATE_KEY must be set when WEBPUSH_ENABLED is true")
            if not self.vapid_subject:
                raise ValueError("VAPID_SUBJECT must be set when WEBPUSH_ENABLED is true")

            if self.vapid_subject.startswith("mailto:"):
                if not self.vapid_subject[len("mailto:") :].strip():
                    raise ValueError("VAPID_SUBJECT mailto: address must not be empty")
            elif self.vapid_subject.startswith("https://"):
                parsed_subject = urlparse(self.vapid_subject)
                if not parsed_subject.netloc:
                    raise ValueError("VAPID_SUBJECT https:// URL must include a hostname")
            else:
                raise ValueError("VAPID_SUBJECT must start with 'mailto:' or 'https://'")

            padded = self.vapid_public_key + "=" * (-len(self.vapid_public_key) % 4)
            try:
                raw_pub = base64.urlsafe_b64decode(padded.encode("ascii"))
            except (ValueError, binascii.Error) as exc:
                raise ValueError("VAPID_PUBLIC_KEY must be valid URL-safe base64") from exc
            if len(raw_pub) != 65 or raw_pub[0] != 0x04:
                raise ValueError(
                    "VAPID_PUBLIC_KEY must be a 65-byte uncompressed P-256 public key"
                )

            try:
                Vapid.from_string(self.vapid_private_key)
            except Exception as exc:
                raise ValueError("VAPID_PRIVATE_KEY must be a valid VAPID private key") from exc

        return self

    @property
    def docs_enabled(self) -> bool:
        return self.enable_docs if self.enable_docs is not None else self.debug

    @property
    def database_url(self) -> str:
        """Dynamically construct the SQLAlchemy connection string with safe escaping."""
        return URL.create(
            drivername="postgresql+asyncpg",
            username=self.postgres_user,
            password=self.postgres_password,
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        ).render_as_string(hide_password=False)


MANAGED_SETTING_KEYS: tuple[str, ...] = (
    "app_base_url",
    "allow_registration",
    "email_enabled",
    "email_from_address",
    "email_from_name",
    "smtp_host",
    "smtp_port",
    "smtp_security",
    "smtp_username",
    "smtp_password",
    "smtp_validate_certs",
    "smtp_timeout_seconds",
    "email_verification_token_expire_hours",
    "password_reset_token_expire_minutes",
    "webpush_enabled",
    "vapid_public_key",
    "vapid_private_key",
    "vapid_subject",
    "webpush_timeout_seconds",
    "prerace_notification_minutes",
    "telemetry_timeout_seconds",
    "practice_session_retention_hours",
    "max_telemetry_batch_size",
    "cheer_text_max_length",
    "cheer_audio_max_duration_seconds",
    "cheer_audio_max_file_size_bytes",
    "gpx_max_file_size_bytes",
    "gpx_max_points",
)


def detect_env_overrides(
    managed_keys: Iterable[str] = MANAGED_SETTING_KEYS,
    *,
    env_files: Sequence[Path] | None = None,
    environ: Mapping[str, str] | None = None,
) -> frozenset[str]:
    """Return managed setting keys that have a non-blank value in .env or process env."""
    merged_lower: dict[str, str | None] = {}
    candidate_files = (_REPO_ENV_FILE, Path(".env")) if env_files is None else env_files
    seen_paths: set[Path] = set()
    for env_path in candidate_files:
        resolved = env_path.resolve()
        if resolved in seen_paths or not resolved.is_file():
            continue
        seen_paths.add(resolved)
        for raw_key, raw_value in dotenv_values(resolved).items():
            merged_lower[raw_key.lower()] = raw_value

    env_map = os.environ if environ is None else environ
    for raw_key, raw_value in env_map.items():
        merged_lower[raw_key.lower()] = raw_value

    locked: set[str] = set()
    for key in managed_keys:
        raw = merged_lower.get(key.lower())
        if raw is not None and raw.strip() != "":
            locked.add(key)
    return frozenset(locked)


# Instantiate the settings object once for the entire application.
settings = Settings()  # type: ignore
_ENV_LOCKED_KEYS: frozenset[str] = detect_env_overrides()
_ENV_SNAPSHOT: dict[str, Any] = {key: getattr(settings, key) for key in MANAGED_SETTING_KEYS}


def get_env_locked_keys() -> frozenset[str]:
    """Return the set of managed setting keys locked by environment variables."""
    return _ENV_LOCKED_KEYS


def get_env_snapshot() -> dict[str, Any]:
    """Return a copy of the startup environment-resolved values for managed settings."""
    return dict(_ENV_SNAPSHOT)
