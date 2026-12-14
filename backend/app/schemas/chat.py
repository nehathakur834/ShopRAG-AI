"""Chatbot request/response schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, field_validator


class ChatMessageRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    session_id: uuid.UUID | None = None
    idempotency_key: str | None = Field(default=None, max_length=120)

    @field_validator("message")
    @classmethod
    def _strip(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("message must not be blank")
        return value


class ChatResponse(BaseModel):
    session_id: uuid.UUID
    message_id: uuid.UUID
    answer: str
    intent: str
    confidence: float
    response_type: str = "text"
    data: dict[str, Any] = {}
    cards: list[dict[str, Any]] = []
    sources: list[dict[str, Any]] = []
    actions: list[dict[str, Any]] = []
    suggested_questions: list[str] = []
    created_at: datetime
    timestamp: datetime | None = None
    llm_used: bool = False


class ChatMessageOut(BaseModel):
    id: uuid.UUID
    role: str
    text: str
    intent: str | None
    confidence: float | None
    cards: list[Any] | None
    source_refs: list[Any] | None
    created_at: datetime


class ChatSessionOut(BaseModel):
    session_id: uuid.UUID
    started_at: datetime
    last_activity_at: datetime
    message_count: int


class ChatHistoryOut(BaseModel):
    session_id: uuid.UUID
    messages: list[ChatMessageOut]
    has_more: bool = False
