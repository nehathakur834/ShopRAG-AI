"""Rule-based intent detector and entity extraction tests (no database)."""

from __future__ import annotations

import pytest

from app.chatbot.intent import detect, extract_entities, is_no, is_yes
from app.models.enums import Intent


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Where is my latest order?", Intent.TRACK_SHIPMENT.value),
        ("Where is my package?", Intent.TRACK_SHIPMENT.value),
        ("What is my order status?", Intent.ORDER_STATUS.value),
        ("When will it arrive?", Intent.DELIVERY_ESTIMATE.value),
        ("What is my payment status?", Intent.PAYMENT_STATUS.value),
        ("Did my payment go through?", Intent.PAYMENT_STATUS.value),
        ("Cancel my order", Intent.CANCEL_ORDER.value),
        ("I want to return my order", Intent.RETURN_REQUEST.value),
        ("What is the return policy?", Intent.RETURN_POLICY.value),
        ("Can I return an item after five days?", Intent.RETURN_POLICY.value),
        ("What is my refund status?", Intent.REFUND_STATUS.value),
        ("I want a refund", Intent.REFUND_STATUS.value),
        ("How long does a refund take?", Intent.REFUND_POLICY.value),
        ("What is the refund policy?", Intent.REFUND_POLICY.value),
        ("Show products under ₹1000", Intent.PRODUCT_SEARCH.value),
        ("What is the price of the linen shirt?", Intent.PRODUCT_PRICE.value),
        ("Is the linen shirt in stock?", Intent.PRODUCT_AVAILABILITY.value),
        ("What is the shipping policy?", Intent.SHIPPING_POLICY.value),
        ("Tell me about the warranty", Intent.WARRANTY_POLICY.value),
        ("Can I talk to a human?", Intent.CREATE_SUPPORT_TICKET.value),
        ("Hello there", Intent.GREETING.value),
        ("What is the meaning of life?", Intent.UNKNOWN.value),
        ("status of ORD-100042", Intent.ORDER_STATUS.value),
    ],
)
def test_intent_detection(text: str, expected: str) -> None:
    result = detect(text)
    assert result.intent == expected, (text, result)
    assert 0.0 <= result.confidence <= 1.0


def test_personal_refund_status_is_not_policy() -> None:
    personal = detect("Where is my refund for order ORD-100001?")
    policy = detect("How long does a refund take?")
    assert personal.intent == Intent.REFUND_STATUS.value
    assert policy.intent == Intent.REFUND_POLICY.value


def test_return_request_vs_policy() -> None:
    assert detect("I want to return this").intent == Intent.RETURN_REQUEST.value
    assert detect("What is the return window?").intent == Intent.RETURN_POLICY.value
    assert detect("Can I return an item after five days?").intent == Intent.RETURN_POLICY.value


def test_order_number_entity_and_confidence_boost() -> None:
    result = detect("What is the status of ORD-100123?")
    assert result.entities["order_number"] == "ORD-100123"
    assert result.intent == Intent.ORDER_STATUS.value
    assert result.confidence >= 0.9


def test_price_and_product_entities() -> None:
    result = detect("Show me running shoes under ₹2,500 in size 9")
    assert result.intent == Intent.PRODUCT_SEARCH.value
    assert result.entities["max_price_minor"] == 250000
    assert result.entities["category"] == "Shoes"
    assert result.entities["size"] == "9"
    assert "running" in result.entities.get("product_query", "").lower()


def test_price_range_entity() -> None:
    entities = extract_entities("products between 500 and 1500")
    assert entities["min_price_minor"] == 50000
    assert entities["max_price_minor"] == 150000


def test_color_entity_and_quoted_product() -> None:
    entities = extract_entities('Is the "Nova Wireless Earbuds" available in black?')
    assert entities["color"] == "black"
    assert entities["product_query"] == "Nova Wireless Earbuds"


def test_yes_no_helpers() -> None:
    assert is_yes("yes")
    assert is_yes("Confirm")
    assert not is_yes("yes, cancel my order please")
    assert is_no("no")
    assert not is_no("no idea what happened with the refund")


def test_blank_message_is_unknown() -> None:
    result = detect("   ")
    assert result.intent == Intent.UNKNOWN.value
    assert result.confidence == 0.0
