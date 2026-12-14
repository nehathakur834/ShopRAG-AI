"""Chatbot tests: real DB answers, context, ambiguity, RAG citations, safe fallback."""

from __future__ import annotations

from sqlalchemy import select

from app.models import Order
from conftest import login, make_policy_document, make_product


async def _chat(client, message: str, session_id: str | None = None) -> dict:
    body = {"message": message}
    if session_id:
        body["session_id"] = session_id
    response = await client.post("/api/chat/message", json=body)
    assert response.status_code == 200, response.text
    return response.json()


async def test_order_status_answer_uses_database(authed, world) -> None:
    payload = await _chat(authed, "Where is my latest order?")
    assert payload["intent"] == "TRACK_SHIPMENT"
    assert "ORD-100002" in payload["answer"]
    assert "not been handed to a carrier" in payload["answer"]
    assert any(card["type"] == "order" for card in payload["cards"])

    tracked = await _chat(authed, "Where is order ORD-100003?")
    assert "SATRK100003" in tracked["answer"]
    assert any(card["type"] == "tracking" for card in tracked["cards"])


async def test_follow_up_uses_conversation_context(authed, world) -> None:
    first = await _chat(authed, "Where is my latest order?")
    follow_up = await _chat(authed, "When will it arrive?", first["session_id"])
    assert follow_up["intent"] == "DELIVERY_ESTIMATE"
    assert "ORD-100002" in follow_up["answer"]
    assert "ETA" in follow_up["answer"] or "estimate" in follow_up["answer"].lower()


async def test_latest_order_overrides_remembered_order(authed, world) -> None:
    first = await _chat(authed, "Where is order ORD-100003?")
    assert "ORD-100003" in first["answer"]

    latest = await _chat(
        authed, "Where is my latest order?", first["session_id"]
    )
    assert "ORD-100002" in latest["answer"]


async def test_chat_idempotency_replays_without_duplicate_turns(authed, world) -> None:
    body = {"message": "Where is my latest order?", "idempotency_key": "chat-retry-1"}
    first = await authed.post("/api/chat/message", json=body)
    replay = await authed.post("/api/chat/message", json=body)

    assert first.status_code == replay.status_code == 200
    assert replay.json()["message_id"] == first.json()["message_id"]
    history = await authed.get(
        "/api/chat/history", params={"session_id": first.json()["session_id"]}
    )
    assert history.status_code == 200
    assert len(history.json()["messages"]) == 2


async def test_chat_idempotency_key_reuse_with_different_message_conflicts(
    authed, world
) -> None:
    body = {"message": "Where is my latest order?", "idempotency_key": "chat-retry-2"}
    first = await authed.post("/api/chat/message", json=body)
    assert first.status_code == 200

    conflict = await authed.post(
        "/api/chat/message",
        json={"message": "What is my payment status?", "idempotency_key": "chat-retry-2"},
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "idempotency_key_reused"


async def test_chat_history(authed, world) -> None:
    await _chat(authed, "What is my payment status?")
    history = await authed.get("/api/chat/history")
    assert history.status_code == 200
    messages = history.json()["messages"]
    assert [m["role"] for m in messages] == ["user", "assistant"]
    assert messages[1]["intent"] == "PAYMENT_STATUS"


async def test_ambiguous_order_triggers_clarification_without_mutation(authed, world, db) -> None:
    preview = await _chat(authed, "Cancel my order")
    assert preview["intent"] == "CANCEL_ORDER"
    assert "more than one recent order" in preview["answer"]
    assert len(preview["cards"]) >= 2

    chosen = await _chat(authed, "1", preview["session_id"])
    assert "NOT cancelled" in chosen["answer"]
    assert any(card["type"] == "cancellation_preview" for card in chosen["cards"])

    packed = await db.get(Order, world["packed_order"].id)
    await db.refresh(packed)
    assert packed.status == "PACKED"

    ambiguous_yes = await _chat(authed, "yes", preview["session_id"])
    assert "have not cancelled" in ambiguous_yes["answer"].lower()
    await db.refresh(packed)
    assert packed.status == "PACKED"


async def test_personal_refund_status_differs_from_policy(authed, world, db) -> None:
    await make_policy_document(
        db,
        text=(
            "Refund policy: approved refunds reach the original payment method within 5 to 7 "
            "business days. Completion requires payment provider confirmation."
        ),
    )
    personal = await authed.post(
        "/api/chat/message",
        json={"message": "What is my refund status for ORD-100001?"},
    )
    assert personal.status_code == 200
    assert personal.json()["intent"] == "REFUND_STATUS"
    assert "No refund is recorded" in personal.json()["answer"]

    policy = await authed.post(
        "/api/chat/message", json={"message": "How long does a refund take?"}
    )
    assert policy.status_code == 200
    assert policy.json()["intent"] == "REFUND_POLICY"
    assert policy.json()["sources"], policy.json()


async def test_policy_answer_has_source_and_page(authed, world, db) -> None:
    await make_policy_document(
        db,
        filename="returns_policy.txt",
        text=(
            "Return policy. You may return unused items within 7 calendar days of delivery. "
            "Items marked non-returnable are excluded."
        ),
        page_number=2,
    )
    response = await authed.post(
        "/api/chat/message", json={"message": "Can I return an item after five days?"}
    )
    payload = response.json()
    assert payload["intent"] == "RETURN_POLICY"
    assert payload["sources"]
    source = payload["sources"][0]
    assert source["document"] == "returns_policy.txt"
    assert source["page"] == 2
    assert "returns_policy.txt" in payload["answer"]
    assert payload["llm_used"] is False


async def test_policy_question_without_documents_falls_back(authed, world) -> None:
    response = await authed.post(
        "/api/chat/message", json={"message": "What is the returns policy?"}
    )
    payload = response.json()
    assert payload["sources"] == []
    assert "could not find a relevant passage" in payload["answer"]
    assert any(action["type"] == "create_ticket" for action in payload["actions"])


async def test_product_search_uses_sql_filters(authed, world, db) -> None:
    await make_product(
        db, "Budget Canvas Sneakers", category="Shoes", price_minor=49900, available=5,
        size="9", suffix="010",
    )
    response = await authed.post(
        "/api/chat/message", json={"message": "Show products under ₹1000"}
    )
    payload = response.json()
    assert payload["intent"] == "PRODUCT_SEARCH"
    assert "Budget Canvas Sneakers" in payload["answer"]
    assert "Nova Wireless Earbuds" not in payload["answer"]
    product_cards = [c for c in payload["cards"] if c["type"] == "product"]
    assert product_cards
    assert product_cards[0]["data"]["price_minor"] <= 100000


async def test_unknown_question_falls_back_safely(authed, world) -> None:
    response = await authed.post(
        "/api/chat/message", json={"message": "What is the meaning of life?"}
    )
    payload = response.json()
    assert payload["intent"] == "UNKNOWN"
    assert "do not have enough information" in payload["answer"]
    assert any(action["type"] == "create_ticket" for action in payload["actions"])


async def test_unknown_order_number_does_not_leak(authed, world) -> None:
    response = await authed.post(
        "/api/chat/message", json={"message": "What is the status of ORD-999999?"}
    )
    payload = response.json()
    assert "could not find that order" in payload["answer"]
    assert "ORD-100001" not in payload["answer"]


async def test_chat_session_cannot_be_hijacked(authed, world) -> None:
    first = await _chat(authed, "What is my payment status?")
    await login(authed, "customer2@demo.test")
    response = await authed.post(
        "/api/chat/message",
        json={"message": "What is my payment status?", "session_id": first["session_id"]},
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "chat_session_not_found"
