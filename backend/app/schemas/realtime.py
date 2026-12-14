"""Realtime websocket ticket schemas."""

from __future__ import annotations

from pydantic import BaseModel


class WsTicketResponse(BaseModel):
    ticket: str
    expires_in_seconds: int
    websocket_url: str


class NotificationOut(BaseModel):
    id: str
    event_type: str
    title: str
    body: str
    order_id: str | None
    created_at: str
    payload: dict | None = None
