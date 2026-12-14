"""Carrier delivery webhook with HMAC signature and replay protection."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, Header, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.errors import UnauthorizedError, ValidationError
from app.core.security import is_fresh_timestamp, verify_delivery_signature
from app.database.session import get_session
from app.schemas.delivery import DeliveryWebhookPayload
from app.services import delivery_service

router = APIRouter(prefix="/api/webhooks", tags=["webhooks"])


@router.post("/delivery")
async def delivery_webhook(
    request: Request,
    x_timestamp: str | None = Header(default=None, alias="X-Timestamp"),
    x_signature: str | None = Header(default=None, alias="X-Signature"),
    session: AsyncSession = Depends(get_session),
) -> dict:
    raw = await request.body()
    if not x_timestamp or not x_signature:
        raise UnauthorizedError("Missing webhook signature headers", code="missing_signature")
    if not is_fresh_timestamp(x_timestamp, settings.delivery_webhook_tolerance_seconds):
        raise UnauthorizedError(
            "Webhook timestamp is outside the tolerance window", code="stale_webhook"
        )
    if not verify_delivery_signature(x_timestamp, raw, x_signature):
        raise UnauthorizedError("Invalid webhook signature", code="invalid_signature")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise ValidationError("Webhook body must be valid JSON", code="invalid_webhook_body") from exc

    payload = DeliveryWebhookPayload.model_validate(data)
    result = await delivery_service.ingest_event(session, payload)
    return result
