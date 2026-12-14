"""Returns, refunds and support tickets."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDMixin
from app.models.enums import REFUND_STATUSES, RETURN_STATUSES, TICKET_STATUSES

_return_status_sql = ", ".join(f"'{s}'" for s in RETURN_STATUSES)
_refund_status_sql = ", ".join(f"'{s}'" for s in REFUND_STATUSES)
_ticket_status_sql = ", ".join(f"'{s}'" for s in TICKET_STATUSES)


class Return(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "returns"
    __table_args__ = (
        CheckConstraint(f"status IN ({_return_status_sql})", name="status_valid"),
        CheckConstraint("type IN ('RETURN','EXCHANGE')", name="type_valid"),
        Index("ix_returns_customer_id_created_at", "customer_id", "created_at"),
        Index("ix_returns_order_id", "order_id"),
    )

    return_number: Mapped[str] = mapped_column(String(24), nullable=False, unique=True)
    order_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("orders.id", ondelete="RESTRICT"), nullable=False
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("customers.id", ondelete="RESTRICT"), nullable=False
    )
    type: Mapped[str] = mapped_column(String(16), nullable=False, default="RETURN")
    reason: Mapped[str] = mapped_column(String(300), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    pickup_slot: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    pickup_address: Mapped[str | None] = mapped_column(Text)
    rejection_reason: Mapped[str | None] = mapped_column(String(400))
    admin_note: Mapped[str | None] = mapped_column(Text)

    order: Mapped["Order"] = relationship(back_populates="returns")  # noqa: F821
    items: Mapped[list["ReturnItem"]] = relationship(
        back_populates="return_request", cascade="all, delete-orphan", lazy="selectin"
    )


class ReturnItem(UUIDMixin, Base):
    __tablename__ = "return_items"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="quantity_positive"),
        Index("ix_return_items_return_id", "return_id"),
    )

    return_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("returns.id", ondelete="CASCADE"), nullable=False
    )
    order_item_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("order_items.id", ondelete="RESTRICT"), nullable=False
    )
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    product_name: Mapped[str] = mapped_column(String(200), nullable=False)
    sku: Mapped[str] = mapped_column(String(64), nullable=False)

    return_request: Mapped[Return] = relationship(back_populates="items")


class Refund(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "refunds"
    __table_args__ = (
        CheckConstraint(f"status IN ({_refund_status_sql})", name="status_valid"),
        CheckConstraint("amount_minor >= 0", name="amount_non_negative"),
        Index("ix_refunds_customer_id_created_at", "customer_id", "created_at"),
        Index("ix_refunds_order_id", "order_id"),
    )

    refund_number: Mapped[str] = mapped_column(String(24), nullable=False, unique=True)
    order_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("orders.id", ondelete="RESTRICT"), nullable=False
    )
    payment_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("payments.id", ondelete="RESTRICT"), nullable=False
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("customers.id", ondelete="RESTRICT"), nullable=False
    )
    amount_minor: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(
        String(3), nullable=False, default="INR", server_default="INR"
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    reference: Mapped[str | None] = mapped_column(String(80), unique=True)
    reason: Mapped[str | None] = mapped_column(String(300))
    estimated_business_days: Mapped[int] = mapped_column(
        Integer, nullable=False, default=7, server_default="7"
    )
    initiated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    order: Mapped["Order"] = relationship(back_populates="refunds")  # noqa: F821


class SupportTicket(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "support_tickets"
    __table_args__ = (
        CheckConstraint(f"status IN ({_ticket_status_sql})", name="status_valid"),
        Index("ix_support_tickets_customer_id_created_at", "customer_id", "created_at"),
        Index("ix_support_tickets_status_created_at", "status", "created_at"),
    )

    ticket_number: Mapped[str] = mapped_column(String(24), nullable=False, unique=True)
    customer_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("customers.id", ondelete="RESTRICT"), nullable=False
    )
    order_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("orders.id", ondelete="SET NULL")
    )
    category: Mapped[str] = mapped_column(String(48), nullable=False)
    subject: Mapped[str] = mapped_column(String(160), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="OPEN")
    admin_response: Mapped[str | None] = mapped_column(Text)
    responded_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("customers.id", ondelete="SET NULL")
    )
    responded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
