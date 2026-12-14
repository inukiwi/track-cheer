import uuid

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.lib.validators import (
    NormalizedEmail,
    NormalizedUsername,
    OptionalDisplayName,
)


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
    email_verified: bool = True
    pending_email: str | None = None

    model_config = ConfigDict(from_attributes=True)
