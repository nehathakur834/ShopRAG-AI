"""Publish committed outbox events to the owning customer only."""

from __future__ import annotations

import json
import logging
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.utils import ensure_utc, now_utc
from app.database.session import session_scope
from app.models import Outbox
from app.realtime.hub import hub

logger = logging.getLogger(__name__)


def _event_from_outbox(row: Outbox) -> dict:
    return {
        "id": str(row.id),
        "type": row.event_type,
        "order_id": str(row.aggregate_id) if row.aggregate_type == "order" else None,
        "event_id": str(row.id),
        "occurred_at": ensure_utc(row.created_at).isoformat() if row.created_at else None,
        "title": row.payload.get("title") if row.payload else None,
        "body": row.payload.get("body") if row.payload else None,
        "payload": row.payload or {},
    }


async def deliver_event(customer_id: uuid.UUID | None, event: dict) -> int:
    if customer_id is None:
        return 0
    delivered = await hub.send_to_customer(customer_id, {"kind": "event", **event})
    return delivered


async def publish_pending_for_customer(customer_id: uuid.UUID) -> int:
    """Immediate post-commit delivery; the outbox worker retries if this fails."""
    async with session_scope() as session:
        rows = (
            await session.execute(
                select(Outbox)
                .where(Outbox.customer_id == customer_id, Outbox.status == "PENDING")
                .order_by(Outbox.created_at)
            )
        ).scalars().all()
        count = 0
        for row in rows:
            try:
                await deliver_event(customer_id, _event_from_outbox(row))
                row.status = "PUBLISHED"
                row.published_at = now_utc()
                count += 1
            except Exception as exc:  # noqa: BLE001
                row.last_error = str(exc)[:500]
    return count


def _redis_channel(customer_id: uuid.UUID) -> str:
    return f"shopassist:customer:{customer_id}"


async def publish_redis(customer_id: uuid.UUID, event: dict) -> None:
    """Optional cross-worker fan-out. Redis is not required for single worker."""
    if not settings.redis_url:
        return
    try:
        from redis import asyncio as aioredis

        client = aioredis.from_url(settings.redis_url)
        try:
            await client.publish(_redis_channel(customer_id), json.dumps(event))
        finally:
            await client.aclose()
    except Exception as exc:  # noqa: BLE001
        logger.warning("redis publish failed: %s", exc)
