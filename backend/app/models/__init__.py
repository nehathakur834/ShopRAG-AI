"""Import every model so Alembic and Base.metadata see the full schema."""

from app.models.after_sales import Refund, Return, ReturnItem, SupportTicket
from app.models.base import Base, TimestampMixin, UUIDMixin
from app.models.catalog import Inventory, Product, ProductEmbedding, ProductVariant
from app.models.chat import ChatMessage, ChatSession
from app.models.content import CustomerRecordEmbedding, DocumentChunk, UploadedDocument
from app.models.customer import AuthSession, Customer, CustomerAddress, OtpChallenge, WsTicket
from app.models.infra import AuditLog, IdempotencyKey, Notification, Outbox
from app.models.order import DeliveryEvent, Order, OrderEvent, OrderItem, Payment, Shipment

__all__ = [
    "Base",
    "TimestampMixin",
    "UUIDMixin",
    "Customer",
    "CustomerAddress",
    "AuthSession",
    "OtpChallenge",
    "WsTicket",
    "Product",
    "ProductEmbedding",
    "ProductVariant",
    "Inventory",
    "Order",
    "OrderItem",
    "Payment",
    "Shipment",
    "DeliveryEvent",
    "OrderEvent",
    "Return",
    "ReturnItem",
    "Refund",
    "SupportTicket",
    "ChatSession",
    "ChatMessage",
    "UploadedDocument",
    "DocumentChunk",
    "CustomerRecordEmbedding",
    "Notification",
    "Outbox",
    "AuditLog",
    "IdempotencyKey",
]
