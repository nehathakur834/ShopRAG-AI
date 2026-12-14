"""Chat session/message persistence scoped to a customer."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import ChatMessage, ChatSession


async def create_session(session: AsyncSession, customer_id: uuid.UUID) -> ChatSession:
    chat = ChatSession(customer_id=customer_id, context={})
    session.add(chat)
    await session.flush()
    return chat


async def get_session(
    session: AsyncSession, customer_id: uuid.UUID, session_id: uuid.UUID
) -> ChatSession | None:
    stmt = (
        select(ChatSession)
        .where(ChatSession.id == session_id, ChatSession.customer_id == customer_id)
        .options(selectinload(ChatSession.messages))
    )
    result = await session.execute(stmt)
    return result.scalar_one_or_none()


async def get_session_for_update(
    session: AsyncSession, customer_id: uuid.UUID, session_id: uuid.UUID
) -> ChatSession | None:
    stmt = (
        select(ChatSession)
        .where(ChatSession.id == session_id, ChatSession.customer_id == customer_id)
        .with_for_update()
    )
    result = await session.execute(stmt)
    return result.scalar_one_or_none()


async def latest_active_session(
    session: AsyncSession, customer_id: uuid.UUID, within_minutes: int = 120
) -> ChatSession | None:
    cutoff = datetime.utcnow() - timedelta(minutes=within_minutes)
    stmt = (
        select(ChatSession)
        .where(ChatSession.customer_id == customer_id, ChatSession.last_activity_at >= cutoff)
        .order_by(ChatSession.last_activity_at.desc())
        .limit(1)
    )
    result = await session.execute(stmt)
    return result.scalar_one_or_none()


async def session_messages(
    session: AsyncSession, customer_id: uuid.UUID, session_id: uuid.UUID, limit: int = 100
) -> list[ChatMessage]:
    owned = await session.scalar(
        select(ChatSession.id).where(
            ChatSession.id == session_id, ChatSession.customer_id == customer_id
        )
    )
    if not owned:
        return []
    stmt = (
        select(ChatMessage)
        .where(ChatMessage.session_id == session_id)
        .order_by(ChatMessage.created_at.desc())
        .limit(limit)
    )
    result = await session.execute(stmt)
    return list(reversed(result.scalars().all()))


async def count_messages(session: AsyncSession, session_id: uuid.UUID) -> int:
    return int(
        await session.scalar(
            select(func.count()).select_from(ChatMessage).where(ChatMessage.session_id == session_id)
        )
        or 0
    )
