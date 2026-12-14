"""Password hashing, JWT issuing/verification, HMAC and ticket helpers."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

from app.core.config import settings

_hasher = PasswordHasher()

JWT_ISSUER = "shopassist-live"


# --------------------------------------------------------------------------- #
# Passwords / codes
# --------------------------------------------------------------------------- #
def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    if not password_hash:
        return False
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError, ValueError):
        return False


def hash_otp(code: str, challenge_id: str) -> str:
    """Keyed hash so a leaked OTP table alone cannot reveal demo codes."""
    return hmac.new(
        settings.jwt_secret.encode("utf-8"),
        f"{challenge_id}:{code}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def constant_time_compare(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


def new_csrf_token() -> str:
    return secrets.token_urlsafe(32)


# --------------------------------------------------------------------------- #
# JWT
# --------------------------------------------------------------------------- #
def _encode(payload: dict[str, Any]) -> str:
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def create_access_token(
    customer_id: str,
    session_id: str,
    role: str,
    ttl_minutes: int | None = None,
) -> tuple[str, datetime]:
    now = datetime.now(timezone.utc)
    expires = now + timedelta(minutes=ttl_minutes or settings.access_token_ttl_minutes)
    token = _encode(
        {
            "sub": customer_id,
            "sid": session_id,
            "role": role,
            "typ": "access",
            "iat": int(now.timestamp()),
            "exp": int(expires.timestamp()),
            "iss": JWT_ISSUER,
            "jti": str(uuid.uuid4()),
        }
    )
    return token, expires


def decode_token(token: str, expected_type: str = "access") -> dict[str, Any]:
    payload = jwt.decode(
        token,
        settings.jwt_secret,
        algorithms=[settings.jwt_algorithm],
        issuer=JWT_ISSUER,
        options={"require": ["exp", "sub", "iss"]},
    )
    if payload.get("typ") != expected_type:
        raise jwt.InvalidTokenError("unexpected token type")
    return payload


def create_cancellation_token(
    customer_id: str,
    order_id: str,
    order_version: int,
    ttl_seconds: int = 300,
) -> str:
    now = datetime.now(timezone.utc)
    return _encode(
        {
            "sub": customer_id,
            "oid": order_id,
            "ver": order_version,
            "typ": "cancel_confirm",
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(seconds=ttl_seconds)).timestamp()),
            "iss": JWT_ISSUER,
            "jti": str(uuid.uuid4()),
        }
    )


def decode_cancellation_token(token: str) -> dict[str, Any]:
    return decode_token(token, expected_type="cancel_confirm")


def create_ws_ticket(customer_id: str, session_id: str, jti: str | None = None) -> str:
    now = datetime.now(timezone.utc)
    return _encode(
        {
            "sub": customer_id,
            "sid": session_id,
            "typ": "ws",
            "jti": jti or str(uuid.uuid4()),
            "iat": int(now.timestamp()),
            "exp": int(
                (now + timedelta(seconds=settings.ws_ticket_ttl_seconds)).timestamp()
            ),
            "iss": JWT_ISSUER,
        }
    )


def decode_ws_ticket(token: str) -> dict[str, Any]:
    return decode_token(token, expected_type="ws")


# --------------------------------------------------------------------------- #
# Delivery webhook signatures
# --------------------------------------------------------------------------- #
def sign_delivery_payload(timestamp: str, raw_body: bytes) -> str:
    message = timestamp.encode("utf-8") + b"." + raw_body
    return hmac.new(
        settings.delivery_webhook_secret.encode("utf-8"), message, hashlib.sha256
    ).hexdigest()


def verify_delivery_signature(timestamp: str, raw_body: bytes, signature: str) -> bool:
    expected = sign_delivery_payload(timestamp, raw_body)
    return hmac.compare_digest(expected, signature.strip().lower())


def is_fresh_timestamp(timestamp: str, tolerance_seconds: int) -> bool:
    try:
        ts = int(timestamp)
    except (TypeError, ValueError):
        return False
    now = int(datetime.now(timezone.utc).timestamp())
    return abs(now - ts) <= tolerance_seconds
