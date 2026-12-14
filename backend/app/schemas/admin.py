"""Administration schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class DashboardMetrics(BaseModel):
    total_orders: int
    by_status: dict[str, int]
    pending_orders: int
    shipped_orders: int
    delivered_orders: int
    delayed_orders: int
    active_chats: int
    active_chat_window_minutes: int
    total_queries: int
    unresolved_questions: int
    open_tickets: int
    total_customers: int
    total_products: int
    low_stock_variants: int
    revenue_minor: int
    revenue_display: str


class RecentEventOut(BaseModel):
    id: uuid.UUID
    event_type: str
    order_number: str | None
    customer_email: str | None
    created_at: datetime
    detail: str | None


class DashboardOut(BaseModel):
    metrics: DashboardMetrics
    recent_events: list[RecentEventOut]
    generated_at: datetime


class AnalyticsOut(BaseModel):
    window_days: int
    total_queries: int
    by_intent: list[dict[str, Any]]
    unresolved_questions: int
    low_confidence_queries: int
    avg_confidence: float
    sources_served: int
    tickets_created: int


class DocumentOut(BaseModel):
    id: uuid.UUID
    filename: str
    content_type: str
    size_bytes: int
    status: str
    version: int
    page_count: int
    chunk_count: int
    error: str | None
    indexed_at: datetime | None
    created_at: datetime
    deduplicated: bool = False


class ReindexRequest(BaseModel):
    document_id: uuid.UUID | None = None


class SimulateDeliveryRequest(BaseModel):
    # Optional so the order-scoped route can take the id from the path.
    order_id: uuid.UUID | None = None
    status: str = Field(pattern="^(PICKED_UP|IN_TRANSIT|OUT_FOR_DELIVERY|DELIVERED|DELAYED|FAILED_ATTEMPT)$")
    reason: str | None = Field(default=None, max_length=280)
    location: str | None = Field(default=None, max_length=160)
    external_event_id: str | None = Field(default=None, max_length=100)


class ReturnApprovalRequest(BaseModel):
    note: str | None = Field(default=None, max_length=2000)


class RefundCompletionRequest(BaseModel):
    reference: str | None = Field(default=None, max_length=80)


class AdminOrderRow(BaseModel):
    id: uuid.UUID
    order_number: str
    customer_email: str
    status: str
    total_minor: int
    total_display: str
    placed_at: datetime
    tracking_number: str | None
    shipment_status: str | None
