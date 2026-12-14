"""Durable notifications plus transactional outbox rows."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.utils import now_utc
from app.models import Notification, Outbox


async def create_notification(
    session: AsyncSession,
    *,
    customer_id: uuid.UUID,
    event_type: str,
    title: str,
    body: str,
    order_id: uuid.UUID | None = None,
    payload: dict | None = None,
    occurred_at: datetime | None = None,
) -> Notification:
    notification = Notification(
        customer_id=customer_id,
        order_id=order_id,
        event_type=event_type,
        title=title[:160],
        body=body[:500],
        payload=payload or {},
        created_at=occurred_at or now_utc(),
    )
    session.add(notification)
    await session.flush()
    return notification


async def enqueue_event(
    session: AsyncSession,
    *,
    customer_id: uuid.UUID | None,
    aggregate_type: str,
    aggregate_id: uuid.UUID,
    event_type: str,
    payload: dict,
) -> Outbox:
    outbox = Outbox(
        aggregate_type=aggregate_type,
        aggregate_id=aggregate_id,
        customer_id=customer_id,
        event_type=event_type,
        payload=payload,
        status="PENDING",
        available_at=now_utc(),
    )
    session.add(outbox)
    await session.flush()
    return outbox


async def notify_and_enqueue(
    session: AsyncSession,
    *,
    customer_id: uuid.UUID,
    order_id: uuid.UUID | None,
    event_type: str,
    title: str,
    body: str,
    payload: dict | None = None,
    aggregate_type: str = "order",
    aggregate_id: uuid.UUID | None = None,
) -> Outbox:
    notification = await create_notification(
        session,
        customer_id=customer_id,
        event_type=event_type,
        title=title,
        body=body,
        order_id=order_id,
        payload=payload,
    )
    outbox = await enqueue_event(
        session,
        customer_id=customer_id,
        aggregate_type=aggregate_type,
        aggregate_id=aggregate_id or order_id or notification.id,
        event_type=event_type,
        payload={
            **(payload or {}),
            "notification_id": str(notification.id),
            "title": title,
            "body": body,
            "created_at": now_utc().isoformat(),
        },
    )
    return outbox
