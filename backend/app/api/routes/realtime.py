"""Durable notification history (resume missed websocket events)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, require_customer
from app.core.utils import ensure_utc
from app.database.session import get_session
from app.models import Notification

router = APIRouter(prefix="/api", tags=["realtime"])


@router.get("/notifications")
async def notifications(
    limit: int = Query(20, ge=1, le=100),
    unread_only: bool = Query(False),
    auth: AuthContext = Depends(require_customer),
    session: AsyncSession = Depends(get_session),
) -> dict:
    stmt = select(Notification).where(Notification.customer_id == auth.customer.id)
    if unread_only:
        stmt = stmt.where(Notification.read_at.is_(None))
    stmt = stmt.order_by(Notification.created_at.desc()).limit(limit)
    rows = (await session.execute(stmt)).scalars().all()
    return {
        "items": [
            {
                "id": str(n.id),
                "event_type": n.event_type,
                "title": n.title,
                "body": n.body,
                "order_id": str(n.order_id) if n.order_id else None,
                "created_at": ensure_utc(n.created_at).isoformat(),
                "payload": n.payload,
                "read": n.read_at is not None,
            }
            for n in rows
        ]
    }
