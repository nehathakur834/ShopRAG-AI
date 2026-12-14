"""Support ticket schemas."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class TicketCreateRequest(BaseModel):
    category: str = Field(pattern="^(ORDER_ISSUE|MISSING_ORDER|LOST_DELIVERY|PAYMENT_DISPUTE|REFUND_INVESTIGATION|HUMAN_SUPPORT|OTHER)$")
    subject: str = Field(min_length=3, max_length=160)
    message: str = Field(min_length=5, max_length=4000)
    order_id: uuid.UUID | None = None
    idempotency_key: str | None = Field(default=None, max_length=120)


class TicketOut(BaseModel):
    id: uuid.UUID
    ticket_number: str
    category: str
    subject: str
    message: str
    status: str
    order_id: uuid.UUID | None
    admin_response: str | None
    responded_at: datetime | None
    created_at: datetime
    updated_at: datetime


class TicketFollowUpRequest(BaseModel):
    message: str = Field(min_length=5, max_length=4000)


class TicketReplyRequest(BaseModel):
    response: str = Field(min_length=3, max_length=4000)
    status: str = Field(default="RESOLVED", pattern="^(IN_PROGRESS|RESOLVED|CLOSED)$")
