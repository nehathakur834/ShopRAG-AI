"""Return and exchange requests with eligibility rules and duplicate prevention."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.errors import ConflictError, NotFoundError, ValidationError
from app.core.utils import clamp_page, ensure_utc, now_utc
from app.models import Order, Return, ReturnItem
from app.repositories import orders as orders_repo
from app.repositories import products as products_repo
from app.services import audit, idempotency, notifications, serializers
from app.services.numbers import next_number


def return_window_end(order: Order) -> datetime | None:
    if order.delivered_at is None:
        return None
    delivered = ensure_utc(order.delivered_at)
    return delivered + timedelta(days=settings.return_window_days)


def _validate_order_window(order: Order) -> str | None:
    if order.status != "DELIVERED":
        return (
            "Returns can only be requested after delivery. "
            f"This order is currently {serializers.status_label(order.status)}."
        )
    if order.delivered_at is None:
        return "The delivery date is not recorded for this order, so a return cannot be validated."
    end = return_window_end(order)
    if end is not None and now_utc() > end:
        return (
            f"The {settings.return_window_days}-day return window closed on "
            f"{end.strftime('%d %b %Y')}."
        )
    return None


async def eligibility(
    session: AsyncSession, customer_id: uuid.UUID, order_id: uuid.UUID
) -> dict:
    order = await orders_repo.get_order(session, customer_id, order_id)
    if order is None:
        raise NotFoundError("Order not found", code="order_not_found")

    window_error = _validate_order_window(order)
    returned = await orders_repo.returned_quantities(session, order.id)
    items = []
    for item in order.items:
        already = returned.get(item.id, 0)
        remaining = max(0, item.quantity - already)
        reasons = []
        if not item.is_returnable:
            reasons.append("This item is marked non-returnable.")
        if remaining <= 0:
            reasons.append("All units of this item are already in an active return.")
        items.append(
            {
                "order_item_id": item.id,
                "name": item.product_name,
                "sku": item.sku,
                "quantity": item.quantity,
                "already_requested": already,
                "remaining": remaining,
                "eligible": not reasons and window_error is None,
                "reasons": reasons or ([window_error] if window_error else []),
            }
        )
    return {
        "order_id": order.id,
        "order_number": order.order_number,
        "delivered_at": order.delivered_at,
        "window_days": settings.return_window_days,
        "window_closes_at": return_window_end(order),
        "eligible": window_error is None and any(i["eligible"] for i in items),
        "reason": window_error,
        "items": items,
        "pickup_note": "Pickup can be scheduled for a future slot after the request is reviewed.",
    }


async def create_return(
    session: AsyncSession,
    *,
    customer,
    order_id: uuid.UUID,
    return_type: str,
    reason: str,
    items: list,
    pickup_slot: datetime | None,
    idempotency_key: str | None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> dict:
    operation = "create_return"
    fingerprint = idempotency.request_fingerprint(
        {
            "order_id": str(order_id),
            "type": return_type,
            "reason": reason,
            "items": sorted(
                [{"id": str(i.order_item_id), "qty": i.quantity} for i in items],
                key=lambda x: x["id"],
            ),
            "pickup_slot": pickup_slot.isoformat() if pickup_slot else None,
        }
    )
    if idempotency_key:
        replay = await idempotency.get_replay(
            session, customer.id, operation, idempotency_key, fingerprint
        )
        if replay:
            return {**replay["body"], "idempotent_replay": True}

    order = await orders_repo.get_order_for_update(session, customer.id, order_id)
    if order is None:
        raise NotFoundError("Order not found", code="order_not_found")

    window_error = _validate_order_window(order)
    if window_error:
        raise ConflictError(window_error, code="return_window_closed")

    returned = await orders_repo.returned_quantities(session, order.id)
    order_items = {item.id: item for item in order.items}
    errors: list[str] = []

    for requested in items:
        item = order_items.get(requested.order_item_id)
        if item is None:
            raise ValidationError(
                "One of the requested items does not belong to this order.",
                code="item_not_in_order",
            )
        if not item.is_returnable:
            errors.append(f"{item.product_name} is non-returnable.")
            continue
        available = item.quantity - returned.get(item.id, 0)
        if requested.quantity > available:
            errors.append(
                f"{item.product_name}: only {available} unit(s) remain eligible for return."
            )
        if return_type == "EXCHANGE":
            stock = await products_repo.variant_available(session, item.variant_id)
            if stock < requested.quantity:
                errors.append(
                    f"{item.product_name}: exchange stock is unavailable for the requested quantity."
                )

    if errors:
        raise ConflictError(
            "The return request could not be accepted.",
            code="return_not_eligible",
            details={"reasons": errors},
        )

    if pickup_slot is not None:
        slot = ensure_utc(pickup_slot)
        if slot <= now_utc():
            raise ValidationError("Pickup slot must be in the future", code="invalid_pickup_slot")
        if slot > now_utc() + timedelta(days=14):
            raise ValidationError(
                "Pickup slot must be within the next 14 days", code="invalid_pickup_slot"
            )
    else:
        slot = (now_utc() + timedelta(days=1)).replace(hour=10, minute=0, second=0, microsecond=0)

    address = order.shipping_address
    status = "PICKUP_SCHEDULED" if pickup_slot is not None else "REQUESTED"
    ret = Return(
        return_number=await next_number(session, "RMA", "return_number_seq"),
        order_id=order.id,
        customer_id=customer.id,
        type=return_type,
        reason=reason,
        status=status,
        pickup_slot=slot,
        pickup_address=address,
    )
    session.add(ret)
    await session.flush()

    for requested in items:
        item = order_items[requested.order_item_id]
        session.add(
            ReturnItem(
                return_id=ret.id,
                order_item_id=item.id,
                quantity=requested.quantity,
                product_name=item.product_name,
                sku=item.sku,
            )
        )

    await session.flush()
    # Populate the relationship explicitly; lazy IO inside response serialization
    # is not allowed on an async session.
    ret = await orders_repo.get_return(session, customer.id, ret.id) or ret

    await orders_repo.add_order_event(
        session,
        order.id,
        f"{return_type}_REQUESTED",
        f"{return_type.title()} {ret.return_number} requested for {len(items)} item(s)",
        actor="customer",
        payload={"return_id": str(ret.id)},
    )
    await notifications.notify_and_enqueue(
        session,
        customer_id=customer.id,
        order_id=order.id,
        event_type="RETURN_REQUESTED",
        title=f"{return_type.title()} request {ret.return_number} received",
        body=(
            f"Pickup is scheduled for {slot.strftime('%d %b %Y, %H:%M UTC')}. "
            "The request is reviewed before pickup."
        ),
        payload={"return_number": ret.return_number, "status": ret.status},
        aggregate_type="return",
        aggregate_id=ret.id,
    )
    await audit.record(
        session,
        actor_id=customer.id,
        actor_role=customer.role,
        action="return.created",
        resource_type="return",
        resource_id=str(ret.id),
        ip_address=ip_address,
        user_agent=user_agent,
        meta={"type": return_type, "status": status},
    )

    body = serializers.return_out(ret)
    body["message"] = (
        f"{return_type.title()} {ret.return_number} created. "
        f"Pickup is provisionally scheduled for {slot.strftime('%d %b %Y, %H:%M UTC')}."
    )
    if idempotency_key:
        await idempotency.store(
            session,
            customer.id,
            operation,
            idempotency_key,
            fingerprint,
            201,
            {
                **serializers.return_out(ret),
                "pickup_slot": slot.isoformat(),
                "created_at": ensure_utc(ret.created_at or now_utc()).isoformat(),
                "message": body["message"],
            },
        )
    await session.commit()
    return body


async def get_return(
    session: AsyncSession, customer_id: uuid.UUID, return_id: uuid.UUID
) -> dict:
    ret = await orders_repo.get_return(session, customer_id, return_id)
    if ret is None:
        raise NotFoundError("Return not found", code="return_not_found")
    return serializers.return_out(ret)


async def list_returns(
    session: AsyncSession, customer_id: uuid.UUID, *, page: int = 1, page_size: int = 10
) -> dict:
    page, page_size = clamp_page(page, page_size)
    rows, total = await orders_repo.get_returns(
        session, customer_id, page=page, page_size=page_size
    )
    return {
        "items": [serializers.return_out(r) for r in rows],
        "meta": {
            "page": page,
            "page_size": page_size,
            "total": total,
            "total_pages": max(1, (total + page_size - 1) // page_size),
        },
    }
