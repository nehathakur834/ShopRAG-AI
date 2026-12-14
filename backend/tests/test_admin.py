"""Admin metrics, analytics, ticket responses and document listing."""

from __future__ import annotations

from sqlalchemy import select

from app.models import Notification, SupportTicket
from conftest import login


async def test_dashboard_metrics_match_database(admin_client, world) -> None:
    response = await admin_client.get("/api/admin/dashboard")
    assert response.status_code == 200
    metrics = response.json()["metrics"]
    assert metrics["total_orders"] == 5
    assert metrics["delivered_orders"] == 2
    assert metrics["shipped_orders"] == 2  # SHIPPED + OUT_FOR_DELIVERY buckets
    assert metrics["total_customers"] == 2
    assert metrics["total_products"] == 2
    assert metrics["pending_orders"] == 1  # PACKED
    assert metrics["revenue_minor"] > 0
    assert "recent_events" in response.json()


async def test_admin_orders_span_customers(admin_client, world) -> None:
    response = await admin_client.get("/api/admin/orders?page_size=10")
    assert response.status_code == 200
    emails = {row["customer_email"] for row in response.json()["items"]}
    assert emails == {"customer1@demo.test", "customer2@demo.test"}


async def test_analytics_records_chat_intents(admin_client, world, db) -> None:
    await admin_client.post("/api/chat/message", json={"message": "Where is my latest order?"})
    response = await admin_client.get("/api/admin/chatbot/analytics?window_days=7")
    assert response.status_code == 200
    payload = response.json()
    assert payload["total_queries"] >= 1
    assert any(row["intent"] == "TRACK_SHIPMENT" for row in payload["by_intent"])


async def test_ticket_create_and_admin_reply(authed, admin_client, world, db) -> None:
    created = await authed.post(
        "/api/support/tickets",
        json={
            "category": "PAYMENT_DISPUTE",
            "subject": "Two charges on my card",
            "message": "I see two charges for order ORD-100001.",
            "order_id": str(world["delivered_order"].id),
        },
    )
    assert created.status_code == 201, created.text
    ticket = created.json()
    assert ticket["ticket_number"].startswith("TKT-")
    assert ticket["status"] == "OPEN"

    customer_view = await authed.get("/api/support/tickets")
    assert customer_view.json()["meta"]["total"] == 1

    reply = await admin_client.post(
        f"/api/admin/tickets/{ticket['id']}/reply",
        json={"response": "We are checking with the payment provider.", "status": "RESOLVED"},
    )
    assert reply.status_code == 200
    assert reply.json()["status"] == "RESOLVED"

    stored = await db.get(SupportTicket, ticket["id"])
    await db.refresh(stored)
    assert stored.admin_response.startswith("We are checking")

    notifications = (
        await db.execute(
            select(Notification).where(Notification.event_type == "SUPPORT_TICKET_UPDATED")
        )
    ).scalars().all()
    assert notifications


async def test_ticket_rejects_other_customers_order(authed, world) -> None:
    response = await authed.post(
        "/api/support/tickets",
        json={
            "category": "ORDER_ISSUE",
            "subject": "Wrong order",
            "message": "This is not mine.",
            "order_id": str(world["other_order"].id),
        },
    )
    assert response.status_code == 404


async def test_admin_documents_listing(admin_client, world) -> None:
    response = await admin_client.get("/api/admin/documents")
    assert response.status_code == 200
    assert "items" in response.json()
    assert "index" in response.json()
