"""Admin-only endpoints: metrics, documents, tickets, delivery simulation."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, File, Query, Request, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, client_ip, require_admin
from app.core.errors import ValidationError
from app.database.session import get_session
from app.models.enums import ORDER_STATUSES
from app.schemas.admin import (
    AdminOrderRow,
    AnalyticsOut,
    DashboardOut,
    DocumentOut,
    ReindexRequest,
    RefundCompletionRequest,
    ReturnApprovalRequest,
    SimulateDeliveryRequest,
)
from app.schemas.common import Page
from app.schemas.support import TicketOut, TicketReplyRequest
from app.services import (
    admin_service,
    after_sales_service,
    delivery_service,
    document_service,
    support_service,
)

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get("/dashboard", response_model=DashboardOut)
async def dashboard(
    auth: AuthContext = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict:
    return await admin_service.dashboard(session)


@router.get("/chatbot/analytics", response_model=AnalyticsOut)
async def analytics(
    window_days: int = Query(7, ge=1, le=90),
    auth: AuthContext = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict:
    return await admin_service.analytics(session, window_days=window_days)


@router.get("/orders", response_model=Page[AdminOrderRow])
async def admin_orders(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status: str | None = Query(None),
    search: str | None = Query(None, max_length=120),
    auth: AuthContext = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict:
    if status and status not in ORDER_STATUSES:
        status = None
    return await admin_service.list_orders(
        session, page=page, page_size=page_size, status=status, search=search
    )


@router.get("/tickets", response_model=Page[TicketOut])
async def admin_tickets(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status: str | None = Query(None),
    auth: AuthContext = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict:
    from app.repositories import support as support_repo
    from app.services.support_service import serializers_ticket

    tickets, total = await support_repo.admin_list_tickets(
        session, page=page, page_size=page_size, status=status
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


@router.post("/tickets/{ticket_id}/reply", response_model=TicketOut)
async def reply_ticket(
    ticket_id: uuid.UUID,
    payload: TicketReplyRequest,
    auth: AuthContext = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict:
    return await support_service.reply_to_ticket(
        session,
        admin=auth.customer,
        ticket_id=ticket_id,
        response=payload.response,
        status=payload.status,
    )


@router.get("/returns")
async def admin_returns(
    status: str | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    auth: AuthContext = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict:
    return await after_sales_service.list_returns(
        session, status=status, page=page, page_size=page_size
    )


@router.post("/returns/{return_id}/approve")
async def approve_return(
    return_id: uuid.UUID,
    request: Request,
    payload: ReturnApprovalRequest | None = None,
    auth: AuthContext = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict:
    return await after_sales_service.approve_return(
        session,
        auth.customer,
        return_id,
        note=payload.note if payload else None,
        ip_address=client_ip(request),
    )


@router.get("/refunds")
async def admin_refunds(
    status: str | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    auth: AuthContext = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict:
    return await after_sales_service.list_refunds(
        session, status=status, page=page, page_size=page_size
    )


@router.post("/refunds/{refund_id}/complete")
async def complete_refund(
    refund_id: uuid.UUID,
    request: Request,
    payload: RefundCompletionRequest | None = None,
    auth: AuthContext = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict:
    return await after_sales_service.complete_refund(
        session,
        auth.customer,
        refund_id,
        reference=payload.reference if payload else None,
        ip_address=client_ip(request),
    )


@router.post("/documents/upload", status_code=202)
async def upload_document(
    request: Request,
    file: UploadFile = File(...),
    auth: AuthContext = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict:
    return await document_service.save_upload(
        session, auth.customer, file, ip_address=client_ip(request)
    )


@router.get("/documents")
async def list_documents(
    auth: AuthContext = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict:
    return await document_service.list_documents(session)


@router.delete("/documents/{document_id}")
async def delete_document(
    document_id: uuid.UUID,
    request: Request,
    auth: AuthContext = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict:
    return await document_service.delete_document(
        session, auth.customer, document_id, ip_address=client_ip(request)
    )


@router.post("/documents/reindex")
async def reindex_documents(
    request: Request,
    payload: ReindexRequest | None = None,
    auth: AuthContext = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict:
    document_id = payload.document_id if payload else None
    return await document_service.reindex(
        session, auth.customer, document_id, ip_address=client_ip(request)
    )


@router.post("/simulate/delivery")
async def simulate_delivery(
    payload: SimulateDeliveryRequest,
    auth: AuthContext = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict:
    if payload.order_id is None:
        raise ValidationError(
            "order_id is required for this route; use "
            "POST /api/admin/orders/{order_id}/simulate-delivery to pass it in the path",
            code="order_id_required",
        )
    return await delivery_service.simulate_event(
        session,
        order_id=payload.order_id,
        status=payload.status,
        reason=payload.reason,
        location=payload.location,
        external_event_id=payload.external_event_id,
    )


@router.post("/orders/{order_id}/simulate-delivery")
async def simulate_delivery_for_order(
    order_id: uuid.UUID,
    payload: SimulateDeliveryRequest,
    auth: AuthContext = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """Order-scoped alias of the delivery simulator.

    The documented simulator takes the order id in the body; this route offers
    the same operation with the order in the path for API clients that expect it.
    """
    if payload.order_id is not None and payload.order_id != order_id:
        raise ValidationError(
            "Body order_id does not match the order id in the path",
            code="order_id_mismatch",
        )
    return await delivery_service.simulate_event(
        session,
        order_id=order_id,
        status=payload.status,
        reason=payload.reason,
        location=payload.location,
        external_event_id=payload.external_event_id,
    )
