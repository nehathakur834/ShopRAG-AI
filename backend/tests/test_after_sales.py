"""Admin after-sales lifecycle and scheduled cleanup tests."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select

from app.core.utils import now_utc
from app.models import (
    AuthSession,
    IdempotencyKey,
    Notification,
    OtpChallenge,
    Payment,
    Refund,
    WsTicket,
)
from app.services import maintenance


async def _request_return(authed, world) -> dict:
    order = world["delivered_order"]
    eligibility = await authed.get(f"/api/orders/{order.id}/returns/eligibility")
    assert eligibility.status_code == 200, eligibility.text
    items = eligibility.json()["items"]
    eligible = next(item for item in items if item["eligible"])
    response = await authed.post(
        "/api/returns",
        json={
            "order_id": str(order.id),
            "type": "RETURN",
            "reason": "Wrong size delivered",
            "items": [{"order_item_id": eligible["order_item_id"], "quantity": 1}],
            "idempotency_key": "return-approve-1",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


async def test_admin_approves_return_then_completes_refund(
    authed, admin_client, world, db
) -> None:
    created = await _request_return(authed, world)
    assert created["status"] == "REQUESTED"

    listing = await admin_client.get("/api/admin/returns?status=REQUESTED")
    assert listing.status_code == 200, listing.text
    row = next(item for item in listing.json()["items"] if item["id"] == created["id"])
    assert row["reviewable"] is True
    assert row["order_number"] == "ORD-100001"

    approved = await admin_client.post(
        f"/api/admin/returns/{created['id']}/approve",
        json={"note": "Item unused, approved by demo admin."},
    )
    assert approved.status_code == 200, approved.text
    payload = approved.json()
    assert payload["status"] == "APPROVED"
    assert payload["refund"] is not None
    refund = payload["refund"]
    assert refund["status"] == "REQUESTED"
    assert refund["amount_minor"] == world["shirt"].price_minor

    # Replaying the approval must never create a second refund.
    replay = await admin_client.post(f"/api/admin/returns/{created['id']}/approve", json={})
    assert replay.status_code == 200
    stored = (await db.execute(select(Refund))).scalars().all()
    assert len(stored) == 1

    events = {
        row.event_type
        for row in (await db.execute(select(Notification))).scalars().all()
    }
    assert {"RETURN_APPROVED", "REFUND_INITIATED"} <= events

    completed = await admin_client.post(
        f"/api/admin/refunds/{refund['id']}/complete",
        json={"reference": "RF-DEMO-0001"},
    )
    assert completed.status_code == 200, completed.text
    done = completed.json()
    assert done["status"] == "COMPLETED"
    assert done["reference"] == "RF-DEMO-0001"
    assert done["already_completed"] is False
    assert done["completed_at"] is not None

    payment = (
        await db.execute(select(Payment).where(Payment.order_id == world["delivered_order"].id))
    ).scalar_one()
    await db.refresh(payment)
    assert payment.status == "REFUNDED"

    again = await admin_client.post(
        f"/api/admin/refunds/{refund['id']}/complete", json={"reference": "RF-DEMO-0002"}
    )
    assert again.status_code == 200
    assert again.json()["already_completed"] is True
    assert again.json()["reference"] == "RF-DEMO-0001"

    events = {
        row.event_type
        for row in (await db.execute(select(Notification))).scalars().all()
    }
    assert "REFUND_COMPLETED" in events

    customer_view = await authed.get(f"/api/orders/{world['delivered_order'].id}/refund")
    assert customer_view.status_code == 200
    assert customer_view.json()["refunds"][0]["status"] == "COMPLETED"

    chat = await authed.post(
        "/api/chat/message",
        json={"message": "What is my refund status for ORD-100001?"},
    )
    assert chat.status_code == 200
    assert "COMPLETED" in chat.json()["answer"]


async def test_refund_reference_conflict_is_rejected(
    authed, admin_client, world, db
) -> None:
    created = await _request_return(authed, world)
    approved = await admin_client.post(
        f"/api/admin/returns/{created['id']}/approve", json={}
    )
    first = approved.json()["refund"]
    completed = await admin_client.post(
        f"/api/admin/refunds/{first['id']}/complete", json={"reference": "RF-UNIQUE-1"}
    )
    assert completed.status_code == 200

    payment = (
        await db.execute(
            select(Payment).where(Payment.order_id == world["delivered_order"].id)
        )
    ).scalar_one()
    other = Refund(
        refund_number="RFD-999999",
        order_id=world["delivered_order"].id,
        payment_id=payment.id,
        customer_id=world["customer1"].id,
        amount_minor=100,
        currency="INR",
        status="REQUESTED",
        estimated_business_days=7,
        initiated_at=now_utc(),
    )
    db.add(other)
    await db.commit()

    conflict = await admin_client.post(
        f"/api/admin/refunds/{other.id}/complete", json={"reference": "RF-UNIQUE-1"}
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "refund_reference_conflict"


async def test_customer_cannot_manage_after_sales(authed, world, db) -> None:
    created = await _request_return(authed, world)
    response = await authed.post(
        f"/api/admin/returns/{created['id']}/approve", json={}
    )
    assert response.status_code == 403


async def test_cleanup_removes_expired_auth_rows(db, world) -> None:
    past = now_utc() - timedelta(hours=1)
    session = AuthSession(
        customer_id=world["customer1"].id,
        jti="expired-session-jti",
        expires_at=past,
    )
    db.add(session)
    await db.flush()
    db.add_all(
        [
            OtpChallenge(
                customer_id=world["customer1"].id,
                code_hash="x" * 64,
                expires_at=past,
            ),
            WsTicket(
                customer_id=world["customer1"].id,
                session_id=session.id,
                jti="expired-ticket-jti",
                expires_at=past,
            ),
            IdempotencyKey(
                actor_id=world["customer1"].id,
                operation="demo",
                key="expired-key",
                request_hash="y" * 64,
                response_status=201,
                response_body={},
                expires_at=past,
            ),
        ]
    )
    await db.commit()

    counts = await maintenance.cleanup_expired()
    assert counts["auth_sessions"] >= 1
    assert counts["otp_challenges"] >= 1
    assert counts["ws_tickets"] >= 1
    assert counts["idempotency_keys"] >= 1

    assert await db.scalar(select(OtpChallenge).where(OtpChallenge.expires_at < past)) is None
