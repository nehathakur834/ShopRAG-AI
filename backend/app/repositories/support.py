"""Support ticket data access."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import SupportTicket


async def create_ticket(session: AsyncSession, **kwargs) -> SupportTicket:
    ticket = SupportTicket(**kwargs)
    session.add(ticket)
    await session.flush()
    return ticket


async def get_ticket(
    session: AsyncSession, customer_id: uuid.UUID, ticket_id: uuid.UUID
) -> SupportTicket | None:
    result = await session.execute(
        select(SupportTicket).where(
            SupportTicket.id == ticket_id, SupportTicket.customer_id == customer_id
        )
    )
    return result.scalar_one_or_none()


async def list_tickets(
    session: AsyncSession,
    customer_id: uuid.UUID,
    *,
    page: int = 1,
    page_size: int = 10,
    status: str | None = None,
) -> tuple[list[SupportTicket], int]:
    filters = [SupportTicket.customer_id == customer_id]
    if status:
        filters.append(SupportTicket.status == status)
    total = await session.scalar(
        select(func.count()).select_from(SupportTicket).where(*filters)
    ) or 0
    stmt = (
        select(SupportTicket)
        .where(*filters)
        .order_by(SupportTicket.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    result = await session.execute(stmt)
    return list(result.scalars().all()), int(total)


async def admin_list_tickets(
    session: AsyncSession, *, page: int = 1, page_size: int = 20, status: str | None = None
) -> tuple[list[SupportTicket], int]:
    filters = []
    if status:
        filters.append(SupportTicket.status == status)
    total = await session.scalar(
        select(func.count()).select_from(SupportTicket).where(*filters)
    ) or 0
    stmt = (
        select(SupportTicket)
        .where(*filters)
        .order_by(SupportTicket.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    result = await session.execute(stmt)
    return list(result.scalars().all()), int(total)
