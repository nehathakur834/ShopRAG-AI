"""Transactional outbox worker using FOR UPDATE SKIP LOCKED."""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import timedelta

from sqlalchemy import select

from app.core.config import settings
from app.core.utils import now_utc
from app.database.session import session_scope
from app.models import Outbox
from app.realtime.publisher import _event_from_outbox, deliver_event, publish_redis

logger = logging.getLogger(__name__)
WORKER_ID = uuid.uuid4().hex


async def _claim_batch(limit: int = 25) -> list[dict]:
    async with session_scope() as session:
        # Recover claims abandoned by a crashed worker.
        stale = (
            await session.execute(
                select(Outbox)
                .where(
                    Outbox.status == "PROCESSING",
                    Outbox.available_at < now_utc() - timedelta(minutes=5),
                )
                .limit(20)
            )
        ).scalars().all()
        for row in stale:
            row.status = "PENDING"

        rows = (
            (
                await session.execute(
                    select(Outbox)
                    .where(
                        Outbox.status == "PENDING",
                        Outbox.available_at <= now_utc(),
                    )
                    .order_by(Outbox.created_at)
                    .limit(limit)
                    .with_for_update(skip_locked=True, of=Outbox)
                )
            )
            .scalars()
            .all()
        )
        claims = []
        for row in rows:
            row.status = "PROCESSING"
            row.attempts = (row.attempts or 0) + 1
            claims.append(
                {
                    "id": row.id,
                    "customer_id": row.customer_id,
                    "event": _event_from_outbox(row),
                    "attempts": row.attempts,
                }
            )
        return claims


async def process_batch() -> int:
    claims = await _claim_batch()
    if not claims:
        return 0

    async with session_scope() as session:
        for claim in claims:
            row = await session.get(Outbox, claim["id"])
            if row is None:
                continue
            try:
                if claim["customer_id"] is not None:
                    await deliver_event(claim["customer_id"], claim["event"])
                    await publish_redis(claim["customer_id"], claim["event"])
                row.status = "PUBLISHED"
                row.published_at = now_utc()
                row.last_error = None
            except Exception as exc:  # noqa: BLE001
                row.last_error = str(exc)[:500]
                if claim["attempts"] >= settings.outbox_max_attempts:
                    row.status = "FAILED"
                else:
                    row.status = "PENDING"
                    backoff = min(60, 2 ** max(0, claim["attempts"]))
                    row.available_at = now_utc() + timedelta(seconds=backoff)
                logger.warning("outbox %s delivery failed: %s", row.id, exc)
    return len(claims)


async def run_outbox_worker(stop: asyncio.Event) -> None:
    logger.info("Outbox worker %s started", WORKER_ID)
    while not stop.is_set():
        try:
            processed = await process_batch()
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            logger.exception("outbox loop error: %s", exc)
            processed = 0
        interval = settings.outbox_poll_seconds if not processed else 0.05
        try:
            await asyncio.wait_for(stop.wait(), timeout=max(0.05, interval))
        except asyncio.TimeoutError:
            continue
    logger.info("Outbox worker %s stopped", WORKER_ID)
