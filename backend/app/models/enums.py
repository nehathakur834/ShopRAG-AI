"""Domain status constants shared by models, services and the UI."""

from __future__ import annotations

from enum import Enum


class StrEnum(str, Enum):
    def __str__(self) -> str:  # pragma: no cover - convenience
        return self.value


class CustomerRole(StrEnum):
    CUSTOMER = "customer"
    ADMIN = "admin"


class OrderStatus(StrEnum):
    PENDING = "PENDING"
    CONFIRMED = "CONFIRMED"
    PROCESSING = "PROCESSING"
    PACKED = "PACKED"
    SHIPPED = "SHIPPED"
    OUT_FOR_DELIVERY = "OUT_FOR_DELIVERY"
    DELIVERED = "DELIVERED"
    CANCELLED = "CANCELLED"
    FAILED = "FAILED"
    DELAYED = "DELAYED"


ORDER_STATUSES = tuple(s.value for s in OrderStatus)
CANCELLABLE_STATUSES = (
    OrderStatus.PENDING.value,
    OrderStatus.CONFIRMED.value,
    OrderStatus.PROCESSING.value,
    OrderStatus.PACKED.value,
)
DISPATCHED_STATUSES = (
    OrderStatus.SHIPPED.value,
    OrderStatus.OUT_FOR_DELIVERY.value,
    OrderStatus.DELIVERED.value,
    OrderStatus.DELAYED.value,
)


class PaymentStatus(StrEnum):
    PENDING = "PENDING"
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    REFUNDED = "REFUNDED"
    PARTIALLY_REFUNDED = "PARTIALLY_REFUNDED"


PAYMENT_STATUSES = tuple(s.value for s in PaymentStatus)


class PaymentMethod(StrEnum):
    UPI = "UPI"
    CARD = "CARD"
    NETBANKING = "NETBANKING"
    COD = "COD"


PAYMENT_METHODS = tuple(m.value for m in PaymentMethod)


class ShipmentStatus(StrEnum):
    LABEL_CREATED = "LABEL_CREATED"
    PICKED_UP = "PICKED_UP"
    IN_TRANSIT = "IN_TRANSIT"
    OUT_FOR_DELIVERY = "OUT_FOR_DELIVERY"
    DELIVERED = "DELIVERED"
    DELAYED = "DELAYED"
    FAILED_ATTEMPT = "FAILED_ATTEMPT"
    RETURNED = "RETURNED"


SHIPMENT_STATUSES = tuple(s.value for s in ShipmentStatus)


class ReturnType(StrEnum):
    RETURN = "RETURN"
    EXCHANGE = "EXCHANGE"


class ReturnStatus(StrEnum):
    REQUESTED = "REQUESTED"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    PICKUP_SCHEDULED = "PICKUP_SCHEDULED"
    PICKED_UP = "PICKED_UP"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


RETURN_STATUSES = tuple(s.value for s in ReturnStatus)


class RefundStatus(StrEnum):
    REQUESTED = "REQUESTED"
    APPROVED = "APPROVED"
    PROCESSING = "PROCESSING"
    COMPLETED = "COMPLETED"
    REJECTED = "REJECTED"


REFUND_STATUSES = tuple(s.value for s in RefundStatus)


class TicketStatus(StrEnum):
    OPEN = "OPEN"
    IN_PROGRESS = "IN_PROGRESS"
    RESOLVED = "RESOLVED"
    CLOSED = "CLOSED"


TICKET_STATUSES = tuple(s.value for s in TicketStatus)


class DocumentStatus(StrEnum):
    PENDING = "PENDING"
    INDEXING = "INDEXING"
    INDEXED = "INDEXED"
    FAILED = "FAILED"
    SUPERSEDED = "SUPERSEDED"


DOCUMENT_STATUSES = tuple(s.value for s in DocumentStatus)


class OutboxStatus(StrEnum):
    PENDING = "PENDING"
    PROCESSING = "PROCESSING"
    PUBLISHED = "PUBLISHED"
    FAILED = "FAILED"


OUTBOX_STATUSES = tuple(s.value for s in OutboxStatus)


class ChatRole(StrEnum):
    USER = "user"
    ASSISTANT = "assistant"
    SYSTEM = "system"


class Intent(StrEnum):
    ORDER_STATUS = "ORDER_STATUS"
    ORDER_HISTORY = "ORDER_HISTORY"
    ORDER_DETAILS = "ORDER_DETAILS"
    TRACK_SHIPMENT = "TRACK_SHIPMENT"
    DELIVERY_ESTIMATE = "DELIVERY_ESTIMATE"
    DELIVERY_DELAY = "DELIVERY_DELAY"
    PAYMENT_STATUS = "PAYMENT_STATUS"
    CANCEL_ORDER = "CANCEL_ORDER"
    RETURN_ELIGIBILITY = "RETURN_ELIGIBILITY"
    RETURN_REQUEST = "RETURN_REQUEST"
    RETURN_STATUS = "RETURN_STATUS"
    REFUND_STATUS = "REFUND_STATUS"
    PRODUCT_SEARCH = "PRODUCT_SEARCH"
    PRODUCT_PRICE = "PRODUCT_PRICE"
    PRODUCT_AVAILABILITY = "PRODUCT_AVAILABILITY"
    SHIPPING_POLICY = "SHIPPING_POLICY"
    RETURN_POLICY = "RETURN_POLICY"
    REFUND_POLICY = "REFUND_POLICY"
    CANCELLATION_POLICY = "CANCELLATION_POLICY"
    WARRANTY_POLICY = "WARRANTY_POLICY"
    GENERAL_POLICY = "GENERAL_POLICY"
    CREATE_SUPPORT_TICKET = "CREATE_SUPPORT_TICKET"
    GREETING = "GREETING"
    TODAY_DATE = "TODAY_DATE"
    UNKNOWN = "UNKNOWN"


REALTIME_EVENTS = (
    "ORDER_CONFIRMED",
    "ORDER_PACKED",
    "ORDER_SHIPPED",
    "OUT_FOR_DELIVERY",
    "ORDER_DELIVERED",
    "ORDER_CANCELLED",
    "DELIVERY_DELAYED",
    "PAYMENT_SUCCESS",
    "PAYMENT_FAILED",
    "REFUND_INITIATED",
    "REFUND_COMPLETED",
    "RETURN_APPROVED",
)
