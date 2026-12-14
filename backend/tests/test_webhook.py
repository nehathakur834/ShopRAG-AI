"""Signed delivery webhook: signature, replay, ordering and transitions."""

from __future__ import annotations

import json
import time
from datetime import timedelta

from sqlalchemy import select

from app.core.security import sign_delivery_payload
from app.core.utils import now_utc
from app.models import Notification, Order, Shipment
from conftest import login


def signed(payload: dict, *, timestamp: str | None = None, secret_override: str | None = None):
    body = json.dumps(payload, separators=(",", ":")).encode()
    timestamp = timestamp or str(int(time.time()))
    signature = sign_delivery_payload(timestamp, body)
    if secret_override:
        signature = "0" * 64
    return body, {"X-Timestamp": timestamp, "X-Signature": signature, "Content-Type": "application/json"}


def event(tracking: str, status: str, event_id: str, **extra) -> dict:
    payload = {
        "event_id": event_id,
        "tracking_number": tracking,
        "status": status,
        "occurred_at": now_utc().isoformat(),
        "location": "Demo hub",
    }
    payload.update(extra)
    return payload


async def test_webhook_requires_valid_signature(client, world) -> None:
    body, headers = signed(
        event("SATRK100003", "OUT_FOR_DELIVERY", "EVT-A"), secret_override="bad"
    )
    response = await client.post("/api/webhooks/delivery", content=body, headers=headers)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_signature"


async def test_webhook_requires_fresh_timestamp(client, world) -> None:
    old = str(int(time.time()) - 4000)
    body, headers = signed(event("SATRK100003", "OUT_FOR_DELIVERY", "EVT-B"), timestamp=old)
    response = await client.post("/api/webhooks/delivery", content=body, headers=headers)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "stale_webhook"


async def test_webhook_unknown_tracking(client, world) -> None:
    body, headers = signed(event("UNKNOWN123", "IN_TRANSIT", "EVT-C"))
    response = await client.post("/api/webhooks/delivery", content=body, headers=headers)
    assert response.status_code == 404


async def test_webhook_applies_event_and_deduplicates(client, world, db) -> None:
    payload = event("SATRK100003", "OUT_FOR_DELIVERY", "EVT-D")
    body, headers = signed(payload)
    first = await client.post("/api/webhooks/delivery", content=body, headers=headers)
    assert first.status_code == 200, first.text
    assert first.json()["status"] == "applied"

    order = await db.get(Order, world["shipped_order"].id)
    await db.refresh(order)
    assert order.status == "OUT_FOR_DELIVERY"

    shipment = (
        await db.execute(select(Shipment).where(Shipment.order_id == order.id))
    ).scalar_one()
    await db.refresh(shipment)
    assert shipment.status == "OUT_FOR_DELIVERY"

    notifications = (
        await db.execute(select(Notification).where(Notification.order_id == order.id))
    ).scalars().all()
    assert any(n.event_type == "OUT_FOR_DELIVERY" for n in notifications)

    duplicate = await client.post("/api/webhooks/delivery", content=body, headers=headers)
    assert duplicate.status_code == 200
    assert duplicate.json()["status"] == "duplicate"


async def test_webhook_out_of_order_is_stored_not_applied(client, world, db) -> None:
    payload = event(
        "SATRK100003",
        "PICKED_UP",
        "EVT-OLD",
        occurred_at=(now_utc() - timedelta(days=3)).isoformat(),
    )
    body, headers = signed(payload)
    response = await client.post("/api/webhooks/delivery", content=body, headers=headers)
    assert response.status_code == 200
    assert response.json()["status"] == "accepted_stale"

    shipment = (
        await db.execute(
            select(Shipment).where(Shipment.order_id == world["shipped_order"].id)
        )
    ).scalar_one()
    await db.refresh(shipment)
    assert shipment.status == "IN_TRANSIT"


async def test_webhook_rejects_invalid_transition(client, world, db) -> None:
    shipped = world["shipped_order"]
    shipment = (
        await db.execute(select(Shipment).where(Shipment.order_id == shipped.id))
    ).scalar_one()
    shipment.status = "DELIVERED"
    await db.commit()

    body, headers = signed(event("SATRK100003", "IN_TRANSIT", "EVT-E"))
    response = await client.post("/api/webhooks/delivery", content=body, headers=headers)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "invalid_transition"


async def test_webhook_rejects_cancelled_order(client, world, db) -> None:
    packed = world["packed_order"]
    shipment = Shipment(
        order_id=packed.id,
        carrier="Delhivery",
        tracking_number="SATRK100002",
        status="LABEL_CREATED",
        last_update_at=now_utc() - timedelta(hours=2),
    )
    db.add(shipment)
    packed.status = "CANCELLED"
    await db.commit()

    body, headers = signed(event("SATRK100002", "PICKED_UP", "EVT-F"))
    response = await client.post("/api/webhooks/delivery", content=body, headers=headers)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "order_cancelled"


async def test_admin_simulator_requires_admin(client, world) -> None:
    await login(client, "customer1@demo.test")
    response = await client.post(
        "/api/admin/simulate/delivery",
        json={"order_id": str(world["shipped_order"].id), "status": "OUT_FOR_DELIVERY"},
    )
    assert response.status_code == 403

    await login(client, "admin@demo.test")
    ok = await client.post(
        "/api/admin/simulate/delivery",
        json={"order_id": str(world["shipped_order"].id), "status": "OUT_FOR_DELIVERY"},
    )
    assert ok.status_code == 200
    assert ok.json()["simulated"] is True
