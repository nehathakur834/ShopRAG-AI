"""Admin after-sales lifecycle: approve returns and complete refunds.

The demo stops at "request submitted" unless an administrator can move the
return forward, so this service owns that transition. It emits the documented
RETURN_APPROVED, REFUND_INITIATED and REFUND_COMPLETED events and never marks a
refund completed without an explicit admin confirmation.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.errors import ConflictError, NotFoundError
from app.core.utils import clamp_page, format_money, now_utc
from app.models import Order, OrderItem, Payment, Refund, Return
from app.repositories import orders as orders_repo
from app.services import audit, notifications, serializers
from app.services.numbers import next_number

APPROVABLE_STATUSES = {"REQUESTED", "PICKUP_SCHEDULED"}
COMPLETABLE_STATUSES = {"REQUESTED", "APPROVED", "PROCESSING"}
CAPTURED_PAYMENT_STATUSES = {"SUCCESS", "PARTIALLY_REFUNDED"}


def _meta(page: int, page_size: int, total: int) -> dict:
    return {
        "page": page,
        "page_size": page_size,
        "total": total,
        "total_pages": max(1, (total + page_size - 1) // page_size),
    }


async def list_returns(
    session: AsyncSession,
    *,
    status: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> dict:
    page, page_size = clamp_page(page, page_size, max_page_size=100)
    filters = [Return.status == status] if status else []
    total = int(
        await session.scalar(select(func.count()).select_from(Return).where(*filters)) or 0
    )
    rows = (
        await session.execute(
            select(Return, Order.order_number)
            .join(Order, Order.id == Return.order_id)
            .where(*filters)
            .order_by(Return.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()
    items = [
        {
            **serializers.return_out(row.Return),
            "order_number": row.order_number,
            "reviewable": row.Return.status in APPROVABLE_STATUSES,
        }
        for row in rows
    ]
    return {"items": items, "meta": _meta(page, page_size, total)}


async def list_refunds(
    session: AsyncSession,
    *,
    status: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> dict:
    page, page_size = clamp_page(page, page_size, max_page_size=100)
    filters = [Refund.status == status] if status else []
    total = int(
        await session.scalar(select(func.count()).select_from(Refund).where(*filters)) or 0
    )
    rows = (
        await session.execute(
            select(Refund, Order.order_number)
            .join(Order, Order.id == Refund.order_id)
            .where(*filters)
            .order_by(Refund.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()
    items = [
        {
            **serializers.refund_out(row.Refund),
            "order_number": row.order_number,
            "completable": row.Refund.status in COMPLETABLE_STATUSES,
        }
        for row in rows
    ]
    return {"items": items, "meta": _meta(page, page_size, total)}


async def _settled_refund_for_return(
    session: AsyncSession, order_id: uuid.UUID, return_number: str
) -> Refund | None:
    return (
        await session.execute(
            select(Refund).where(
                Refund.order_id == order_id,
                Refund.reason == f"Return {return_number} approved",
            )
        )
    ).scalar_one_or_none()


async def _create_refund_for_return(
    session: AsyncSession, ret: Return, order: Order
) -> Refund:
    payment = (
        await session.execute(
            select(Payment)
            .where(
                Payment.order_id == order.id,
                Payment.status.in_(CAPTURED_PAYMENT_STATUSES),
            )
            .order_by(Payment.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if payment is None:
        raise ConflictError(
            "This order has no captured payment to refund", code="payment_not_found"
        )

    item_ids = [item.order_item_id for item in ret.items]
    order_items = (
        (await session.execute(select(OrderItem).where(OrderItem.id.in_(item_ids))))
        .scalars()
        .all()
    )
    prices = {item.id: item.unit_price_minor for item in order_items}
    amount_minor = sum(
        prices.get(item.order_item_id, 0) * item.quantity for item in ret.items
    )
    if amount_minor <= 0:
        raise ConflictError(
            "The approved return has no refundable value", code="nothing_to_refund"
        )

    refund = Refund(
        refund_number=await next_number(session, "RFD", "refund_number_seq"),
        order_id=order.id,
        payment_id=payment.id,
        customer_id=order.customer_id,
        amount_minor=amount_minor,
        currency=order.currency,
        status="REQUESTED",
        reason=f"Return {ret.return_number} approved",
        estimated_business_days=settings.refund_estimate_business_days,
        initiated_at=now_utc(),
    )
    session.add(refund)
    await session.flush()

    await orders_repo.add_order_event(
        session,
        order.id,
        "REFUND_INITIATED",
        f"Refund {refund.refund_number} initiated for return {ret.return_number}",
        actor="admin",
        payload={"refund_id": str(refund.id), "amount_minor": amount_minor},
    )
    await notifications.notify_and_enqueue(
        session,
        customer_id=order.customer_id,
        order_id=order.id,
        event_type="REFUND_INITIATED",
        title=f"Refund {refund.refund_number} initiated",
        body=(
            f"{format_money(amount_minor, order.currency)} will be returned to the original "
            f"payment method for {order.order_number}. Estimated: "
            f"{settings.refund_estimate_business_days} business days after provider confirmation."
        ),
        payload={
            "refund_number": refund.refund_number,
            "amount_minor": amount_minor,
            "return_number": ret.return_number,
        },
        aggregate_type="refund",
        aggregate_id=refund.id,
    )
    return refund


async def approve_return(
    session: AsyncSession,
    admin,
    return_id: uuid.UUID,
    *,
    note: str | None = None,
    ip_address: str | None = None,
) -> dict:
    ret = (
        await session.execute(
            select(Return).where(Return.id == return_id).with_for_update()
        )
    ).scalar_one_or_none()
    if ret is None:
        raise NotFoundError("Return not found", code="return_not_found")
    order = await session.get(Order, ret.order_id)
    if order is None:
        raise NotFoundError("Order not found", code="order_not_found")

    refund: Refund | None = None
    if ret.status == "APPROVED":
        # Idempotent replay: never create a second refund for the same return.
        refund = await _settled_refund_for_return(session, order.id, ret.return_number)
    else:
        if ret.status not in APPROVABLE_STATUSES:
            raise ConflictError(
                f"A return in status {ret.status} cannot be approved",
                code="return_not_approvable",
            )
        ret.status = "APPROVED"
        if note:
            ret.admin_note = note[:2000]
        await orders_repo.add_order_event(
            session,
            order.id,
            "RETURN_APPROVED",
            f"Return {ret.return_number} approved",
            actor="admin",
            payload={"return_id": str(ret.id), "note": note},
        )
        await notifications.notify_and_enqueue(
            session,
            customer_id=order.customer_id,
            order_id=order.id,
            event_type="RETURN_APPROVED",
            title=f"Return {ret.return_number} approved",
            body=(
                f"Your {ret.type.lower()} request for {order.order_number} was approved."
                + (f" Note: {note}" if note else "")
            ),
            payload={"return_number": ret.return_number, "status": ret.status},
            aggregate_type="return",
            aggregate_id=ret.id,
        )
        if ret.type == "RETURN":
            refund = await _create_refund_for_return(session, ret, order)
        await audit.record(
            session,
            actor_id=admin.id,
            actor_role=admin.role,
            action="return.approved",
            resource_type="return",
            resource_id=str(ret.id),
            ip_address=ip_address,
            meta={
                "order_number": order.order_number,
                "type": ret.type,
                "refund_number": refund.refund_number if refund else None,
            },
        )

    body = {
        **serializers.return_out(ret),
        "order_number": order.order_number,
        "refund": serializers.refund_out(refund) if refund else None,
        "message": (
            f"Return {ret.return_number} approved"
            + (f"; refund {refund.refund_number} initiated." if refund else ".")
        ),
    }
    customer_id = order.customer_id
    await session.commit()

    from app.realtime.publisher import publish_pending_for_customer

    await publish_pending_for_customer(customer_id)
    return body


async def complete_refund(
    session: AsyncSession,
    admin,
    refund_id: uuid.UUID,
    *,
    reference: str | None = None,
    ip_address: str | None = None,
) -> dict:
    refund = (
        await session.execute(
            select(Refund).where(Refund.id == refund_id).with_for_update()
        )
    ).scalar_one_or_none()
    if refund is None:
        raise NotFoundError("Refund not found", code="refund_not_found")

    if refund.status == "COMPLETED":
        body = {
            **serializers.refund_out(refund),
            "already_completed": True,
            "message": f"Refund {refund.refund_number} was already completed.",
        }
        await session.rollback()
        return body

    if refund.status == "REJECTED":
        raise ConflictError(
            "A rejected refund cannot be completed", code="refund_rejected"
        )

    if reference:
        clash = (
            await session.execute(
                select(Refund).where(
                    Refund.reference == reference, Refund.id != refund.id
                )
            )
        ).scalar_one_or_none()
        if clash is not None:
            raise ConflictError(
                "This provider reference is already used by another refund",
                code="refund_reference_conflict",
            )

    order = await session.get(Order, refund.order_id)
    if order is None:
        raise NotFoundError("Order not found", code="order_not_found")

    completed_at: datetime = now_utc()
    refund.status = "COMPLETED"
    refund.completed_at = completed_at
    refund.reference = reference or f"RFND-{uuid.uuid4().hex[:10].upper()}"

    payment = await session.get(Payment, refund.payment_id)
    if payment is not None:
        payment.status = (
            "REFUNDED"
            if refund.amount_minor >= payment.amount_minor
            else "PARTIALLY_REFUNDED"
        )

    await orders_repo.add_order_event(
        session,
        order.id,
        "REFUND_COMPLETED",
        f"Refund {refund.refund_number} confirmed by the payment provider",
        actor="admin",
        payload={"refund_id": str(refund.id), "reference": refund.reference},
    )
    await notifications.notify_and_enqueue(
        session,
        customer_id=order.customer_id,
        order_id=order.id,
        event_type="REFUND_COMPLETED",
        title=f"Refund {refund.refund_number} completed",
        body=(
            f"{format_money(refund.amount_minor, refund.currency)} was confirmed refunded for "
            f"{order.order_number}. Provider reference: {refund.reference}."
        ),
        payload={
            "refund_number": refund.refund_number,
            "reference": refund.reference,
            "amount_minor": refund.amount_minor,
        },
        aggregate_type="refund",
        aggregate_id=refund.id,
    )
    await audit.record(
        session,
        actor_id=admin.id,
        actor_role=admin.role,
        action="refund.completed",
        resource_type="refund",
        resource_id=str(refund.id),
        ip_address=ip_address,
        meta={"reference": refund.reference, "amount_minor": refund.amount_minor},
    )

    body = {
        **serializers.refund_out(refund),
        "order_number": order.order_number,
        "already_completed": False,
        "message": f"Refund {refund.refund_number} marked completed.",
    }
    customer_id = order.customer_id
    await session.commit()

    from app.realtime.publisher import publish_pending_for_customer

    await publish_pending_for_customer(customer_id)
    return body
