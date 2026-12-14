"""Idempotency helpers scoped to actor + operation."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ConflictError
from app.core.utils import now_utc
from app.models import IdempotencyKey


def request_fingerprint(payload: dict) -> str:
    canonical = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


async def get_replay(
    session: AsyncSession,
    actor_id: uuid.UUID,
    operation: str,
    key: str,
    fingerprint: str,
) -> dict | None:
    result = await session.execute(
        select(IdempotencyKey).where(
            IdempotencyKey.actor_id == actor_id,
            IdempotencyKey.operation == operation,
            IdempotencyKey.key == key,
        )
    )
    record = result.scalar_one_or_none()
    if not record:
        return None
    if record.request_hash != fingerprint:
        raise ConflictError(
            "This idempotency key was already used with a different request payload",
            code="idempotency_key_reused",
        )
    if record.expires_at <= now_utc():
        return None
    return {"status": record.response_status, "body": record.response_body}


async def store(
    session: AsyncSession,
    actor_id: uuid.UUID,
    operation: str,
    key: str,
    fingerprint: str,
    status: int,
    body: dict,
    ttl_hours: int = 24,
) -> None:
    session.add(
        IdempotencyKey(
            actor_id=actor_id,
            operation=operation,
            key=key,
            request_hash=fingerprint,
            response_status=status,
            response_body=body,
            expires_at=now_utc() + timedelta(hours=ttl_hours),
        )
    )
    await session.flush()
