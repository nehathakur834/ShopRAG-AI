"""Delivery webhook event payload."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field, field_validator

SHIPMENT_STATUS_VALUES = (
    "LABEL_CREATED",
    "PICKED_UP",
    "IN_TRANSIT",
    "OUT_FOR_DELIVERY",
    "DELIVERED",
    "DELAYED",
    "FAILED_ATTEMPT",
    "RETURNED",
)


class DeliveryWebhookPayload(BaseModel):
    event_id: str = Field(min_length=4, max_length=100)
    tracking_number: str = Field(min_length=4, max_length=64)
    status: str
    occurred_at: datetime
    reason: str | None = Field(default=None, max_length=280)
    location: str | None = Field(default=None, max_length=160)
    eta: datetime | None = None
    carrier: str | None = Field(default=None, max_length=60)

    @field_validator("status")
    @classmethod
    def _status_valid(cls, value: str) -> str:
        value = value.upper().strip()
        if value not in SHIPMENT_STATUS_VALUES:
            raise ValueError(f"status must be one of {SHIPMENT_STATUS_VALUES}")
        return value

    @field_validator("tracking_number")
    @classmethod
    def _tracking_clean(cls, value: str) -> str:
        return value.strip().upper()
