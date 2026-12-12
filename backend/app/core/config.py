import tomllib
from pathlib import Path
from typing import Any

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL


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
    allowed_origins: list[str] = Field(default_factory=list)

    telemetry_timeout_seconds: int = Field(default=15 * 60, ge=10)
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
    rate_limit_cheer_requests: int = Field(default=20, ge=1)
    rate_limit_cheer_window_seconds: int = Field(default=60, ge=1)
    rate_limit_ws_requests: int = Field(default=30, ge=1)
    rate_limit_ws_window_seconds: int = Field(default=60, ge=1)

    upload_dir: str = "uploads"

    model_config = SettingsConfigDict(
        env_file=(_REPO_ENV_FILE, ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @field_validator("allowed_origins", mode="before")
    @classmethod
    def parse_allowed_origins(cls, value: Any) -> list[str]:
        if value is None or value == "":
            return []
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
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


# Instantiate the settings object once for the entire application.
settings = Settings()  # type: ignore
