"""Authentication request/response schemas."""

from __future__ import annotations

import re
import uuid
from datetime import datetime

from pydantic import BaseModel, Field, field_validator

from app.schemas.common import ORMModel

# The demo intentionally uses the reserved .test domain, which strict
# email-validator rejects as a special-use name.
EMAIL_PATTERN = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$")


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str | None = Field(default=None, max_length=200)

    @field_validator("email")
    @classmethod
    def _email(cls, value: str) -> str:
        value = value.strip().lower()
        if not EMAIL_PATTERN.match(value):
            raise ValueError("value is not a valid email address")
        return value


class LoginResponse(BaseModel):
    challenge_id: uuid.UUID
    otp_required: bool
    expires_in_seconds: int
    message: str
    demo_otp: str | None = None
    demo_mode: bool


class VerifyOtpRequest(BaseModel):
    challenge_id: uuid.UUID
    code: str = Field(min_length=4, max_length=10)


class CustomerOut(ORMModel):
    id: uuid.UUID
    email: str
    full_name: str
    role: str
    phone: str | None = None


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_at: datetime
    csrf_token: str
    customer: CustomerOut


class MeResponse(BaseModel):
    customer: CustomerOut
    session_expires_at: datetime
    auth_method: str


class ProfileAddressOut(ORMModel):
    label: str
    line1: str
    line2: str | None = None
    city: str
    state: str
    postal_code: str
    country: str
    phone: str | None = None
    is_default: bool


class CustomerProfileOut(ORMModel):
    email: str
    full_name: str
    phone: str | None = None
    role: str
    is_active: bool
    created_at: datetime
    last_login_at: datetime | None = None
    addresses: list[ProfileAddressOut]


class LogoutResponse(BaseModel):
    message: str
    revoked_session_id: uuid.UUID
