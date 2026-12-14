"""Order reads, cancellation confirmation, idempotency and locking tests."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select

from app.models import Notification, Order, Outbox, Refund
from conftest import login


async def test_order_list_is_ownership_scoped(authed, world) -> None:
    response = await authed.get("/api/orders")
    assert response.status_code == 200
    numbers = {row["order_number"] for row in response.json()["items"]}
    assert numbers == {"ORD-100001", "ORD-100002", "ORD-100003"}
    assert "ORD-100004" not in numbers


async def test_order_detail_matches_database(authed, world) -> None:
    order = world["delivered_order"]
    response = await authed.get(f"/api/orders/{order.id}")
    assert response.status_code == 200
    payload = response.json()
    assert payload["order_number"] == "ORD-100001"
    assert payload["total_minor"] == order.total_minor
    assert payload["items"][0]["name"] == "Coastal Linen Shirt"
    assert payload["payments"][0]["status"] == "SUCCESS"
    assert payload["shipment"]["carrier"] == "Delhivery"
    assert payload["timeline"]


async def test_tracking_and_payment(authed, world) -> None:
    order = world["shipped_order"]
    tracking = await authed.get(f"/api/orders/{order.id}/tracking")
    assert tracking.status_code == 200
    assert tracking.json()["shipment"]["tracking_number"].startswith("SATRK")

    payment = await authed.get(f"/api/orders/{order.id}/payment")
    assert payment.status_code == 200
    assert payment.json()["payment"]["status"] == "SUCCESS"

    refund = await authed.get(f"/api/orders/{order.id}/refund")
    assert refund.status_code == 200
    assert refund.json()["refunds"] == []


async def test_cancel_preview_then_cancel_creates_refund_event_and_notification(
    authed, world, db
) -> None:
    order = world["packed_order"]
    preview = await authed.post(f"/api/orders/{order.id}/cancel/preview", json={})
    assert preview.status_code == 200
    body = preview.json()
    assert body["eligible"] is True
    assert body["confirmation_token"]
    assert any("refund" in line.lower() for line in body["consequences"])

    result = await authed.post(
        f"/api/orders/{order.id}/cancel",
        json={
            "confirmation_token": body["confirmation_token"],
            "reason": "Changed my mind",
            "idempotency_key": "cancel-key-1",
        },
    )
    assert result.status_code == 200, result.text
    assert result.json()["status"] == "CANCELLED"

    await db.refresh(order)
    assert order.status == "CANCELLED"
    assert order.version == 2

    refunds = (
        await db.execute(select(Refund).where(Refund.order_id == order.id))
    ).scalars().all()
    assert len(refunds) == 1
    assert refunds[0].status == "PROCESSING"

    notifications = (
        await db.execute(
            select(func.count()).select_from(Notification).where(Notification.order_id == order.id)
        )
    ).scalar()
    assert notifications >= 2  # cancellation + refund initiated

    outbox_events = (
        await db.execute(
            select(Outbox.event_type).where(Outbox.customer_id == world["customer1"].id)
        )
    ).scalars().all()
    assert "ORDER_CANCELLED" in outbox_events
    assert "REFUND_INITIATED" in outbox_events


async def test_cancel_idempotent_replay(authed, world) -> None:
    order = world["packed_order"]
    preview = (
        await authed.post(f"/api/orders/{order.id}/cancel/preview", json={})
    ).json()
    payload = {
        "confirmation_token": preview["confirmation_token"],
        "reason": "Duplicate request test",
        "idempotency_key": "same-key",
    }
    first = await authed.post(f"/api/orders/{order.id}/cancel", json=payload)
    assert first.status_code == 200
    second = await authed.post(f"/api/orders/{order.id}/cancel", json=payload)
    assert second.status_code == 200
    assert second.json()["idempotent_replay"] is True


async def test_cancel_rejects_stale_version(authed, world, db) -> None:
    order = world["packed_order"]
    preview = (
        await authed.post(f"/api/orders/{order.id}/cancel/preview", json={})
    ).json()
    order.version += 5
    await db.commit()
    response = await authed.post(
        f"/api/orders/{order.id}/cancel",
        json={"confirmation_token": preview["confirmation_token"]},
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "stale_confirmation"
    await db.refresh(order)
    assert order.status == "PACKED"


async def test_cannot_cancel_dispatched_order(authed, world) -> None:
    order = world["shipped_order"]
    preview = await authed.post(f"/api/orders/{order.id}/cancel/preview", json={})
    assert preview.status_code == 200
    assert preview.json()["eligible"] is False
    assert preview.json()["confirmation_token"] is None

    response = await authed.post(
        f"/api/orders/{order.id}/cancel",
        json={"confirmation_token": "not-a-real-token"},
    )
    assert response.status_code == 409


async def test_cancel_token_bound_to_customer(authed, world, db) -> None:
    order = world["packed_order"]
    preview = (
        await authed.post(f"/api/orders/{order.id}/cancel/preview", json={})
    ).json()
    # A token for another customer/order must not work.
    from app.core.security import create_cancellation_token

    forged = create_cancellation_token(str(world["customer2"].id), str(order.id), 1)
    response = await authed.post(
        f"/api/orders/{order.id}/cancel", json={"confirmation_token": forged}
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "confirmation_mismatch"

    wrong_order = create_cancellation_token(
        str(world["customer1"].id), str(uuid.uuid4()), 1
    )
    mismatch = await authed.post(
        f"/api/orders/{order.id}/cancel", json={"confirmation_token": wrong_order}
    )
    assert mismatch.status_code == 409


async def test_concurrent_second_cancellation_conflicts(authed, world) -> None:
    order = world["packed_order"]
    preview = (
        await authed.post(f"/api/orders/{order.id}/cancel/preview", json={})
    ).json()
    token = preview["confirmation_token"]
    first = await authed.post(
        f"/api/orders/{order.id}/cancel", json={"confirmation_token": token}
    )
    assert first.status_code == 200
    second = await authed.post(
        f"/api/orders/{order.id}/cancel", json={"confirmation_token": token}
    )
    # The version changed under the lock; a fresh preview is required.
    assert second.status_code == 409
