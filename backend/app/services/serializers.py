"""Serializers converting ORM rows into API/chat payloads.

All customer-visible business values come from persisted records; wording is
templated, not fabricated.
"""

from __future__ import annotations

from datetime import datetime

from app.core.utils import ensure_utc, format_money, human_date
from app.models import (
    Order,
    OrderItem,
    Payment,
    Product,
    ProductVariant,
    Refund,
    Return,
    Shipment,
)
from app.models.enums import CANCELLABLE_STATUSES, OrderStatus

STATUS_LABELS = {
    "PENDING": "Pending payment confirmation",
    "CONFIRMED": "Order confirmed",
    "PROCESSING": "Processing",
    "PACKED": "Packed",
    "SHIPPED": "Shipped",
    "OUT_FOR_DELIVERY": "Out for delivery",
    "DELIVERED": "Delivered",
    "CANCELLED": "Cancelled",
    "FAILED": "Failed",
    "DELAYED": "Delayed",
}

SHIPMENT_LABELS = {
    "LABEL_CREATED": "Label created",
    "PICKED_UP": "Picked up by carrier",
    "IN_TRANSIT": "In transit",
    "OUT_FOR_DELIVERY": "Out for delivery",
    "DELIVERED": "Delivered",
    "DELAYED": "Delayed",
    "FAILED_ATTEMPT": "Delivery attempt failed",
    "RETURNED": "Returned to sender",
}


def status_label(status: str) -> str:
    return STATUS_LABELS.get(status, status.replace("_", " ").title())


def product_variant_out(variant: ProductVariant) -> dict:
    available = variant.inventory.available if variant.inventory else 0
    return {
        "id": variant.id,
        "sku": variant.sku,
        "size": variant.size,
        "color": variant.color,
        "available": available,
    }


def product_out(product: Product) -> dict:
    variants = [v for v in product.variants if v.is_active]
    total = sum(v.inventory.available if v.inventory else 0 for v in variants)
    return {
        "id": product.id,
        "name": product.name,
        "slug": product.slug,
        "category": product.category,
        "description": product.description,
        "price_minor": product.price_minor,
        "currency": product.currency,
        "price_display": format_money(product.price_minor, product.currency),
        "is_returnable": product.is_returnable,
        "image_emoji": product.image_emoji,
        "image_url": product.image_url,
        "in_stock": total > 0,
        "total_available": total,
        "variants": [product_variant_out(v) for v in variants],
    }


def order_item_out(item: OrderItem) -> dict:
    return {
        "id": item.id,
        "product_id": item.product_id,
        "variant_id": item.variant_id,
        "name": item.product_name,
        "sku": item.sku,
        "size": item.size,
        "color": item.color,
        "quantity": item.quantity,
        "unit_price_minor": item.unit_price_minor,
        "unit_price_display": format_money(item.unit_price_minor),
        "line_total_minor": item.line_total_minor,
        "line_total_display": format_money(item.line_total_minor),
        "is_returnable": item.is_returnable,
    }


def payment_out(payment: Payment) -> dict:
    return {
        "id": payment.id,
        "method": payment.method,
        "status": payment.status,
        "amount_minor": payment.amount_minor,
        "amount_display": format_money(payment.amount_minor, payment.currency),
        "provider_reference": payment.provider_reference,
        "failure_reason": payment.failure_reason,
        "paid_at": payment.paid_at,
        "is_cod": payment.method == "COD",
    }


def shipment_out(shipment: Shipment) -> dict:
    return {
        "id": shipment.id,
        "carrier": shipment.carrier,
        "tracking_number": shipment.tracking_number,
        "status": shipment.status,
        "eta": shipment.eta,
        "last_update_at": shipment.last_update_at,
        "delay_reason": shipment.delay_reason,
        "failed_attempts": shipment.failed_attempts,
        "events": [
            {
                "id": event.id,
                "status": event.status,
                "occurred_at": event.occurred_at,
                "reason": event.reason,
                "location": event.location,
            }
            for event in sorted(shipment.events, key=lambda e: ensure_utc(e.occurred_at))
        ],
    }


def refund_out(refund: Refund) -> dict:
    return {
        "id": refund.id,
        "refund_number": refund.refund_number,
        "status": refund.status,
        "amount_minor": refund.amount_minor,
        "amount_display": format_money(refund.amount_minor, refund.currency),
        "reference": refund.reference,
        "reason": refund.reason,
        "estimated_business_days": refund.estimated_business_days,
        "initiated_at": refund.initiated_at,
        "completed_at": refund.completed_at,
    }


def return_out(ret: Return) -> dict:
    return {
        "id": ret.id,
        "return_number": ret.return_number,
        "order_id": ret.order_id,
        "type": ret.type,
        "status": ret.status,
        "reason": ret.reason,
        "pickup_slot": ret.pickup_slot,
        "pickup_address": ret.pickup_address,
        "rejection_reason": ret.rejection_reason,
        "created_at": ret.created_at,
        "items": [
            {
                "order_item_id": item.order_item_id,
                "product_name": item.product_name,
                "sku": item.sku,
                "quantity": item.quantity,
            }
            for item in ret.items
        ],
    }


def can_cancel(order: Order) -> bool:
    if order.status not in CANCELLABLE_STATUSES:
        return False
    shipment = order.shipment
    if shipment and shipment.status in {
        "PICKED_UP",
        "IN_TRANSIT",
        "OUT_FOR_DELIVERY",
        "DELIVERED",
    }:
        return False
    return True


def order_summary(order: Order) -> dict:
    return {
        "id": order.id,
        "order_number": order.order_number,
        "status": order.status,
        "status_label": status_label(order.status),
        "total_minor": order.total_minor,
        "total_display": format_money(order.total_minor, order.currency),
        "currency": order.currency,
        "placed_at": order.placed_at,
        "delivered_at": order.delivered_at,
        "item_count": sum(i.quantity for i in order.items),
        "item_preview": [f"{i.quantity} × {i.product_name}" for i in order.items[:3]],
        "can_cancel": can_cancel(order),
    }


def order_detail(order: Order) -> dict:
    base = order_summary(order)
    timeline: list[dict] = []
    for event in order.events or []:
        timeline.append(
            {
                "type": event.event_type,
                "label": event.description,
                "at": event.created_at,
                "source": "order",
            }
        )
    if order.shipment:
        for event in order.shipment.events or []:
            timeline.append(
                {
                    "type": event.status,
                    "label": SHIPMENT_LABELS.get(event.status, event.status),
                    "at": event.occurred_at,
                    "reason": event.reason,
                    "location": event.location,
                    "source": "shipment",
                }
            )
    timeline.sort(key=lambda e: ensure_utc(e["at"]))
    base.update(
        {
            "shipping_address": order.shipping_address,
            "items": [order_item_out(i) for i in order.items],
            "payments": [payment_out(p) for p in sorted(order.payments, key=lambda p: p.created_at)],
            "shipment": shipment_out(order.shipment) if order.shipment else None,
            "refunds": [refund_out(r) for r in order.refunds],
            "returns": [return_out(r) for r in order.returns],
            "timeline": timeline,
            "version": order.version,
        }
    )
    return base


def short_order_line(order: Order) -> str:
    return (
        f"{order.order_number} ({status_label(order.status)}, "
        f"{format_money(order.total_minor, order.currency)}, placed {human_date(order.placed_at)})"
    )


def order_reference_card(order: Order) -> dict:
    return {"type": "order", "data": order_summary(order)}


def order_tracking_card(order: Order) -> dict:
    if not order.shipment:
        return {"type": "order", "data": order_summary(order)}
    return {
        "type": "tracking",
        "data": {
            "order_id": order.id,
            "order_number": order.order_number,
            "order_status": order.status,
            **shipment_out(order.shipment),
            "shipping_address": order.shipping_address,
        },
    }


def payment_card(order: Order, payment: Payment) -> dict:
    return {
        "type": "payment",
        "data": {
            "order_id": order.id,
            "order_number": order.order_number,
            "order_status": order.status,
            **payment_out(payment),
        },
    }


def refund_card(refund: Refund, order: Order) -> dict:
    return {
        "type": "refund",
        "data": {
            "order_id": order.id,
            "order_number": order.order_number,
            **refund_out(refund),
            "timeline_note": (
                f"Refunds are estimated at {refund.estimated_business_days} business days "
                "after approval; completion requires the payment provider confirmation."
            ),
        },
    }


def product_card(product: Product) -> dict:
    return {"type": "product", "data": product_out(product)}


def datetime_iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    return ensure_utc(value).isoformat()


def delivery_status_to_order_status(status: str) -> str | None:
    return {
        "PICKED_UP": OrderStatus.SHIPPED.value,
        "IN_TRANSIT": OrderStatus.SHIPPED.value,
        "OUT_FOR_DELIVERY": OrderStatus.OUT_FOR_DELIVERY.value,
        "DELIVERED": OrderStatus.DELIVERED.value,
        "DELAYED": OrderStatus.DELAYED.value,
        "RETURNED": OrderStatus.FAILED.value,
    }.get(status)
