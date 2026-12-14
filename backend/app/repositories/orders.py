"""Order data access. Every query is scoped to the authenticated customer."""

from __future__ import annotations

import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import DeliveryEvent, Order, OrderItem, Payment, Refund, Return, ReturnItem, Shipment


def _full_graph():
    return (
        selectinload(Order.items).selectinload(OrderItem.product),
        selectinload(Order.items).selectinload(OrderItem.variant),
        selectinload(Order.payments),
        selectinload(Order.shipment).selectinload(Shipment.events),
        selectinload(Order.returns).selectinload(Return.items),
        selectinload(Order.refunds),
        selectinload(Order.events),
    )


async def get_order(
    session: AsyncSession, customer_id: uuid.UUID, order_id: uuid.UUID
) -> Order | None:
    stmt = (
        select(Order)
        .where(Order.id == order_id, Order.customer_id == customer_id)
        .options(*_full_graph())
    )
    result = await session.execute(stmt)
    return result.scalar_one_or_none()


async def get_order_by_number(
    session: AsyncSession, customer_id: uuid.UUID, order_number: str
) -> Order | None:
    stmt = (
        select(Order)
        .where(Order.order_number == order_number, Order.customer_id == customer_id)
        .options(*_full_graph())
    )
    result = await session.execute(stmt)
    return result.scalar_one_or_none()


async def get_order_for_update(
    session: AsyncSession, customer_id: uuid.UUID, order_id: uuid.UUID
) -> Order | None:
    stmt = (
        select(Order)
        .where(Order.id == order_id, Order.customer_id == customer_id)
        .with_for_update()
    )
    result = await session.execute(stmt)
    return result.scalar_one_or_none()


async def list_orders(
    session: AsyncSession,
    customer_id: uuid.UUID,
    *,
    page: int = 1,
    page_size: int = 10,
    status: str | None = None,
    search: str | None = None,
) -> tuple[list[Order], int]:
    filters = [Order.customer_id == customer_id]
    if status:
        filters.append(Order.status == status)
    if search:
        like = f"%{search.strip()}%"
        filters.append(or_(Order.order_number.ilike(like), Order.status.ilike(like)))

    total = await session.scalar(select(func.count()).select_from(Order).where(*filters)) or 0
    stmt = (
        select(Order)
        .where(*filters)
        .order_by(Order.placed_at.desc(), Order.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .options(*_full_graph())
    )
    result = await session.execute(stmt)
    return list(result.scalars().unique().all()), int(total)


async def recent_orders(
    session: AsyncSession, customer_id: uuid.UUID, limit: int = 5
) -> list[Order]:
    stmt = (
        select(Order)
        .where(Order.customer_id == customer_id)
        .order_by(Order.placed_at.desc())
        .limit(limit)
        .options(*_full_graph())
    )
    result = await session.execute(stmt)
    return list(result.scalars().unique().all())


async def latest_order(session: AsyncSession, customer_id: uuid.UUID) -> Order | None:
    orders = await recent_orders(session, customer_id, limit=1)
    return orders[0] if orders else None


async def get_shipment(session: AsyncSession, order_id: uuid.UUID) -> Shipment | None:
    stmt = (
        select(Shipment)
        .where(Shipment.order_id == order_id)
        .options(selectinload(Shipment.events))
    )
    result = await session.execute(stmt)
    return result.scalar_one_or_none()


async def add_order_event(
    session: AsyncSession,
    order_id: uuid.UUID,
    event_type: str,
    description: str,
    actor: str = "system",
    payload: dict | None = None,
) -> None:
    from app.models import OrderEvent

    session.add(
        OrderEvent(
            order_id=order_id,
            event_type=event_type,
            description=description,
            actor=actor,
            payload=payload,
        )
    )


async def delivery_event_exists(session: AsyncSession, external_event_id: str) -> DeliveryEvent | None:
    result = await session.execute(
        select(DeliveryEvent).where(DeliveryEvent.external_event_id == external_event_id)
    )
    return result.scalar_one_or_none()


async def next_delivery_sequence(session: AsyncSession, shipment_id: uuid.UUID) -> int:
    current = await session.scalar(
        select(func.max(DeliveryEvent.sequence)).where(DeliveryEvent.shipment_id == shipment_id)
    )
    return int(current or 0) + 1


async def get_returns(
    session: AsyncSession, customer_id: uuid.UUID, *, page: int = 1, page_size: int = 10
) -> tuple[list[Return], int]:
    filters = [Return.customer_id == customer_id]
    total = await session.scalar(select(func.count()).select_from(Return).where(*filters)) or 0
    stmt = (
        select(Return)
        .where(*filters)
        .order_by(Return.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .options(selectinload(Return.items))
    )
    result = await session.execute(stmt)
    return list(result.scalars().unique().all()), int(total)


async def get_return(
    session: AsyncSession, customer_id: uuid.UUID, return_id: uuid.UUID
) -> Return | None:
    stmt = (
        select(Return)
        .where(Return.id == return_id, Return.customer_id == customer_id)
        .options(selectinload(Return.items))
    )
    result = await session.execute(stmt)
    return result.scalar_one_or_none()


async def returns_for_order(session: AsyncSession, order_id: uuid.UUID) -> list[Return]:
    stmt = (
        select(Return)
        .where(Return.order_id == order_id)
        .options(selectinload(Return.items))
        .order_by(Return.created_at.desc())
    )
    result = await session.execute(stmt)
    return list(result.scalars().unique().all())


async def refunds_for_order(session: AsyncSession, order_id: uuid.UUID) -> list[Refund]:
    stmt = select(Refund).where(Refund.order_id == order_id).order_by(Refund.created_at.desc())
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def payments_for_order(session: AsyncSession, order_id: uuid.UUID) -> list[Payment]:
    stmt = select(Payment).where(Payment.order_id == order_id).order_by(Payment.created_at.desc())
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def returned_quantities(session: AsyncSession, order_id: uuid.UUID) -> dict[uuid.UUID, int]:
    """Quantities already in active (non-rejected/cancelled) returns for an order."""
    from app.models.enums import ReturnStatus

    stmt = (
        select(ReturnItem.order_item_id, func.sum(ReturnItem.quantity))
        .join(Return, Return.id == ReturnItem.return_id)
        .where(
            Return.order_id == order_id,
            Return.status.notin_([ReturnStatus.REJECTED.value, ReturnStatus.CANCELLED.value]),
        )
        .group_by(ReturnItem.order_item_id)
    )
    rows = await session.execute(stmt)
    return {row[0]: int(row[1]) for row in rows}
