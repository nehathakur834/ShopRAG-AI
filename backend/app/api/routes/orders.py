"""Customer order, tracking, payment, refund and cancellation endpoints."""

from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, client_ip, require_customer
from app.database.session import get_session
from app.models.enums import ORDER_STATUSES
from app.schemas.order import (
    CancelConfirmRequest,
    CancelPreviewOut,
    CancelPreviewRequest,
    CancelResultOut,
    OrderDetailOut,
    OrderSummaryOut,
)
from app.schemas.common import Page
from app.services import order_service

router = APIRouter(prefix="/api/orders", tags=["orders"])


@router.get("", response_model=Page[OrderSummaryOut])
async def list_orders(
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=50),
    status: str | None = Query(None),
    search: str | None = Query(None, max_length=64),
    auth: AuthContext = Depends(require_customer),
    session: AsyncSession = Depends(get_session),
) -> dict:
    if status and status not in ORDER_STATUSES:
        status = None
    return await order_service.list_orders(
        session,
        auth.customer.id,
        page=page,
        page_size=page_size,
        status=status,
        search=search,
    )


@router.get("/{order_id}", response_model=OrderDetailOut)
async def get_order(
    order_id: uuid.UUID,
    auth: AuthContext = Depends(require_customer),
    session: AsyncSession = Depends(get_session),
) -> dict:
    return await order_service.get_order_detail(session, auth.customer.id, order_id)


@router.get("/{order_id}/status")
async def get_status(
    order_id: uuid.UUID,
    auth: AuthContext = Depends(require_customer),
    session: AsyncSession = Depends(get_session),
) -> dict:
    return await order_service.get_status(session, auth.customer.id, order_id)


@router.get("/{order_id}/tracking")
async def get_tracking(
    order_id: uuid.UUID,
    auth: AuthContext = Depends(require_customer),
    session: AsyncSession = Depends(get_session),
) -> dict:
    return await order_service.get_tracking(session, auth.customer.id, order_id)


@router.get("/{order_id}/payment")
async def get_payment(
    order_id: uuid.UUID,
    auth: AuthContext = Depends(require_customer),
    session: AsyncSession = Depends(get_session),
) -> dict:
    return await order_service.get_payment(session, auth.customer.id, order_id)


@router.get("/{order_id}/refund")
async def get_refund(
    order_id: uuid.UUID,
    auth: AuthContext = Depends(require_customer),
    session: AsyncSession = Depends(get_session),
) -> dict:
    return await order_service.get_refund(session, auth.customer.id, order_id)


@router.post("/{order_id}/cancel/preview", response_model=CancelPreviewOut)
async def cancel_preview(
    order_id: uuid.UUID,
    payload: CancelPreviewRequest,
    auth: AuthContext = Depends(require_customer),
    session: AsyncSession = Depends(get_session),
) -> dict:
    return await order_service.cancel_preview(session, auth.customer, order_id, payload.reason)


@router.post("/{order_id}/cancel", response_model=CancelResultOut)
async def cancel_order(
    order_id: uuid.UUID,
    payload: CancelConfirmRequest,
    request: Request,
    response: Response,
    auth: AuthContext = Depends(require_customer),
    session: AsyncSession = Depends(get_session),
) -> dict:
    result = await order_service.cancel_order(
        session,
        customer=auth.customer,
        order_id=order_id,
        confirmation_token=payload.confirmation_token,
        reason=payload.reason,
        idempotency_key=payload.idempotency_key,
        ip_address=client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    if result.get("idempotent_replay"):
        response.status_code = 200
    return result
