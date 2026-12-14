"""Chat session, message and history endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, require_customer
from app.chatbot.engine import chat_engine
from app.core.rate_limit import limiter
from app.database.session import get_session
from app.schemas.chat import ChatHistoryOut, ChatMessageRequest, ChatResponse, ChatSessionOut
from app.services import chat_service

router = APIRouter(prefix="/api/chat", tags=["chat"])


@router.post("/session", response_model=ChatSessionOut, status_code=201)
async def create_session(
    auth: AuthContext = Depends(require_customer),
    session: AsyncSession = Depends(get_session),
) -> dict:
    chat = await chat_service.create_session(session, auth.customer.id)
    return {
        "session_id": chat.id,
        "started_at": chat.started_at,
        "last_activity_at": chat.last_activity_at,
        "message_count": 0,
    }


@router.post("/message", response_model=ChatResponse)
async def send_message(
    payload: ChatMessageRequest,
    auth: AuthContext = Depends(require_customer),
    session: AsyncSession = Depends(get_session),
) -> dict:
    await limiter.check(f"chat:{auth.customer.id}", limit=40, window_seconds=60)
    return await chat_engine.handle(
        session,
        customer=auth.customer,
        text=payload.message,
        session_id=payload.session_id,
        idempotency_key=payload.idempotency_key,
    )


@router.get("/history", response_model=ChatHistoryOut)
async def history(
    session_id: uuid.UUID | None = Query(None),
    auth: AuthContext = Depends(require_customer),
    session: AsyncSession = Depends(get_session),
) -> dict:
    return await chat_service.history(session, auth.customer.id, session_id)
