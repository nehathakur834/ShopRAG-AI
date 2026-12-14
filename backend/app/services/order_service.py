"""Order queries, cancellation preview and atomic cancellation."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.errors import ConflictError, NotFoundError, ValidationError
from app.core.security import (
    create_cancellation_token,
    decode_cancellation_token,
)
from app.core.utils import clamp_page, format_money, human_date, human_datetime, now_utc
from app.models import Order, Payment, Refund
from app.models.enums import CANCELLABLE_STATUSES, PaymentStatus, RefundStatus
from app.repositories import orders as orders_repo
from app.services import audit, idempotency, notifications, serializers
from app.services.numbers import next_number


async def _require_order(
    session: AsyncSession, customer_id: uuid.UUID, order_id: uuid.UUID
) -> Order:
    order = await orders_repo.get_order(session, customer_id, order_id)
    if order is None:
        # 404 (not 403) prevents probing other customers' order ids.
        raise NotFoundError("Order not found", code="order_not_found")
    return order


async def list_orders(
    session: AsyncSession,
    customer_id: uuid.UUID,
    *,
    page: int = 1,
    page_size: int = 10,
    status: str | None = None,
    search: str | None = None,
) -> dict:
    page, page_size = clamp_page(page, page_size)
    orders, total = await orders_repo.list_orders(
        session, customer_id, page=page, page_size=page_size, status=status, search=search
    )
    return {
        "items": [serializers.order_summary(o) for o in orders],
        "meta": {
            "page": page,
            "page_size": page_size,
            "total": total,
            "total_pages": max(1, (total + page_size - 1) // page_size),
        },
    }


async def get_order_detail(
    session: AsyncSession, customer_id: uuid.UUID, order_id: uuid.UUID
) -> dict:
    return serializers.order_detail(await _require_order(session, customer_id, order_id))


async def get_order_by_number(
    session: AsyncSession, customer_id: uuid.UUID, order_number: str
) -> Order | None:
    return await orders_repo.get_order_by_number(session, customer_id, order_number.upper())


async def get_status(session: AsyncSession, customer_id: uuid.UUID, order_id: uuid.UUID) -> dict:
    order = await _require_order(session, customer_id, order_id)
    return {
        "order_id": order.id,
        "order_number": order.order_number,
        "status": order.status,
        "status_label": serializers.status_label(order.status),
        "placed_at": order.placed_at,
        "delivered_at": order.delivered_at,
        "cancelled_at": order.cancelled_at,
        "can_cancel": serializers.can_cancel(order),
    }


async def get_tracking(session: AsyncSession, customer_id: uuid.UUID, order_id: uuid.UUID) -> dict:
    order = await _require_order(session, customer_id, order_id)
    if order.shipment is None:
        return {
            "order_id": order.id,
            "order_number": order.order_number,
            "order_status": order.status,
            "shipment": None,
            "message": "This order has not been handed to a carrier yet.",
        }
    return {
        "order_id": order.id,
        "order_number": order.order_number,
        "order_status": order.status,
        "shipping_address": order.shipping_address,
        "shipment": serializers.shipment_out(order.shipment),
        "note": "Delivery estimates are estimates, not GPS positions or guarantees.",
    }


async def get_payment(session: AsyncSession, customer_id: uuid.UUID, order_id: uuid.UUID) -> dict:
    order = await _require_order(session, customer_id, order_id)
    payments = sorted(order.payments, key=lambda p: p.created_at)
    latest = payments[-1] if payments else None
    return {
        "order_id": order.id,
        "order_number": order.order_number,
        "order_status": order.status,
        "payment": serializers.payment_out(latest) if latest else None,
        "payments": [serializers.payment_out(p) for p in payments],
        "note": "Only masked payment metadata is stored; card numbers are never kept.",
    }


async def get_refund(session: AsyncSession, customer_id: uuid.UUID, order_id: uuid.UUID) -> dict:
    order = await _require_order(session, customer_id, order_id)
    refunds = await orders_repo.refunds_for_order(session, order.id)
    return {
        "order_id": order.id,
        "order_number": order.order_number,
        "order_status": order.status,
        "refunds": [serializers.refund_out(r) for r in refunds],
        "estimate": (
            f"Approved refunds are estimated to settle within "
            f"{settings.refund_estimate_business_days} business days. "
            "Only payment-provider confirmation marks a refund completed."
        ),
    }


def _cancellation_context(order: Order) -> tuple[bool, str, list[str]]:
    if order.status not in CANCELLABLE_STATUSES:
        if order.status == "CANCELLED":
            return False, "This order is already cancelled.", []
        if order.status in {"SHIPPED", "OUT_FOR_DELIVERY", "DELIVERED", "DELAYED"}:
            return (
                False,
                "The order has already been dispatched, so it can no longer be cancelled. "
                "You can still request a return after delivery if the items are eligible.",
                [],
            )
        return False, f"Orders in status {order.status} cannot be cancelled.", []

    shipment = order.shipment
    if shipment and shipment.status in {
        "PICKED_UP",
        "IN_TRANSIT",
        "OUT_FOR_DELIVERY",
        "DELIVERED",
    }:
        return (
            False,
            "The carrier has already collected this shipment, so cancellation is no longer possible.",
            [],
        )

    payment = next(
        (p for p in order.payments if p.status == PaymentStatus.SUCCESS.value), None
    )
    consequences = ["The order will be cancelled immediately and cannot be reinstated."]
    if payment:
        consequences.append(
            f"A refund of {format_money(payment.amount_minor, payment.currency)} will be "
            f"initiated to the original {payment.method} payment method. Banks typically take "
            f"up to {settings.refund_estimate_business_days} business days after approval."
        )
    elif any(p.method == "COD" for p in order.payments):
        consequences.append("No payment has been collected for this cash-on-delivery order.")
    consequences.append("Any return or exchange request tied to this order becomes irrelevant.")
    return True, "This order can be cancelled before dispatch.", consequences


async def cancel_preview(
    session: AsyncSession,
    customer: "object",
    order_id: uuid.UUID,
    reason: str | None = None,
) -> dict:
    order = await _require_order(session, customer.id, order_id)
    eligible, message, consequences = _cancellation_context(order)
    token = None
    if eligible:
        token = create_cancellation_token(
            str(customer.id), str(order.id), order.version, ttl_seconds=300
        )
    return {
        "order_id": order.id,
        "order_number": order.order_number,
        "eligible": eligible,
        "reason": message,
        "consequences": consequences,
        "confirmation_token": token,
        "expires_in_seconds": 300 if token else None,
    }


async def cancel_order(
    session: AsyncSession,
    *,
    customer,
    order_id: uuid.UUID,
    confirmation_token: str,
    reason: str | None,
    idempotency_key: str | None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> dict:
    try:
        payload = decode_cancellation_token(confirmation_token)
    except Exception as exc:  # noqa: BLE001 - map all token failures to 409
        raise ConflictError(
            "The cancellation confirmation is invalid or expired. Request a new preview.",
            code="invalid_confirmation",
        ) from exc

    if payload.get("sub") != str(customer.id) or payload.get("oid") != str(order_id):
        raise ConflictError(
            "This confirmation belongs to a different customer or order.",
            code="confirmation_mismatch",
        )

    operation = "cancel_order"
    fingerprint = idempotency.request_fingerprint(
        {"order_id": str(order_id), "reason": reason or ""}
    )
    if idempotency_key:
        replay = await idempotency.get_replay(
            session, customer.id, operation, idempotency_key, fingerprint
        )
        if replay:
            body = dict(replay["body"])
            body["idempotent_replay"] = True
            return body

    order = await orders_repo.get_order_for_update(session, customer.id, order_id)
    if order is None:
        raise NotFoundError("Order not found", code="order_not_found")
    if order.version != int(payload.get("ver", -1)):
        raise ConflictError(
            "This order changed after the preview was generated. Please review it again.",
            code="stale_confirmation",
        )

    eligible, message, _ = _cancellation_context(order)
    if not eligible:
        raise ConflictError(message, code="not_cancellable")

    now = now_utc()
    order.status = "CANCELLED"
    order.cancelled_at = now
    order.cancel_reason = (reason or "Cancelled by customer")[:300]
    order.version += 1

    refund = None
    payment = next(
        (p for p in order.payments if p.status == PaymentStatus.SUCCESS.value), None
    )
    if payment is not None:
        refund = Refund(
            refund_number=await next_number(session, "RFD", "refund_number_seq"),
            order_id=order.id,
            payment_id=payment.id,
            customer_id=customer.id,
            amount_minor=payment.amount_minor,
            currency=payment.currency,
            status=RefundStatus.PROCESSING.value,
            reason="Order cancelled before dispatch",
            estimated_business_days=settings.refund_estimate_business_days,
            initiated_at=now,
        )
        session.add(refund)
        await session.flush()

    await orders_repo.add_order_event(
        session,
        order.id,
        "ORDER_CANCELLED",
        f"Order {order.order_number} cancelled by customer before dispatch",
        actor="customer",
        payload={"reason": order.cancel_reason, "refund_id": str(refund.id) if refund else None},
    )

    await notifications.notify_and_enqueue(
        session,
        customer_id=customer.id,
        order_id=order.id,
        event_type="ORDER_CANCELLED",
        title=f"Order {order.order_number} cancelled",
        body=(
            "Your order was cancelled before dispatch."
            + (
                f" A refund of {format_money(refund.amount_minor, refund.currency)} is being initiated."
                if refund
                else ""
            )
        ),
        payload={
            "order_number": order.order_number,
            "status": order.status,
            "refund_number": refund.refund_number if refund else None,
        },
    )
    if refund:
        await notifications.notify_and_enqueue(
            session,
            customer_id=customer.id,
            order_id=order.id,
            event_type="REFUND_INITIATED",
            title=f"Refund initiated for {order.order_number}",
            body=(
                f"{format_money(refund.amount_minor, refund.currency)} will be returned to the "
                f"original payment method. Estimated: {settings.refund_estimate_business_days} business days."
            ),
            payload={"refund_number": refund.refund_number, "amount_minor": refund.amount_minor},
            aggregate_type="refund",
            aggregate_id=refund.id,
        )

    await audit.record(
        session,
        actor_id=customer.id,
        actor_role=customer.role,
        action="order.cancelled",
        resource_type="order",
        resource_id=str(order.id),
        ip_address=ip_address,
        user_agent=user_agent,
        meta={"refund_id": str(refund.id) if refund else None},
    )

    body = {
        "order_id": order.id,
        "order_number": order.order_number,
        "status": order.status,
        "cancelled_at": now,
        "message": "Order cancelled. A confirmation was recorded.",
        "refund_number": refund.refund_number if refund else None,
    }
    if idempotency_key:
        await idempotency.store(
            session,
            customer.id,
            operation,
            idempotency_key,
            fingerprint,
            200,
            {
                **body,
                "cancelled_at": now.isoformat(),
            },
        )
    await session.commit()
    await _publish_for_customer(customer.id)
    return body


async def _publish_for_customer(customer_id: uuid.UUID) -> None:
    from app.realtime.publisher import publish_pending_for_customer

    await publish_pending_for_customer(customer_id)


def order_answer_text(order: Order) -> str:
    """Factual single-order summary built only from stored values."""
    items = ", ".join(f"{i.quantity} × {i.product_name}" for i in order.items) or "no items"
    parts = [
        f"Order {order.order_number} is currently {serializers.status_label(order.status)}.",
        f"Placed on {human_date(order.placed_at)} for {format_money(order.total_minor, order.currency)}.",
        f"Items: {items}.",
    ]
    if order.shipment and order.shipment.eta:
        parts.append(
            f"Latest carrier ETA: {human_date(order.shipment.eta)} "
            f"(estimate, last updated {human_datetime(order.shipment.last_update_at)})."
        )
    if order.shipment and order.shipment.delay_reason:
        parts.append(f"Carrier reported a delay: {order.shipment.delay_reason}.")
    return " ".join(parts)
