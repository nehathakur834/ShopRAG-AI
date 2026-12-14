"""Order, payment, shipment, refund and cancellation schemas."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class OrderItemOut(BaseModel):
    id: uuid.UUID
    product_id: uuid.UUID
    variant_id: uuid.UUID
    name: str
    sku: str
    size: str
    color: str
    quantity: int
    unit_price_minor: int
    unit_price_display: str
    line_total_minor: int
    line_total_display: str
    is_returnable: bool


class PaymentOut(BaseModel):
    id: uuid.UUID
    method: str
    status: str
    amount_minor: int
    amount_display: str
    provider_reference: str | None
    failure_reason: str | None
    paid_at: datetime | None
    is_cod: bool


class DeliveryEventOut(BaseModel):
    id: uuid.UUID
    status: str
    occurred_at: datetime
    reason: str | None
    location: str | None


class ShipmentOut(BaseModel):
    id: uuid.UUID
    carrier: str
    tracking_number: str
    status: str
    eta: datetime | None
    last_update_at: datetime
    delay_reason: str | None
    failed_attempts: int
    events: list[DeliveryEventOut]


class RefundOut(BaseModel):
    id: uuid.UUID
    refund_number: str
    status: str
    amount_minor: int
    amount_display: str
    reference: str | None
    reason: str | None
    estimated_business_days: int
    initiated_at: datetime
    completed_at: datetime | None


class ReturnItemOut(BaseModel):
    order_item_id: uuid.UUID
    product_name: str
    sku: str
    quantity: int


class ReturnOut(BaseModel):
    id: uuid.UUID
    return_number: str
    order_id: uuid.UUID
    type: str
    status: str
    reason: str
    pickup_slot: datetime | None
    pickup_address: str | None
    rejection_reason: str | None
    created_at: datetime
    items: list[ReturnItemOut]


class OrderSummaryOut(BaseModel):
    id: uuid.UUID
    order_number: str
    status: str
    status_label: str
    total_minor: int
    total_display: str
    currency: str
    placed_at: datetime
    delivered_at: datetime | None
    item_count: int
    item_preview: list[str]
    can_cancel: bool


class OrderDetailOut(OrderSummaryOut):
    shipping_address: str
    items: list[OrderItemOut]
    payments: list[PaymentOut]
    shipment: ShipmentOut | None
    refunds: list[RefundOut]
    returns: list[ReturnOut]
    timeline: list[dict]
    version: int


class CancelPreviewRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=280)


class CancelPreviewOut(BaseModel):
    order_id: uuid.UUID
    order_number: str
    eligible: bool
    reason: str
    consequences: list[str]
    confirmation_token: str | None = None
    expires_in_seconds: int | None = None


class CancelConfirmRequest(BaseModel):
    confirmation_token: str
    reason: str | None = Field(default=None, max_length=280)
    idempotency_key: str | None = Field(default=None, max_length=120)


class CancelResultOut(BaseModel):
    order_id: uuid.UUID
    order_number: str
    status: str
    cancelled_at: datetime
    message: str
    idempotent_replay: bool = False
