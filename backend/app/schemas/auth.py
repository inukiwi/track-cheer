from typing import Literal

from pydantic import BaseModel, Field

from app.lib.validators import NormalizedEmail


class TokenPairResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class RefreshTokenRequest(BaseModel):
    refresh_token: str = Field(min_length=1, max_length=4096)


class AuthConfigResponse(BaseModel):
    allow_registration: bool
    email_enabled: bool
    require_email_verification: bool


class MessageResponse(BaseModel):
    detail: str


class VerifyEmailRequest(BaseModel):
    token: str = Field(min_length=1, max_length=512)


class VerifyEmailResponse(BaseModel):
    purpose: Literal["email_verification", "email_change"]
    email: str
    detail: str


class ResendVerificationRequest(BaseModel):
    email: NormalizedEmail


class ForgotPasswordRequest(BaseModel):
    email: NormalizedEmail


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=1, max_length=512)
    new_password: str = Field(min_length=8, max_length=128)
