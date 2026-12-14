"""Support ticket endpoints for customers."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, client_ip, require_customer
from app.database.session import get_session
from app.schemas.common import Page
from app.schemas.support import TicketCreateRequest, TicketFollowUpRequest, TicketOut
from app.services import support_service

router = APIRouter(prefix="/api/support", tags=["support"])


@router.post("/tickets", response_model=TicketOut, status_code=201)
async def create_ticket(
    payload: TicketCreateRequest,
    request: Request,
    auth: AuthContext = Depends(require_customer),
    session: AsyncSession = Depends(get_session),
) -> dict:
    return await support_service.create_ticket(
        session,
        customer=auth.customer,
        category=payload.category,
        subject=payload.subject,
        message=payload.message,
        order_id=payload.order_id,
        ip_address=client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )


@router.get("/tickets", response_model=Page[TicketOut])
async def list_tickets(
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=50),
    status: str | None = Query(None),
    auth: AuthContext = Depends(require_customer),
    session: AsyncSession = Depends(get_session),
) -> dict:
    return await support_service.list_tickets(
        session, auth.customer.id, page=page, page_size=page_size, status=status
    )


@router.post("/tickets/{ticket_id}/reply", response_model=TicketOut)
async def follow_up_ticket(
    ticket_id: uuid.UUID,
    payload: TicketFollowUpRequest,
    request: Request,
    auth: AuthContext = Depends(require_customer),
    session: AsyncSession = Depends(get_session),
) -> dict:
    return await support_service.follow_up_ticket(
        session,
        customer=auth.customer,
        ticket_id=ticket_id,
        message=payload.message,
        ip_address=client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )


@router.get("/tickets/{ticket_id}", response_model=TicketOut)
async def get_ticket(
    ticket_id: uuid.UUID,
    auth: AuthContext = Depends(require_customer),
    session: AsyncSession = Depends(get_session),
) -> dict:
    return await support_service.get_ticket(session, auth.customer.id, ticket_id)
