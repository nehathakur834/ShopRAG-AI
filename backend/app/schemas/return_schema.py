"""Return/exchange request schemas."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field, field_validator


class ReturnItemIn(BaseModel):
    order_item_id: uuid.UUID
    quantity: int = Field(ge=1, le=20)


class ReturnCreateRequest(BaseModel):
    order_id: uuid.UUID
    type: str = Field(default="RETURN", pattern="^(RETURN|EXCHANGE)$")
    reason: str = Field(min_length=3, max_length=280)
    items: list[ReturnItemIn] = Field(min_length=1, max_length=20)
    pickup_slot: datetime | None = None
    idempotency_key: str | None = Field(default=None, max_length=120)

    @field_validator("reason")
    @classmethod
    def _reason_clean(cls, value: str) -> str:
        return " ".join(value.split())
