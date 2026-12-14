"""Scheduled cleanup of expired authentication artefacts and idempotency keys.

Expiry timestamps already hold the authority for rejection; this worker keeps
the tables from growing without bound in a long-running demo.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime

from sqlalchemy import delete

from app.core.config import settings
from app.core.utils import now_utc
from app.database.session import session_scope
from app.models import AuthSession, IdempotencyKey, OtpChallenge, WsTicket

logger = logging.getLogger(__name__)


async def cleanup_expired(*, now: datetime | None = None) -> dict[str, int]:
    cutoff = now or now_utc()
    async with session_scope() as session:
        ws = await session.execute(delete(WsTicket).where(WsTicket.expires_at < cutoff))
        otp = await session.execute(
            delete(OtpChallenge).where(OtpChallenge.expires_at < cutoff)
        )
        sessions = await session.execute(
            delete(AuthSession).where(AuthSession.expires_at < cutoff)
        )
        keys = await session.execute(
            delete(IdempotencyKey).where(IdempotencyKey.expires_at < cutoff)
        )
        return {
            "ws_tickets": ws.rowcount or 0,
            "otp_challenges": otp.rowcount or 0,
            "auth_sessions": sessions.rowcount or 0,
            "idempotency_keys": keys.rowcount or 0,
        }


async def run_cleanup_worker(
    stop: asyncio.Event, interval_seconds: float | None = None
) -> None:
    interval = interval_seconds or settings.cleanup_interval_seconds
    while not stop.is_set():
        try:
            counts = await cleanup_expired()
            if any(counts.values()):
                logger.info("cleanup removed expired rows: %s", counts)
        except Exception as exc:  # noqa: BLE001 - a cleanup failure must not stop the app
            logger.warning("cleanup failed: %s", exc)
        try:
            await asyncio.wait_for(stop.wait(), timeout=interval)
        except asyncio.TimeoutError:
            continue
