import re
import uuid
from datetime import datetime
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.lib.validators import (
    NonBlankStr,
    NormalizedEmail,
    NormalizedUsername,
    OptionalDisplayName,
)
from app.models.race import RaceSessionType, RaceStatus
from app.schemas.race import RaceResponse

_BASE64URL_REGEX = re.compile(r"^[A-Za-z0-9_-]+=*$")


class UserCreate(BaseModel):
    username: NormalizedUsername
    display_name: OptionalDisplayName = None
    email: NormalizedEmail
    password: str = Field(min_length=8, max_length=128)


class UserLogin(BaseModel):
    email: NormalizedEmail
    password: str = Field(min_length=1, max_length=128)


class UserUpdate(BaseModel):
    display_name: OptionalDisplayName = None
    email: NormalizedEmail | None = None
    current_password: str | None = Field(default=None, min_length=1, max_length=128)

    @model_validator(mode="after")
    def validate_non_null_email(self) -> "UserUpdate":
        if "email" in self.model_fields_set and self.email is None:
            raise ValueError("Email must not be null")
        return self


class UserPasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)

    @model_validator(mode="after")
    def validate_distinct_password(self) -> "UserPasswordChange":
        if self.new_password == self.current_password:
            raise ValueError("New password must be different from your current password")
        return self


class UserResponse(BaseModel):
    uid: uuid.UUID
    username: str
    display_name: str | None = None
    email: str
    is_active: bool
    is_admin: bool = False
    email_verified: bool = True
    pending_email: str | None = None

    @field_validator("is_admin", mode="before")
    @classmethod
    def coerce_is_admin(cls, value: object) -> bool:
        return bool(value)

    model_config = ConfigDict(from_attributes=True)


class SubscribedRaceSummary(BaseModel):
    uid: uuid.UUID
    slug: str
    name: str
    session_type: RaceSessionType = RaceSessionType.RACE
    status: RaceStatus
    scheduled_start_at: datetime | None = None

    @field_validator("session_type", mode="before")
    @classmethod
    def default_session_type(cls, value: RaceSessionType | str | None) -> RaceSessionType | str:
        return RaceSessionType.RACE if value is None else value

    model_config = ConfigDict(from_attributes=True)


class UserSubscriptionCreate(BaseModel):
    subscribe_races: bool = True
    subscribe_practice: bool = False

    @model_validator(mode="after")
    def validate_any_enabled(self) -> "UserSubscriptionCreate":
        if not self.subscribe_races and not self.subscribe_practice:
            raise ValueError("At least one of subscribe_races or subscribe_practice must be true")
        return self


class UserSubscriptionUpdate(BaseModel):
    subscribe_races: bool | None = None
    subscribe_practice: bool | None = None


class UserSubscriptionResponse(BaseModel):
    user_uid: uuid.UUID
    username: str
    display_name: str | None = None
    subscribe_races: bool = True
    subscribe_practice: bool = False
    created_at: datetime
    live_race: SubscribedRaceSummary | None = None
    next_scheduled_race: SubscribedRaceSummary | None = None


class PublicUserProfileResponse(BaseModel):
    uid: uuid.UUID
    username: str
    display_name: str | None = None
    subscriber_count: int = 0
    is_subscribed: bool = False
    subscribe_races: bool = False
    subscribe_practice: bool = False
    is_self: bool = False
    active_session: SubscribedRaceSummary | None = None
    races: list[RaceResponse] = Field(default_factory=list)


class NotificationPreferencesResponse(BaseModel):
    notify_email: bool
    notify_web_push: bool
    notify_race_starting_soon: bool
    notify_race_started: bool
    push_subscription_count: int = 0


class NotificationPreferencesUpdate(BaseModel):
    notify_email: bool | None = None
    notify_web_push: bool | None = None
    notify_race_starting_soon: bool | None = None
    notify_race_started: bool | None = None


class PushSubscriptionKeys(BaseModel):
    p256dh: NonBlankStr = Field(min_length=1, max_length=255)
    auth: NonBlankStr = Field(min_length=1, max_length=255)

    @field_validator("p256dh", "auth")
    @classmethod
    def validate_base64url_key(cls, value: str) -> str:
        if not _BASE64URL_REGEX.match(value):
            raise ValueError("Push subscription key must be valid base64url")
        return value


class PushSubscriptionCreate(BaseModel):
    endpoint: NonBlankStr = Field(min_length=1, max_length=2048)
    keys: PushSubscriptionKeys
    user_agent: str | None = Field(default=None, max_length=255)

    @field_validator("endpoint")
    @classmethod
    def validate_https_endpoint(cls, value: str) -> str:
        parsed = urlparse(value)
        if parsed.scheme != "https" or not parsed.netloc:
            raise ValueError("Push subscription endpoint must be a valid https:// URL")
        return value

    @field_validator("user_agent", mode="before")
    @classmethod
    def normalize_user_agent(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = str(value).strip()
        return cleaned[:255] if cleaned else None


class PushSubscriptionUnsubscribe(BaseModel):
    endpoint: NonBlankStr = Field(min_length=1, max_length=2048)


class PushSubscriptionResponse(BaseModel):
    uid: uuid.UUID
    endpoint: str
    user_agent: str | None = None
    created_at: datetime
    last_used_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)
