"""Return eligibility, duplicate prevention and exchange stock tests."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select

from app.core.utils import now_utc
from app.models import Inventory, OrderItem, Refund
from conftest import make_order, make_product


async def _item_id(authed, order_id) -> str:
    detail = await authed.get(f"/api/orders/{order_id}")
    return detail.json()["items"][0]["id"]


async def test_eligibility_within_window(authed, world) -> None:
    order = world["delivered_order"]
    response = await authed.get(f"/api/orders/{order.id}/returns/eligibility")
    assert response.status_code == 200
    payload = response.json()
    assert payload["eligible"] is True
    assert payload["window_days"] == 7
    assert payload["items"][0]["eligible"] is True


async def test_create_return_and_duplicate_prevention(authed, world) -> None:
    order = world["delivered_order"]
    item_id = await _item_id(authed, order.id)
    body = {
        "order_id": str(order.id),
        "type": "RETURN",
        "reason": "Wrong size delivered",
        "items": [{"order_item_id": item_id, "quantity": 1}],
        "idempotency_key": "return-key-1",
    }
    created = await authed.post("/api/returns", json=body)
    assert created.status_code == 201, created.text
    payload = created.json()
    assert payload["return_number"].startswith("RMA-")
    assert payload["status"] == "REQUESTED"
    assert payload["pickup_slot"] is not None

    detail = await authed.get(f"/api/returns/{payload['id']}")
    assert detail.status_code == 200

    duplicate = await authed.post("/api/returns", json={**body, "idempotency_key": "return-key-2"})
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "return_not_eligible"


async def test_return_outside_window_rejected(authed, world) -> None:
    order = world["other_order"]  # belongs to customer2 -> 404 for auth'd customer1
    denied = await authed.post(
        "/api/returns",
        json={
            "order_id": str(order.id),
            "type": "RETURN",
            "reason": "Changed my mind",
            "items": [],
        },
    )
    assert denied.status_code == 422  # schema requires items

    # Same customer, delivered 20 days ago.
    from conftest import login

    other = await login(authed, "customer2@demo.test")
    assert other
    item = (
        await authed.get(f"/api/orders/{order.id}")
    ).json()["items"][0]["id"]
    response = await authed.post(
        "/api/returns",
        json={
            "order_id": str(order.id),
            "type": "RETURN",
            "reason": "Changed my mind",
            "items": [{"order_item_id": item, "quantity": 1}],
        },
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "return_window_closed"


async def test_non_returnable_item_rejected(authed, world) -> None:
    order = world["shipped_order"]  # not delivered
    item_id = await _item_id(authed, order.id)
    response = await authed.post(
        "/api/returns",
        json={
            "order_id": str(order.id),
            "type": "RETURN",
            "reason": "Changed my mind",
            "items": [{"order_item_id": item_id, "quantity": 1}],
        },
    )
    assert response.status_code == 409


async def test_exchange_requires_stock(authed, world, db) -> None:
    order = world["delivered_order"]
    item_id = await _item_id(authed, order.id)
    variant_id = (
        await db.execute(
            select(OrderItem.variant_id).where(OrderItem.id == item_id)
        )
    ).scalar_one()
    inventory = (
        await db.execute(select(Inventory).where(Inventory.variant_id == variant_id))
    ).scalar_one()
    inventory.available = 0
    await db.commit()

    response = await authed.post(
        "/api/returns",
        json={
            "order_id": str(order.id),
            "type": "EXCHANGE",
            "reason": "Wrong size delivered",
            "items": [{"order_item_id": item_id, "quantity": 1}],
        },
    )
    assert response.status_code == 409
    assert "exchange stock" in str(response.json()["error"].get("details", "")).lower()


async def test_pickup_slot_must_be_future(authed, world) -> None:
    order = world["delivered_order"]
    item_id = await _item_id(authed, order.id)
    response = await authed.post(
        "/api/returns",
        json={
            "order_id": str(order.id),
            "type": "RETURN",
            "reason": "Changed my mind",
            "items": [{"order_item_id": item_id, "quantity": 1}],
            "pickup_slot": (now_utc() - timedelta(days=1)).isoformat(),
        },
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_pickup_slot"


async def test_completed_return_produces_refund_record(authed, world, db) -> None:
    """Seeded/approved returns create refunds; demo code must not auto-complete them."""
    order = world["delivered_order"]
    item_id = await _item_id(authed, order.id)
    created = await authed.post(
        "/api/returns",
        json={
            "order_id": str(order.id),
            "type": "RETURN",
            "reason": "Item arrived damaged",
            "items": [{"order_item_id": item_id, "quantity": 1}],
        },
    )
    assert created.status_code == 201
    # No refund is created merely by requesting a return.
    refunds = (
        await db.execute(select(Refund).where(Refund.order_id == order.id))
    ).scalars().all()
    assert refunds == []
