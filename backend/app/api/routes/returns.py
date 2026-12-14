"""Return and exchange endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, client_ip, require_customer
from app.database.session import get_session
from app.schemas.common import Page
from app.schemas.order import ReturnOut
from app.schemas.return_schema import ReturnCreateRequest
from app.services import return_service

router = APIRouter(prefix="/api", tags=["returns"])


@router.post("/returns", response_model=ReturnOut, status_code=201)
async def create_return(
    payload: ReturnCreateRequest,
    request: Request,
    response: Response,
    auth: AuthContext = Depends(require_customer),
    session: AsyncSession = Depends(get_session),
) -> dict:
    result = await return_service.create_return(
        session,
        customer=auth.customer,
        order_id=payload.order_id,
        return_type=payload.type,
        reason=payload.reason,
        items=payload.items,
        pickup_slot=payload.pickup_slot,
        idempotency_key=payload.idempotency_key,
        ip_address=client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    if result.get("idempotent_replay"):
        response.status_code = 200
    return result


@router.get("/returns", response_model=Page[ReturnOut])
async def list_returns(
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=50),
    auth: AuthContext = Depends(require_customer),
    session: AsyncSession = Depends(get_session),
) -> dict:
    return await return_service.list_returns(
        session, auth.customer.id, page=page, page_size=page_size
    )


@router.get("/returns/{return_id}", response_model=ReturnOut)
async def get_return(
    return_id: uuid.UUID,
    auth: AuthContext = Depends(require_customer),
    session: AsyncSession = Depends(get_session),
) -> dict:
    return await return_service.get_return(session, auth.customer.id, return_id)


@router.get("/orders/{order_id}/returns/eligibility")
async def return_eligibility(
    order_id: uuid.UUID,
    auth: AuthContext = Depends(require_customer),
    session: AsyncSession = Depends(get_session),
) -> dict:
    return await return_service.eligibility(session, auth.customer.id, order_id)
