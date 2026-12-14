"""Authenticated customer websocket: single-use ticket, origin check, heartbeat."""

from __future__ import annotations

import asyncio
import logging
import uuid

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect
from sqlalchemy import select

from app.core.config import settings
from app.core.security import decode_ws_ticket
from app.core.utils import ensure_utc, now_utc
from app.database.session import session_scope
from app.models import Notification
from app.realtime.hub import hub
from app.repositories import customers as customers_repo
from app.services import auth_service

logger = logging.getLogger(__name__)
router = APIRouter(tags=["realtime"])

HEARTBEAT_SECONDS = 25


def _origin_allowed(origin: str | None) -> bool:
    if not origin:
        # Native/non-browser clients do not send Origin; the ticket is still required.
        return True
    return origin.rstrip("/") in settings.allowed_origins


@router.websocket("/ws/customer")
async def customer_socket(websocket: WebSocket, ticket: str | None = Query(default=None)) -> None:
    origin = websocket.headers.get("origin")
    if not _origin_allowed(origin):
        await websocket.close(code=4403)
        return
    if not ticket:
        await websocket.close(code=4401)
        return
    try:
        payload = decode_ws_ticket(ticket)
    except Exception:  # noqa: BLE001
        await websocket.close(code=4401)
        return

    async with session_scope() as session:
        record = await auth_service.consume_ws_ticket(session, payload.get("jti", ""))
        if record is None:
            await websocket.close(code=4401)
            return
        auth_session = await customers_repo.get_active_session(
            session, record.session_id, now_utc()
        )
        if auth_session is None:
            await websocket.close(code=4401)
            return
        customer_id = record.customer_id

        rows = (
            (
                await session.execute(
                    select(Notification)
                    .where(Notification.customer_id == customer_id)
                    .order_by(Notification.created_at.desc())
                    .limit(10)
                )
            )
            .scalars()
            .all()
        )
        replay = [
            {
                "id": str(n.id),
                "type": n.event_type,
                "title": n.title,
                "body": n.body,
                "order_id": str(n.order_id) if n.order_id else None,
                "occurred_at": ensure_utc(n.created_at).isoformat(),
                "payload": n.payload,
            }
            for n in rows
        ]

    await websocket.accept()
    await hub.connect(customer_id, websocket)
    try:
        await websocket.send_json(
            {
                "kind": "connected",
                "customer_id": str(customer_id),
                "heartbeat_seconds": HEARTBEAT_SECONDS,
            }
        )
        if replay:
            await websocket.send_json({"kind": "replay", "items": replay})

        while True:
            try:
                message = await asyncio.wait_for(
                    websocket.receive_text(), timeout=HEARTBEAT_SECONDS
                )
                if message and message.strip().lower() in {"ping", '{"type":"ping"}'}:
                    await websocket.send_json({"kind": "pong"})
            except asyncio.TimeoutError:
                await websocket.send_json({"kind": "heartbeat"})
    except WebSocketDisconnect:
        pass
    except Exception as exc:  # noqa: BLE001
        logger.info("websocket closed for %s: %s", customer_id, exc)
    finally:
        await hub.disconnect(customer_id, websocket)
