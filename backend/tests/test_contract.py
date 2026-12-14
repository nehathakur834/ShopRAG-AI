"""Contract tests: extended intents, documented response fields, admin document delete."""

from __future__ import annotations

import pytest

from app.chatbot.intent import detect
from app.models.enums import Intent
from conftest import make_policy_document


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("What did I order?", Intent.ORDER_DETAILS.value),
        ("Show me the order details for ORD-100001", Intent.ORDER_DETAILS.value),
        ("Why is my delivery delayed?", Intent.DELIVERY_DELAY.value),
        ("My order is late, what happened?", Intent.DELIVERY_DELAY.value),
        ("Am I eligible to return my order?", Intent.RETURN_ELIGIBILITY.value),
        ("Is my order eligible for exchange?", Intent.RETURN_ELIGIBILITY.value),
        ("What is the cancellation policy?", Intent.CANCELLATION_POLICY.value),
        ("What are your terms and conditions?", Intent.GENERAL_POLICY.value),
    ],
)
def test_extended_intents(text: str, expected: str) -> None:
    assert detect(text).intent == expected


def test_cancellation_policy_is_not_a_cancellation_request() -> None:
    assert detect("What is the cancellation policy?").intent == (
        Intent.CANCELLATION_POLICY.value
    )
    assert detect("Cancel my order").intent == Intent.CANCEL_ORDER.value


def test_general_return_policy_still_routes_to_policy() -> None:
    # Scenario 3 of the demo depends on this staying a policy question.
    assert detect("Can I return a product after five days?").intent == (
        Intent.RETURN_POLICY.value
    )


RESPONSE_FIELDS = (
    "message_id",
    "session_id",
    "intent",
    "answer",
    "response_type",
    "data",
    "sources",
    "suggested_questions",
    "timestamp",
)


async def test_chat_response_has_documented_fields(authed, world) -> None:
    response = await authed.post(
        "/api/chat/message", json={"message": "Where is my latest order?"}
    )
    payload = response.json()
    for key in RESPONSE_FIELDS:
        assert key in payload, key
    assert payload["response_type"] == "order_card"
    assert payload["data"]["order_number"] == "ORD-100002"
    assert payload["suggested_questions"]
    assert payload["timestamp"]


async def test_policy_response_type_and_sources(authed, world, db) -> None:
    await make_policy_document(
        db,
        filename="cancellation_policy.txt",
        text=(
            "Cancellation policy. Orders can be cancelled before dispatch. "
            "After dispatch a return may be requested instead."
        ),
    )
    response = await authed.post(
        "/api/chat/message", json={"message": "What is the cancellation policy?"}
    )
    payload = response.json()
    assert payload["intent"] == "CANCELLATION_POLICY"
    assert payload["response_type"] == "policy_answer"
    assert payload["sources"]
    assert payload["sources"][0]["document"] == "cancellation_policy.txt"


async def test_admin_can_delete_document(admin_client, world, db) -> None:
    document = await make_policy_document(db, filename="to_delete.txt")
    response = await admin_client.delete(f"/api/admin/documents/{document.id}")
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["deleted"] is True
    assert payload["document_id"] == str(document.id)

    listing = await admin_client.get("/api/admin/documents")
    assert listing.status_code == 200
    filenames = [item["filename"] for item in listing.json()["items"]]
    assert "to_delete.txt" not in filenames


async def test_guests_can_browse_policies(client, world, db) -> None:
    await make_policy_document(
        db,
        filename="public_returns.txt",
        text=(
            "Returns are accepted within seven days of delivery for unused items "
            "bought from the demo store."
        ),
    )
    listing = await client.get("/api/policies")
    assert listing.status_code == 200, listing.text
    filenames = [item["filename"] for item in listing.json()["items"]]
    assert "public_returns.txt" in filenames
    assert "stored_path" not in listing.json()["items"][0]

    search = await client.get(
        "/api/policies/search",
        params={"q": "returns accepted within seven days of delivery"},
    )
    assert search.status_code == 200, search.text
    payload = search.json()
    assert payload["answered_from_documents"] is True
    assert payload["passages"][0]["document"] == "public_returns.txt"


async def test_policy_search_rejects_blank_query(client) -> None:
    response = await client.get("/api/policies/search", params={"q": "ab"})
    assert response.status_code == 422


async def test_health_routes_are_removed_from_api(client) -> None:
    paths = ("/health", "/ready", "/api/health", "/api/ready", "/api/health/details")
    for path in paths:
        response = await client.get(path)
        assert response.status_code == 404, path

    schema = (await client.get("/openapi.json")).json()
    assert not set(paths).intersection(schema["paths"])


async def test_simulate_delivery_takes_order_id_from_path(admin_client, world) -> None:
    order = world["shipped_order"]
    response = await admin_client.post(
        f"/api/admin/orders/{order.id}/simulate-delivery",
        json={"status": "OUT_FOR_DELIVERY", "reason": "Demo path route"},
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["status"] == "applied"
    assert payload["order_number"] == "ORD-100003"
    assert payload["shipment_status"] == "OUT_FOR_DELIVERY"


async def test_simulate_delivery_rejects_mismatched_body_order_id(admin_client, world) -> None:
    order = world["shipped_order"]
    response = await admin_client.post(
        f"/api/admin/orders/{order.id}/simulate-delivery",
        json={
            "order_id": str(world["delivered_order"].id),
            "status": "OUT_FOR_DELIVERY",
        },
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "order_id_mismatch"


async def test_simulate_delivery_body_route_requires_order_id(admin_client, world) -> None:
    response = await admin_client.post(
        "/api/admin/simulate/delivery", json={"status": "IN_TRANSIT"}
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "order_id_required"
