"""Request dependencies: authentication, authorization, CSRF and rate limiting."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.errors import ForbiddenError, UnauthorizedError
from app.core.security import constant_time_compare, decode_token
from app.core.utils import now_utc
from app.database.session import get_session
from app.models import AuthSession, Customer
from app.repositories import customers as customers_repo

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


@dataclass
class AuthContext:
    customer: Customer
    session: AuthSession
    auth_method: str  # "bearer" | "cookie"
    expires_at: datetime


def client_ip(request: Request) -> str | None:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()[:64]
    return request.client.host if request.client else None


def _extract_token(request: Request) -> tuple[str | None, str]:
    header = request.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        return header[7:].strip(), "bearer"
    cookie = request.cookies.get(settings.session_cookie_name)
    if cookie:
        return cookie, "cookie"
    return None, "none"


def _check_origin_and_csrf(request: Request, auth_method: str) -> None:
    origin = request.headers.get("origin")
    if origin:
        normalized = origin.rstrip("/")
        if normalized not in settings.allowed_origins:
            raise ForbiddenError("Origin is not allowed", code="origin_not_allowed")
    if request.method in SAFE_METHODS:
        return
    if auth_method != "cookie":
        return
    header = request.headers.get("x-csrf-token")
    cookie = request.cookies.get(settings.csrf_cookie_name)
    if not header or not cookie or not constant_time_compare(header, cookie):
        raise ForbiddenError("CSRF validation failed", code="csrf_failed")


async def get_current_auth(
    request: Request, session: AsyncSession = Depends(get_session)
) -> AuthContext:
    token, method = _extract_token(request)
    if not token:
        raise UnauthorizedError("Authentication required", code="authentication_required")
    try:
        payload = decode_token(token)
    except Exception as exc:  # noqa: BLE001
        raise UnauthorizedError("Invalid or expired session", code="invalid_token") from exc

    _check_origin_and_csrf(request, method)

    try:
        session_id = uuid.UUID(payload.get("sid", ""))
        customer_id = uuid.UUID(payload.get("sub", ""))
    except (ValueError, TypeError) as exc:
        raise UnauthorizedError("Invalid session", code="invalid_token") from exc

    auth_session = await customers_repo.get_active_session(session, session_id, now_utc())
    if auth_session is None or auth_session.customer_id != customer_id:
        raise UnauthorizedError("Session has expired or been revoked", code="session_revoked")

    customer = await customers_repo.get_customer(session, customer_id)
    if customer is None or not customer.is_active:
        raise UnauthorizedError("Account is not active", code="account_inactive")

    expiry = auth_session.expires_at
    if expiry.tzinfo is None:
        expiry = expiry.replace(tzinfo=now_utc().tzinfo)
    return AuthContext(
        customer=customer, session=auth_session, auth_method=method, expires_at=expiry
    )


async def require_admin(
    auth: AuthContext = Depends(get_current_auth),
) -> AuthContext:
    if auth.customer.role != "admin":
        raise ForbiddenError("Administrator role required", code="admin_required")
    return auth


async def require_customer(auth: AuthContext = Depends(get_current_auth)) -> AuthContext:
    return auth


__all__ = [
    "AuthContext",
    "get_current_auth",
    "require_admin",
    "require_customer",
    "client_ip",
    "get_session",
]
