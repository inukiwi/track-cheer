import uuid

from pydantic import BaseModel, ConfigDict, Field

from app.lib.validators import NonBlankStr, NormalizedEmail


class UserCreate(BaseModel):
    username: NonBlankStr = Field(min_length=1, max_length=255)
    email: NormalizedEmail
    password: str = Field(min_length=8, max_length=128)


class UserLogin(BaseModel):
    email: NormalizedEmail
    password: str = Field(min_length=1, max_length=128)


class UserResponse(BaseModel):
    uid: uuid.UUID
    username: str
    email: str
    is_active: bool

    model_config = ConfigDict(from_attributes=True)
