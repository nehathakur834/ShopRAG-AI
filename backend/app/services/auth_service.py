"""OTP login, JWT sessions and server-side revocation."""

from __future__ import annotations

import hmac
import uuid
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.errors import ForbiddenError, RateLimitError, UnauthorizedError
from app.core.security import (
    create_access_token,
    create_ws_ticket,
    decode_ws_ticket,
    hash_otp,
    new_csrf_token,
    verify_password,
)
from app.core.utils import normalize_email, now_utc
from app.models import AuthSession, Customer, OtpChallenge, WsTicket
from app.repositories import customers as customers_repo
from app.services import audit

MAX_CHALLENGES_PER_WINDOW = 5
CHALLENGE_WINDOW_MINUTES = 10


async def login(
    session: AsyncSession,
    *,
    email: str,
    password: str | None,
    user_agent: str | None,
    ip_address: str | None,
) -> dict:
    customer = await customers_repo.get_customer_by_email(session, normalize_email(email))
    # Uniform error: never reveal whether an account exists.
    if customer is None or not customer.is_active:
        raise UnauthorizedError("Invalid email or password", code="invalid_credentials")

    passwordless_otp = settings.demo_otp_enabled and (settings.is_demo or settings.is_test)
    password_required = not passwordless_otp
    if password_required and not verify_password(password or "", customer.password_hash):
        raise UnauthorizedError("Invalid email or password", code="invalid_credentials")

    now = now_utc()
    recent = await session.scalar(
        select(func.count())
        .select_from(OtpChallenge)
        .where(
            OtpChallenge.customer_id == customer.id,
            OtpChallenge.created_at > now - timedelta(minutes=CHALLENGE_WINDOW_MINUTES),
        )
    )
    if int(recent or 0) >= MAX_CHALLENGES_PER_WINDOW:
        raise RateLimitError("Too many OTP requests. Try again in a few minutes.")

    if not passwordless_otp:
        raise ForbiddenError(
            "OTP delivery is not configured for this environment.",
            code="otp_delivery_unconfigured",
        )

    challenge = OtpChallenge(
        customer_id=customer.id,
        code_hash="",
        purpose="login",
        max_attempts=settings.otp_max_attempts,
        expires_at=now + timedelta(minutes=settings.otp_ttl_minutes),
    )
    session.add(challenge)
    await session.flush()

    code = settings.demo_otp_code
    challenge.code_hash = hash_otp(code, str(challenge.id))
    await audit.record(
        session,
        actor_id=customer.id,
        actor_role=customer.role,
        action="auth.login_requested",
        resource_type="otp_challenge",
        resource_id=str(challenge.id),
        ip_address=ip_address,
        user_agent=user_agent,
    )
    await session.commit()

    return {
        "challenge_id": challenge.id,
        "otp_required": True,
        "expires_in_seconds": settings.otp_ttl_minutes * 60,
        "message": "A one-time code was issued for this demo account.",
        "demo_otp": code,
        "demo_mode": settings.is_demo,
    }


async def verify_otp(
    session: AsyncSession,
    *,
    challenge_id: uuid.UUID,
    code: str,
    user_agent: str | None,
    ip_address: str | None,
) -> dict:
    now = now_utc()
    challenge = await customers_repo.get_challenge_for_update(session, challenge_id)
    if challenge is None:
        raise UnauthorizedError("Invalid or expired verification code", code="invalid_otp")
    if challenge.consumed_at is not None:
        raise UnauthorizedError("This code has already been used", code="otp_already_used")
    if challenge.expires_at <= now:
        raise UnauthorizedError("This verification code has expired", code="otp_expired")
    if challenge.attempts >= challenge.max_attempts:
        raise UnauthorizedError(
            "Too many failed attempts. Request a new code.", code="otp_attempts_exceeded"
        )
    if not settings.demo_otp_enabled and settings.is_demo is False:
        raise ForbiddenError("Mock OTP is disabled", code="mock_otp_forbidden")

    candidate = hash_otp(code.strip(), str(challenge.id))
    if not hmac.compare_digest(challenge.code_hash, candidate):
        challenge.attempts += 1
        await session.commit()
        raise UnauthorizedError("Incorrect verification code", code="invalid_otp")

    customer = await customers_repo.get_customer(session, challenge.customer_id)
    if customer is None or not customer.is_active:
        raise UnauthorizedError("Account is not active", code="account_inactive")

    challenge.consumed_at = now
    customer.last_login_at = now

    auth_session = AuthSession(
        customer_id=customer.id,
        jti=str(uuid.uuid4()),
        user_agent=(user_agent or "")[:400] or None,
        ip_address=ip_address,
        expires_at=now + timedelta(minutes=settings.access_token_ttl_minutes),
        last_seen_at=now,
    )
    session.add(auth_session)
    await session.flush()

    access_token, expires_at = create_access_token(
        customer_id=str(customer.id),
        session_id=str(auth_session.id),
        role=customer.role,
    )
    csrf_token = new_csrf_token()
    await audit.record(
        session,
        actor_id=customer.id,
        actor_role=customer.role,
        action="auth.login_succeeded",
        resource_type="auth_session",
        resource_id=str(auth_session.id),
        ip_address=ip_address,
        user_agent=user_agent,
    )
    await session.commit()

    return {
        "access_token": access_token,
        "token_type": "bearer",
        "expires_at": expires_at,
        "csrf_token": csrf_token,
        "customer": customer,
        "session_id": auth_session.id,
    }


async def logout(
    session: AsyncSession,
    *,
    session_id: uuid.UUID,
    customer_id: uuid.UUID,
    role: str,
    ip_address: str | None,
    user_agent: str | None,
) -> uuid.UUID:
    revoked = await customers_repo.revoke_session(session, session_id, now_utc())
    await audit.record(
        session,
        actor_id=customer_id,
        actor_role=role,
        action="auth.logout",
        resource_type="auth_session",
        resource_id=str(session_id),
        ip_address=ip_address,
        user_agent=user_agent,
        meta={"already_revoked": not revoked},
    )
    await session.commit()
    return session_id


def customer_out(customer: Customer) -> dict:
    return {
        "id": customer.id,
        "email": customer.email,
        "full_name": customer.full_name,
        "role": customer.role,
        "phone": customer.phone,
    }


async def issue_ws_ticket(
    session: AsyncSession, *, customer_id: uuid.UUID, session_id: uuid.UUID
) -> tuple[str, int]:
    ticket = create_ws_ticket(str(customer_id), str(session_id))
    payload = decode_ws_ticket(ticket)
    session.add(
        WsTicket(
            customer_id=customer_id,
            session_id=session_id,
            jti=payload["jti"],
            expires_at=now_utc() + timedelta(seconds=settings.ws_ticket_ttl_seconds),
        )
    )
    await session.commit()
    return ticket, settings.ws_ticket_ttl_seconds


async def consume_ws_ticket(session: AsyncSession, jti: str) -> WsTicket | None:
    ticket = await customers_repo.get_ws_ticket_for_update(session, jti)
    if ticket is None or ticket.used_at is not None or ticket.expires_at <= now_utc():
        return None
    ticket.used_at = now_utc()
    await session.commit()
    return ticket
