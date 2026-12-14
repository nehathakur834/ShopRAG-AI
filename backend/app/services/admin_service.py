"""Admin dashboard, analytics and order inspection."""

from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.utils import clamp_page, format_money, now_utc
from app.models import (
    ChatMessage,
    ChatSession,
    Customer,
    Inventory,
    Notification,
    Order,
    Product,
    Shipment,
    SupportTicket,
)
from app.models.enums import CANCELLABLE_STATUSES
from app.services import serializers


async def dashboard(session: AsyncSession) -> dict:
    now = now_utc()
    total_orders = int(await session.scalar(select(func.count()).select_from(Order)) or 0)
    status_rows = (
        await session.execute(select(Order.status, func.count()).group_by(Order.status))
    ).all()
    by_status = {row[0]: int(row[1]) for row in status_rows}

    active_cutoff = now - timedelta(minutes=settings.active_chat_window_minutes)
    active_chats = int(
        await session.scalar(
            select(func.count()).select_from(ChatSession).where(ChatSession.last_activity_at >= active_cutoff)
        )
        or 0
    )
    total_queries = int(
        await session.scalar(
            select(func.count()).select_from(ChatMessage).where(ChatMessage.role == "user")
        )
        or 0
    )
    unresolved = int(
        await session.scalar(
            select(func.count())
            .select_from(ChatMessage)
            .where(
                ChatMessage.role == "assistant",
                (ChatMessage.intent == "UNKNOWN") | (ChatMessage.confidence < 0.5),
            )
        )
        or 0
    )
    open_tickets = int(
        await session.scalar(
            select(func.count())
            .select_from(SupportTicket)
            .where(SupportTicket.status.in_(["OPEN", "IN_PROGRESS"]))
        )
        or 0
    )
    total_customers = int(
        await session.scalar(
            select(func.count()).select_from(Customer).where(Customer.role == "customer")
        )
        or 0
    )
    total_products = int(await session.scalar(select(func.count()).select_from(Product)) or 0)
    low_stock = int(
        await session.scalar(
            select(func.count()).select_from(Inventory).where(Inventory.available < 5)
        )
        or 0
    )
    revenue_minor = int(
        await session.scalar(
            select(func.coalesce(func.sum(Order.total_minor), 0)).where(
                Order.status == "DELIVERED"
            )
        )
        or 0
    )

    recent_rows = (
        await session.execute(
            select(Notification, Order.order_number, Customer.email)
            .join(Order, Order.id == Notification.order_id, isouter=True)
            .join(Customer, Customer.id == Notification.customer_id, isouter=True)
            .order_by(Notification.created_at.desc())
            .limit(10)
        )
    ).all()
    recent_events = [
        {
            "id": row.Notification.id,
            "event_type": row.Notification.event_type,
            "order_number": row.order_number,
            "customer_email": row.email,
            "created_at": row.Notification.created_at,
            "detail": row.Notification.title,
        }
        for row in recent_rows
    ]

    return {
        "metrics": {
            "total_orders": total_orders,
            "by_status": by_status,
            "pending_orders": sum(
                by_status.get(s, 0)
                for s in ("PENDING", "CONFIRMED", "PROCESSING", "PACKED")
            ),
            "shipped_orders": sum(
                by_status.get(s, 0) for s in ("SHIPPED", "OUT_FOR_DELIVERY")
            ),
            "delivered_orders": by_status.get("DELIVERED", 0),
            "delayed_orders": by_status.get("DELAYED", 0),
            "active_chats": active_chats,
            "active_chat_window_minutes": settings.active_chat_window_minutes,
            "total_queries": total_queries,
            "unresolved_questions": unresolved,
            "open_tickets": open_tickets,
            "total_customers": total_customers,
            "total_products": total_products,
            "low_stock_variants": low_stock,
            "revenue_minor": revenue_minor,
            "revenue_display": format_money(revenue_minor),
        },
        "recent_events": recent_events,
        "generated_at": now,
    }


async def analytics(session: AsyncSession, window_days: int = 7) -> dict:
    cutoff = now_utc() - timedelta(days=window_days)
    intent_rows = (
        await session.execute(
            select(ChatMessage.intent, func.count(), func.avg(ChatMessage.confidence))
            .where(
                ChatMessage.role == "assistant",
                ChatMessage.created_at >= cutoff,
                ChatMessage.intent.is_not(None),
            )
            .group_by(ChatMessage.intent)
            .order_by(func.count().desc())
        )
    ).all()
    total_queries = int(
        await session.scalar(
            select(func.count())
            .select_from(ChatMessage)
            .where(ChatMessage.role == "user", ChatMessage.created_at >= cutoff)
        )
        or 0
    )
    unresolved = int(
        await session.scalar(
            select(func.count())
            .select_from(ChatMessage)
            .where(
                ChatMessage.role == "assistant",
                ChatMessage.created_at >= cutoff,
                (ChatMessage.intent == "UNKNOWN") | (ChatMessage.confidence < 0.5),
            )
        )
        or 0
    )
    low_conf = int(
        await session.scalar(
            select(func.count())
            .select_from(ChatMessage)
            .where(
                ChatMessage.role == "assistant",
                ChatMessage.created_at >= cutoff,
                ChatMessage.confidence < 0.5,
            )
        )
        or 0
    )
    avg_conf = float(
        await session.scalar(
            select(func.coalesce(func.avg(ChatMessage.confidence), 0)).where(
                ChatMessage.role == "assistant", ChatMessage.created_at >= cutoff
            )
        )
        or 0
    )
    sources_served = int(
        await session.scalar(
            select(func.count())
            .select_from(ChatMessage)
            .where(
                ChatMessage.role == "assistant",
                ChatMessage.created_at >= cutoff,
                ChatMessage.source_refs.is_not(None),
            )
        )
        or 0
    )
    tickets_created = int(
        await session.scalar(
            select(func.count())
            .select_from(SupportTicket)
            .where(SupportTicket.created_at >= cutoff)
        )
        or 0
    )
    return {
        "window_days": window_days,
        "total_queries": total_queries,
        "by_intent": [
            {
                "intent": row[0],
                "count": int(row[1]),
                "avg_confidence": round(float(row[2] or 0), 3),
            }
            for row in intent_rows
        ],
        "unresolved_questions": unresolved,
        "low_confidence_queries": low_conf,
        "avg_confidence": round(avg_conf, 3),
        "sources_served": sources_served,
        "tickets_created": tickets_created,
    }


async def list_orders(
    session: AsyncSession,
    *,
    page: int = 1,
    page_size: int = 20,
    status: str | None = None,
    search: str | None = None,
) -> dict:
    page, page_size = clamp_page(page, page_size, max_page_size=100)
    filters = []
    if status:
        filters.append(Order.status == status)
    total = int(
        await session.scalar(select(func.count()).select_from(Order).where(*filters)) or 0
    )
    stmt = (
        select(Order, Customer.email, Shipment.tracking_number, Shipment.status)
        .join(Customer, Customer.id == Order.customer_id)
        .join(Shipment, Shipment.order_id == Order.id, isouter=True)
        .where(*filters)
        .order_by(Order.placed_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    if search:
        stmt = stmt.where(
            (Order.order_number.ilike(f"%{search}%")) | (Customer.email.ilike(f"%{search}%"))
        )
    rows = (await session.execute(stmt)).all()
    items = [
        {
            "id": row.Order.id,
            "order_number": row.Order.order_number,
            "customer_email": row.email,
            "status": row.Order.status,
            "total_minor": row.Order.total_minor,
            "total_display": format_money(row.Order.total_minor, row.Order.currency),
            "placed_at": row.Order.placed_at,
            "tracking_number": row.tracking_number,
            "shipment_status": row.status,
        }
        for row in rows
    ]
    return {
        "items": items,
        "meta": {
            "page": page,
            "page_size": page_size,
            "total": total,
            "total_pages": max(1, (total + page_size - 1) // page_size),
        },
    }
