"""Support tickets and admin responses."""

from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.core.utils import clamp_page, now_utc
from app.models import SupportTicket
from app.models.enums import TicketStatus
from app.repositories import orders as orders_repo
from app.repositories import support as support_repo
from app.services import audit, notifications
from app.services.numbers import next_number

ERRAND_LABELS = {
    "ORDER_ISSUE": "Order issue",
    "MISSING_ORDER": "Missing order",
    "LOST_DELIVERY": "Lost delivery",
    "PAYMENT_DISPUTE": "Payment dispute",
    "REFUND_INVESTIGATION": "Refund investigation",
    "HUMAN_SUPPORT": "Human support",
    "OTHER": "Other",
}


async def create_ticket(
    session: AsyncSession,
    *,
    customer,
    category: str,
    subject: str,
    message: str,
    order_id: uuid.UUID | None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> dict:
    if order_id is not None:
        order = await orders_repo.get_order(session, customer.id, order_id)
        if order is None:
            raise NotFoundError("Order not found", code="order_not_found")

    ticket = await support_repo.create_ticket(
        session,
        ticket_number=await next_number(session, "TKT", "ticket_number_seq"),
        customer_id=customer.id,
        order_id=order_id,
        category=category,
        subject=subject,
        message=message,
        status=TicketStatus.OPEN.value,
    )
    await notifications.notify_and_enqueue(
        session,
        customer_id=customer.id,
        order_id=order_id,
        event_type="SUPPORT_TICKET_CREATED",
        title=f"Support ticket {ticket.ticket_number} created",
        body=f"{ERRAND_LABELS.get(category, category)}: {subject}",
        payload={"ticket_number": ticket.ticket_number, "status": ticket.status},
        aggregate_type="support_ticket",
        aggregate_id=ticket.id,
    )
    await audit.record(
        session,
        actor_id=customer.id,
        actor_role=customer.role,
        action="support.ticket_created",
        resource_type="support_ticket",
        resource_id=str(ticket.id),
        ip_address=ip_address,
        user_agent=user_agent,
        meta={"category": category},
    )
    await session.commit()
    await session.refresh(ticket)
    return serializers_ticket(ticket)


def serializers_ticket(ticket) -> dict:
    return {
        "id": ticket.id,
        "ticket_number": ticket.ticket_number,
        "category": ticket.category,
        "subject": ticket.subject,
        "message": ticket.message,
        "status": ticket.status,
        "order_id": ticket.order_id,
        "admin_response": ticket.admin_response,
        "responded_at": ticket.responded_at,
        "created_at": ticket.created_at,
        "updated_at": ticket.updated_at,
    }


async def list_tickets(
    session: AsyncSession,
    customer_id: uuid.UUID,
    *,
    page: int = 1,
    page_size: int = 10,
    status: str | None = None,
) -> dict:
    page, page_size = clamp_page(page, page_size)
    tickets, total = await support_repo.list_tickets(
        session, customer_id, page=page, page_size=page_size, status=status
    )
    return {
        "items": [serializers_ticket(t) for t in tickets],
        "meta": {
            "page": page,
            "page_size": page_size,
            "total": total,
            "total_pages": max(1, (total + page_size - 1) // page_size),
        },
    }


async def get_ticket(
    session: AsyncSession, customer_id: uuid.UUID, ticket_id: uuid.UUID
) -> dict:
    ticket = await support_repo.get_ticket(session, customer_id, ticket_id)
    if ticket is None:
        raise NotFoundError("Ticket not found", code="ticket_not_found")
    return serializers_ticket(ticket)


FOLLOW_UP_SEPARATOR = "\n\n--- Follow-up · {stamp} ---\n"


async def follow_up_ticket(
    session: AsyncSession,
    *,
    customer,
    ticket_id: uuid.UUID,
    message: str,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> dict:
    """Append a customer follow-up to an existing ticket and reopen it."""
    ticket = await support_repo.get_ticket(session, customer.id, ticket_id)
    if ticket is None:
        raise NotFoundError("Ticket not found", code="ticket_not_found")

    if ticket.admin_response:
        # Fold the current answer into the thread so the conversation keeps its order.
        answered = (ticket.responded_at or now_utc()).strftime("%d %b %Y %H:%M UTC")
        ticket.message = f"{ticket.message}\n\n--- Support · {answered} ---\n{ticket.admin_response}"
        ticket.admin_response = None
        ticket.responded_at = None
        ticket.responded_by = None

    stamp = now_utc().strftime("%d %b %Y %H:%M UTC")
    ticket.message = f"{ticket.message}{FOLLOW_UP_SEPARATOR.format(stamp=stamp)}{message}"
    ticket.status = TicketStatus.OPEN.value
    await audit.record(
        session,
        actor_id=customer.id,
        actor_role=customer.role,
        action="support.ticket_follow_up",
        resource_type="support_ticket",
        resource_id=str(ticket.id),
        ip_address=ip_address,
        user_agent=user_agent,
        meta={"status": ticket.status},
    )
    await session.commit()
    await session.refresh(ticket)
    return serializers_ticket(ticket)


async def reply_to_ticket(
    session: AsyncSession, *, admin, ticket_id: uuid.UUID, response: str, status: str
) -> dict:
    ticket = await session.get(SupportTicket, ticket_id)
    if ticket is None:
        raise NotFoundError("Ticket not found", code="ticket_not_found")
    if ticket.admin_response:
        # Keep the previous answer in the thread so the customer never loses it.
        stamp = now_utc().strftime("%d %b %Y %H:%M UTC")
        ticket.message = f"{ticket.message}\n\n--- Support · {stamp} ---\n{ticket.admin_response}"
    ticket.admin_response = response
    ticket.responded_by = admin.id
    ticket.responded_at = now_utc()
    ticket.status = status
    await notifications.notify_and_enqueue(
        session,
        customer_id=ticket.customer_id,
        order_id=ticket.order_id,
        event_type="SUPPORT_TICKET_UPDATED",
        title=f"Support ticket {ticket.ticket_number} updated",
        body=response[:300],
        payload={"ticket_number": ticket.ticket_number, "status": status},
        aggregate_type="support_ticket",
        aggregate_id=ticket.id,
    )
    await audit.record(
        session,
        actor_id=admin.id,
        actor_role=admin.role,
        action="support.ticket_replied",
        resource_type="support_ticket",
        resource_id=str(ticket.id),
        meta={"status": status},
    )
    await session.commit()
    await session.refresh(ticket)
    return serializers_ticket(ticket)


def ticket_public(ticket) -> dict:  # pragma: no cover - alias for clarity
    return serializers_ticket(ticket)
