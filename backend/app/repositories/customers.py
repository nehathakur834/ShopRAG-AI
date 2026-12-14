"""Customer, session and OTP persistence helpers."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuthSession, Customer, OtpChallenge, WsTicket


async def get_customer(session: AsyncSession, customer_id: uuid.UUID) -> Customer | None:
    return await session.get(Customer, customer_id)


async def get_customer_by_email(session: AsyncSession, email: str) -> Customer | None:
    result = await session.execute(select(Customer).where(Customer.email == email))
    return result.scalar_one_or_none()


async def get_active_session(
    session: AsyncSession, session_id: uuid.UUID, now: datetime
) -> AuthSession | None:
    result = await session.execute(
        select(AuthSession).where(
            AuthSession.id == session_id,
            AuthSession.revoked_at.is_(None),
            AuthSession.expires_at > now,
        )
    )
    return result.scalar_one_or_none()


async def revoke_session(session: AsyncSession, session_id: uuid.UUID, now: datetime) -> bool:
    result = await session.execute(
        update(AuthSession)
        .where(AuthSession.id == session_id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    return result.rowcount > 0


async def get_challenge_for_update(
    session: AsyncSession, challenge_id: uuid.UUID
) -> OtpChallenge | None:
    result = await session.execute(
        select(OtpChallenge).where(OtpChallenge.id == challenge_id).with_for_update()
    )
    return result.scalar_one_or_none()


async def get_ws_ticket_for_update(session: AsyncSession, jti: str) -> WsTicket | None:
    result = await session.execute(
        select(WsTicket).where(WsTicket.jti == jti).with_for_update()
    )
    return result.scalar_one_or_none()
