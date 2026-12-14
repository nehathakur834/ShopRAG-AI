"""Delivery event ingestion: dedupe, ordering, transitions, outbox."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ConflictError, NotFoundError
from app.core.utils import ensure_utc, now_utc
from app.models import DeliveryEvent, Order, Shipment
from app.repositories import orders as orders_repo
from app.services import notifications, serializers

ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "LABEL_CREATED": {"PICKED_UP", "IN_TRANSIT", "DELAYED", "FAILED_ATTEMPT", "RETURNED"},
    "PICKED_UP": {"IN_TRANSIT", "OUT_FOR_DELIVERY", "DELAYED", "FAILED_ATTEMPT", "RETURNED"},
    "IN_TRANSIT": {"OUT_FOR_DELIVERY", "DELAYED", "FAILED_ATTEMPT", "RETURNED"},
    "OUT_FOR_DELIVERY": {"DELIVERED", "DELAYED", "FAILED_ATTEMPT", "RETURNED"},
    "DELAYED": {"IN_TRANSIT", "OUT_FOR_DELIVERY", "DELIVERED", "FAILED_ATTEMPT", "RETURNED"},
    "FAILED_ATTEMPT": {"OUT_FOR_DELIVERY", "DELIVERED", "DELAYED", "RETURNED"},
    "DELIVERED": set(),
    "RETURNED": set(),
}

EVENT_TYPES = {
    "PICKED_UP": "ORDER_SHIPPED",
    "IN_TRANSIT": "ORDER_SHIPPED",
    "OUT_FOR_DELIVERY": "OUT_FOR_DELIVERY",
    "DELIVERED": "ORDER_DELIVERED",
    "DELAYED": "DELIVERY_DELAYED",
    "FAILED_ATTEMPT": "DELIVERY_DELAYED",
    "RETURNED": "RETURNED_TO_SENDER",
}

TITLES = {
    "PICKED_UP": "Shipment picked up",
    "IN_TRANSIT": "Shipment in transit",
    "OUT_FOR_DELIVERY": "Out for delivery",
    "DELIVERED": "Order delivered",
    "DELAYED": "Delivery delayed",
    "FAILED_ATTEMPT": "Delivery attempt failed",
    "RETURNED": "Shipment returned to sender",
}


async def _find_shipment(session: AsyncSession, tracking_number: str) -> Shipment | None:
    result = await session.execute(
        select(Shipment).where(Shipment.tracking_number == tracking_number).with_for_update()
    )
    return result.scalar_one_or_none()


async def ingest_event(session: AsyncSession, payload) -> dict:
    """Persist a delivery event. Returns {duplicate|stale|applied} info."""
    existing = await orders_repo.delivery_event_exists(session, payload.event_id)
    if existing is not None:
        return {
            "status": "duplicate",
            "event_id": payload.event_id,
            "message": "This event id was already processed.",
            "duplicate": True,
        }

    shipment = await _find_shipment(session, payload.tracking_number)
    if shipment is None:
        raise NotFoundError("Unknown tracking number", code="unknown_tracking_number")

    order = await session.get(Order, shipment.order_id)
    if order is None:
        raise NotFoundError("Order not found for shipment", code="order_not_found")
    if order.status == "CANCELLED":
        raise ConflictError(
            "This order was cancelled; shipment events cannot change it.",
            code="order_cancelled",
        )

    occurred = ensure_utc(payload.occurred_at)
    stale = occurred < ensure_utc(shipment.last_update_at)
    if not stale:
        allowed = ALLOWED_TRANSITIONS.get(shipment.status, set())
        if payload.status != shipment.status and payload.status not in allowed:
            raise ConflictError(
                f"Invalid delivery transition {shipment.status} -> {payload.status}",
                code="invalid_transition",
            )

    sequence = await orders_repo.next_delivery_sequence(session, shipment.id)
    event = DeliveryEvent(
        shipment_id=shipment.id,
        external_event_id=payload.event_id,
        status=payload.status,
        occurred_at=occurred,
        received_at=now_utc(),
        reason=payload.reason,
        location=payload.location,
        sequence=sequence,
        payload=payload.model_dump(mode="json"),
    )
    session.add(event)

    if stale:
        # Keep the audit trail but never regress shipment/order state.
        await session.commit()
        return {
            "status": "accepted_stale",
            "event_id": payload.event_id,
            "message": "Event was older than the current shipment state; it was stored for audit only.",
            "stale": True,
            "shipment_status": shipment.status,
        }

    if payload.carrier:
        shipment.carrier = payload.carrier
    shipment.status = payload.status
    shipment.last_update_at = occurred
    if payload.eta:
        shipment.eta = ensure_utc(payload.eta)
    if payload.status == "DELAYED":
        shipment.delay_reason = payload.reason or "Carrier reported a delay"
    elif payload.status in {"OUT_FOR_DELIVERY", "DELIVERED", "IN_TRANSIT"} and payload.reason:
        shipment.delay_reason = None
    if payload.status == "FAILED_ATTEMPT":
        shipment.failed_attempts += 1

    new_order_status = serializers.delivery_status_to_order_status(payload.status)
    status_changed = False
    if new_order_status and order.status != new_order_status and order.status != "CANCELLED":
        # Never move a delivered order backwards.
        if order.status == "DELIVERED" and new_order_status != "DELIVERED":
            new_order_status = None
        else:
            order.status = new_order_status
            order.version += 1
            status_changed = True
            if new_order_status == "DELIVERED":
                order.delivered_at = occurred

    await orders_repo.add_order_event(
        session,
        order.id,
        EVENT_TYPES.get(payload.status, payload.status),
        f"{TITLES.get(payload.status, payload.status)}"
        + (f" — {payload.reason}" if payload.reason else ""),
        actor="carrier",
        payload={
            "external_event_id": payload.event_id,
            "tracking_number": shipment.tracking_number,
            "status": payload.status,
            "location": payload.location,
        },
    )

    event_type = EVENT_TYPES.get(payload.status, "DELIVERY_DELAYED")
    body_parts = [f"{TITLES.get(payload.status, payload.status)} for {order.order_number}."]
    if payload.location:
        body_parts.append(f"Location: {payload.location}.")
    if payload.reason:
        body_parts.append(f"Reason: {payload.reason}.")
    if shipment.eta:
        body_parts.append(f"ETA: {ensure_utc(shipment.eta).strftime('%d %b %Y')}.")
    await notifications.notify_and_enqueue(
        session,
        customer_id=order.customer_id,
        order_id=order.id,
        event_type=event_type,
        title=f"{TITLES.get(payload.status, payload.status)} — {order.order_number}",
        body=" ".join(body_parts),
        payload={
            "order_number": order.order_number,
            "tracking_number": shipment.tracking_number,
            "shipment_status": payload.status,
            "order_status": order.status,
            "location": payload.location,
            "reason": payload.reason,
            "eta": ensure_utc(shipment.eta).isoformat() if shipment.eta else None,
        },
    )

    await session.commit()

    from app.realtime.publisher import publish_pending_for_customer

    await publish_pending_for_customer(order.customer_id)

    return {
        "status": "applied",
        "event_id": payload.event_id,
        "shipment_status": shipment.status,
        "order_status": order.status,
        "order_number": order.order_number,
        "order_status_changed": status_changed,
        "notification_title": TITLES.get(payload.status, payload.status),
    }


async def simulate_event(
    session: AsyncSession,
    *,
    order_id: uuid.UUID,
    status: str,
    reason: str | None,
    location: str | None,
    external_event_id: str | None,
    customer_id: uuid.UUID | None = None,
) -> dict:
    """Admin demo simulator: builds and processes a simulated carrier event."""
    stmt = select(Shipment).where(Shipment.order_id == order_id)
    shipment = (await session.execute(stmt)).scalar_one_or_none()
    if shipment is None:
        raise NotFoundError("This order has no shipment to update", code="shipment_not_found")
    if customer_id is not None:
        order = await session.get(Order, order_id)
        if order is None or order.customer_id != customer_id:
            raise NotFoundError("Order not found", code="order_not_found")

    from app.schemas.delivery import DeliveryWebhookPayload

    payload = DeliveryWebhookPayload(
        event_id=external_event_id or f"SIM-{uuid.uuid4().hex[:16]}",
        tracking_number=shipment.tracking_number,
        status=status,
        occurred_at=now_utc(),
        reason=reason,
        location=location or "Demo hub",
        eta=shipment.eta,
    )
    result = await ingest_event(session, payload)
    result["simulated"] = True
    return result
