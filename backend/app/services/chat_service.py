"""Chat session and history helpers."""

from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.models import ChatSession
from app.repositories import chat as chat_repo


async def create_session(session: AsyncSession, customer_id: uuid.UUID) -> ChatSession:
    chat = await chat_repo.create_session(session, customer_id)
    await session.commit()
    return chat


async def history(
    session: AsyncSession,
    customer_id: uuid.UUID,
    session_id: uuid.UUID | None,
    *,
    limit: int = 100,
) -> dict:
    if session_id is None:
        chat = await chat_repo.latest_active_session(session, customer_id)
        if chat is None:
            raise NotFoundError("No chat session found", code="chat_session_not_found")
    else:
        chat = await chat_repo.get_session(session, customer_id, session_id)
        if chat is None:
            raise NotFoundError("Chat session not found", code="chat_session_not_found")
    messages = await chat_repo.session_messages(session, customer_id, chat.id, limit=limit)
    return {
        "session_id": chat.id,
        "messages": [
            {
                "id": m.id,
                "role": m.role,
                "text": m.text,
                "intent": m.intent,
                "confidence": m.confidence,
                "cards": m.cards,
                "source_refs": m.source_refs,
                "created_at": m.created_at,
            }
            for m in messages
        ],
        "has_more": False,
    }
