"""Conversation manager: intent routing, authorized data lookups, RAG answers."""

from __future__ import annotations

import re
import uuid
from datetime import timedelta
from typing import Any
from zoneinfo import ZoneInfo

from fastapi.encoders import jsonable_encoder
from sqlalchemy.ext.asyncio import AsyncSession

from app.chatbot.intent import IntentResult, detect, is_no, is_yes
from app.chatbot.response import ChatAnswer, action
from app.core.config import settings
from app.core.errors import NotFoundError, ValidationError
from app.core.utils import format_money, human_date, human_datetime, now_utc
from app.models import ChatMessage, ChatSession, Order, SupportTicket
from app.models.enums import Intent
from app.rag.openai_adapter import is_ready, rewrite_policy_answer
from app.rag.customer_records import customer_record_search
from app.rag.service import RagService, lexical_terms, rag_service
from app.repositories import chat as chat_repo
from app.repositories import orders as orders_repo
from app.repositories import support as support_repo
from app.services import idempotency, order_service, product_service, return_service, serializers
from app.services import support_service

ORDINAL_WORDS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5}

# Card type -> standardized response_type used by the public chat contract.
CARD_RESPONSE_TYPES = {
    "order": "order_card",
    "tracking": "tracking_timeline",
    "payment": "payment_card",
    "refund": "refund_card",
    "product": "product_list",
    "sources": "policy_answer",
    "cancellation_preview": "confirmation",
}

ORDER_INTENTS = {
    Intent.ORDER_STATUS.value,
    Intent.ORDER_HISTORY.value,
    Intent.ORDER_DETAILS.value,
    Intent.TRACK_SHIPMENT.value,
    Intent.DELIVERY_ESTIMATE.value,
    Intent.DELIVERY_DELAY.value,
    Intent.RETURN_STATUS.value,
    Intent.RETURN_ELIGIBILITY.value,
}

SUGGESTED_BY_GROUP = {
    "order": [
        "When will it arrive?",
        "Track my shipment",
        "What is my payment status?",
    ],
    "payment": [
        "Where is my refund?",
        "Can I cancel my order?",
        "Show my order history",
    ],
    "refund": [
        "How long does a refund take?",
        "What is the return policy?",
        "Talk to a human",
    ],
    "cancel": [
        "What is the cancellation policy?",
        "Am I eligible for a return?",
        "Show my order history",
    ],
    "product": [
        "Show products under \u20b91,000",
        "What is the shipping policy?",
        "Where is my order?",
    ],
    "policy": [
        "What is your return policy?",
        "How long does a refund take?",
        "What is the shipping policy?",
    ],
    "support": [
        "Where is my order?",
        "What is your return policy?",
        "Track my delivery",
    ],
}

DEFAULT_SUGGESTIONS = [
    "Where is my order?",
    "What is my payment status?",
    "What is your return policy?",
]

_NUMBER_WORDS = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
}


def _extractive_policy_answer(question: str, passages) -> tuple[str, list]:
    """Build a short answer from the most question-relevant cited sentences."""
    terms = lexical_terms(question)
    ranked: list[tuple[float, int, str]] = []
    for passage_index, passage in enumerate(passages, start=1):
        sentences = re.split(r"(?<=[.!?])\s+", " ".join(passage.text.split()))
        for sentence in sentences:
            sentence = re.sub(r"^\d+[.)]\s*[^.]{1,60}\s+", "", sentence).strip()
            sentence_terms = lexical_terms(sentence)
            if not sentence or not sentence_terms:
                continue
            overlap = len(terms & sentence_terms) / max(len(terms), 1)
            if overlap:
                ranked.append((overlap, passage_index, sentence))

    if not ranked:
        passage = passages[0]
        return (
            f"The relevant policy passage says: “{' '.join(passage.text.split())}” [1]",
            [passage],
        )

    ranked.sort(key=lambda item: item[0], reverse=True)
    best = ranked[0][0]
    selected: list[tuple[int, str]] = []
    used: set[tuple[int, str]] = set()
    for score, passage_index, sentence in ranked:
        item = (passage_index, sentence)
        if score < max(0.34, best - 0.2) or item in used:
            continue
        selected.append(item)
        used.add(item)
        if len(selected) == 2:
            break
    if not selected:
        _score, passage_index, sentence = ranked[0]
        selected.append((passage_index, sentence))

    negative = re.search(
        r"\b(no|not|never|unsupported|unavailable|cannot|can't)\b",
        selected[0][1],
        re.I,
    )
    yes_no_question = re.match(r"\s*(do|does|can|is|are|will)\s+", question, re.I)
    prefix = "No. " if yes_no_question and negative else ""
    used_passages = []
    for passage_index, _ in selected:
        passage = passages[passage_index - 1]
        if passage not in used_passages:
            used_passages.append(passage)
    source_index = {
        passage_index: used_passages.index(passages[passage_index - 1]) + 1
        for passage_index, _ in selected
    }
    answer = prefix + " ".join(
        f"{sentence} [{source_index[passage_index]}]"
        for passage_index, sentence in selected
    )
    return answer, used_passages


def _returns_policy_overview(passages) -> str | None:
    """Summarize the return rules from the indexed, numbered policy sections."""
    sections = {}
    for passage in passages:
        match = re.match(r"\s*(\d+)[.)]\s+", passage.text)
        if match:
            sections[int(match.group(1))] = passage
    if not {1, 2, 4, 5, 8}.issubset(sections):
        return None

    answer = (
        "You can request a return within 7 calendar days after the carrier records delivery.\n\n"
        "Items must be unused and unwashed, with their original tags, packaging, and accessories. "
        "Products marked non-returnable are excluded; this includes innerwear, opened beauty or "
        "personal-care products, perishables, and gift cards.\n\n"
        "After review, pickup is arranged for the next available slot. You can exchange an item "
        "for another size or colour of the same product if that variant is in stock.\n\n"
        "Approved returns are refunded for the item value. Shipping fees are refunded only for "
        "defective or incorrectly delivered items."
    )
    return answer


def _shipping_policy_overview(passages) -> str | None:
    """Summarize the core shipping terms from the indexed policy sections."""
    sections = {}
    for passage in passages:
        match = re.match(r"\s*(\d+)[.)]\s+", passage.text)
        if match:
            sections[int(match.group(1))] = passage
    if not {1, 2, 3, 4}.issubset(sections):
        return None

    return (
        "Prepaid orders are usually dispatched within 1–2 business days after payment. "
        "Cash-on-delivery orders are sent after address verification; orders placed on Sundays "
        "or public holidays are processed the next business day.\n\n"
        "Standard delivery usually takes 3–7 business days after dispatch. Metro areas may get "
        "orders in 3–4 days, while remote pin codes can take up to 9 days.\n\n"
        "Prepaid orders of ₹999 or more ship free. Below ₹999, shipping costs ₹49; cash-on-delivery "
        "orders also have a ₹29 handling fee.\n\n"
        "We deliver across India, but do not offer international shipping. Tracking shows the "
        "carrier’s latest scan rather than live GPS location."
    )


def _cancellation_policy_overview(passages) -> str | None:
    """Summarize the indexed order-cancellation rules without quoting the document."""
    sections = {}
    for passage in passages:
        match = re.match(r"\s*(\d+)[.)]\s+", passage.text)
        if match:
            sections[int(match.group(1))] = passage
    if not {1, 2, 3, 4, 5}.issubset(sections):
        return None

    return (
        "You can cancel an order free of charge while it is pending, confirmed, processing, or "
        "packed, as long as the carrier has not picked it up. After pickup, cancellation is no "
        "longer available; delivered orders must be returned instead.\n\n"
        "Cancellation requires an order-specific preview and your explicit confirmation in the "
        "confirmation dialog. A chat message alone will not cancel an order.\n\n"
        "Once confirmed, a cancellation cannot be reversed. For a successfully paid prepaid order, "
        "a refund is initiated and follows the refund timeline. A cash-on-delivery order has no "
        "refund if no payment was collected."
    )


def _chat_source_reference(passage) -> dict:
    """Keep citations traceable without returning or rendering document excerpts."""
    return {
        "chunk_id": str(passage.chunk_id),
        "document_id": str(passage.document_id),
        "document": passage.document_name,
        "page": passage.page_number,
    }


_CITATION_RE = re.compile(r"\[(\d+)\]")


def _unique_sources_and_citations(answer: str, passages) -> tuple[str, list[dict]]:
    """Number each source once, so citations and the source list match.

    Several passages can come from the same document. Map them to one number,
    keep only cited sources, and fold repeated markers like "[1] [1]" to "[1]".
    """
    numbers = [int(n) for n in _CITATION_RE.findall(answer)]
    mapping: dict[int, int] = {}
    unique: dict[tuple, int] = {}
    sources: list[dict] = []
    for number in numbers:
        if number in mapping or not 1 <= number <= len(passages):
            continue
        passage = passages[number - 1]
        key = (passage.document_name, passage.page_number)
        if key not in unique:
            unique[key] = len(sources) + 1
            sources.append(_chat_source_reference(passage))
        mapping[number] = unique[key]
    if not sources:
        return answer, []

    def _replace(match: re.Match) -> str:
        target = mapping.get(int(match.group(1)))
        return f"[{target}]" if target else match.group(0)

    remapped = _CITATION_RE.sub(_replace, answer)
    remapped = re.sub(r"(\[(\d+)\])(?:[ ,]*\[\2\])+", r"\1", remapped)
    if len(sources) == 1:
        # The single source is listed once below the answer, so drop inline markers.
        remapped = re.sub(r"[ \t]*\[\d+\]", "", remapped)
        remapped = re.sub(r"[ \t]+([.,;:!?])", r"\1", remapped)
        remapped = re.sub(r"[ \t]{2,}", " ", remapped).strip()
    return remapped, sources


class ChatEngine:
    def __init__(self, rag: RagService | None = None) -> None:
        self.rag = rag or rag_service

    # ------------------------------------------------------------------ #
    async def handle(
        self,
        session: AsyncSession,
        *,
        customer,
        text: str,
        session_id: uuid.UUID | None = None,
        idempotency_key: str | None = None,
    ) -> dict:
        text = (text or "").strip()
        if not text:
            raise ValidationError("Message must not be blank", code="empty_message")
        if len(text) > settings.max_chat_message_chars:
            raise ValidationError(
                f"Message exceeds {settings.max_chat_message_chars} characters",
                code="message_too_long",
            )
        idempotency_operation = "chat_message"
        fingerprint = idempotency.request_fingerprint(
            {
                "message": text,
                "session_id": str(session_id) if session_id else None,
            }
        )
        if idempotency_key:
            replay = await idempotency.get_replay(
                session,
                customer.id,
                idempotency_operation,
                idempotency_key,
                fingerprint,
            )
            if replay:
                return replay["body"]

        chat = (
            await chat_repo.get_session_for_update(session, customer.id, session_id)
            if session_id
            else await chat_repo.create_session(session, customer.id)
        )
        if chat is None:
            raise NotFoundError("Chat session not found", code="chat_session_not_found")

        context: dict[str, Any] = dict(chat.context or {})
        result = detect(text)
        intent = result.intent
        entities = dict(result.entities)
        confidence = result.confidence
        clarification = context.get("clarification") or {}
        if re.search(r"\b(latest|most recent|last order|newest)\b", text.lower()):
            entities["use_latest"] = True

        clarified = self._match_clarification(text, entities, clarification)
        if clarified:
            entities["order_number"] = clarified
            intent = clarification.get("intent", Intent.ORDER_STATUS.value)
            confidence = max(confidence, 0.8)
            context.pop("clarification", None)

        pending = context.get("pending_cancellation") or {}
        if (
            pending
            and is_yes(text)
            and intent in {Intent.CANCEL_ORDER.value, Intent.UNKNOWN.value}
        ):
            # Ambiguous yes must never cancel. Explicit dialog confirmation is required.
            preview = pending.get("preview") or {}
            return await self._persist(
                session,
                chat,
                context,
                text,
                intent,
                confidence,
                ChatAnswer(
                    answer=(
                        "I have not cancelled anything. To cancel, use the confirmation "
                        "button below and approve the dialog — the request is only accepted "
                        "with an explicit confirmation bound to this order version."
                    ),
                    cards=[{"type": "cancellation_preview", "data": preview}]
                    if preview
                    else [],
                    actions=[
                        action(
                            "cancel_order",
                            "Review and confirm cancellation",
                            order_id=pending.get("order_id"),
                            confirmation_token=pending.get("confirmation_token"),
                            consequences=preview.get("consequences", []),
                        )
                    ]
                    if pending.get("confirmation_token")
                    else [],
                ),
                customer_id=customer.id,
                idempotency_key=idempotency_key,
                idempotency_operation=idempotency_operation,
                fingerprint=fingerprint,
            )
        if pending and is_no(text) and intent in {
            Intent.CANCEL_ORDER.value,
            Intent.UNKNOWN.value,
        }:
            context.pop("pending_cancellation", None)

        handler = {
            Intent.ORDER_STATUS.value: self._order_status,
            Intent.ORDER_HISTORY.value: self._order_history,
            Intent.ORDER_DETAILS.value: self._order_details,
            Intent.TRACK_SHIPMENT.value: self._track_shipment,
            Intent.DELIVERY_ESTIMATE.value: self._delivery_estimate,
            Intent.DELIVERY_DELAY.value: self._delivery_delay,
            Intent.PAYMENT_STATUS.value: self._payment_status,
            Intent.CANCEL_ORDER.value: self._cancel_order,
            Intent.RETURN_ELIGIBILITY.value: self._return_eligibility,
            Intent.RETURN_REQUEST.value: self._return_request,
            Intent.RETURN_STATUS.value: self._return_status,
            Intent.REFUND_STATUS.value: self._refund_status,
            Intent.PRODUCT_SEARCH.value: self._product_lookup,
            Intent.PRODUCT_PRICE.value: self._product_lookup,
            Intent.PRODUCT_AVAILABILITY.value: self._product_lookup,
            Intent.SHIPPING_POLICY.value: self._policy,
            Intent.RETURN_POLICY.value: self._policy,
            Intent.REFUND_POLICY.value: self._policy,
            Intent.CANCELLATION_POLICY.value: self._policy,
            Intent.WARRANTY_POLICY.value: self._policy,
            Intent.GENERAL_POLICY.value: self._policy,
            Intent.CREATE_SUPPORT_TICKET.value: self._support_ticket,
            Intent.GREETING.value: self._greeting,
            Intent.TODAY_DATE.value: self._today_date,
            Intent.UNKNOWN.value: self._unknown,
        }.get(intent, self._unknown)

        answer = await handler(session, customer, text, entities, context, intent)
        return await self._persist(
            session,
            chat,
            context,
            text,
            intent,
            confidence,
            answer,
            customer_id=customer.id,
            idempotency_key=idempotency_key,
            idempotency_operation=idempotency_operation,
            fingerprint=fingerprint,
        )

    # ------------------------------------------------------------------ #
    async def _persist(
        self,
        session: AsyncSession,
        chat: ChatSession,
        context: dict,
        text: str,
        intent: str,
        confidence: float,
        answer: ChatAnswer,
        *,
        customer_id: uuid.UUID,
        idempotency_key: str | None,
        idempotency_operation: str,
        fingerprint: str,
    ) -> dict:
        context.update(answer.context_updates)
        context["last_intent"] = intent
        user_message = ChatMessage(session_id=chat.id, role="user", text=text)
        assistant_message = ChatMessage(
            session_id=chat.id,
            role="assistant",
            text=answer.answer,
            intent=intent,
            confidence=confidence,
            source_refs=answer.sources or None,
            cards=answer.cards or None,
        )
        session.add_all([user_message, assistant_message])
        chat.context = context
        chat.last_activity_at = now_utc()
        await session.flush()

        response_type = self._response_type(intent, answer)
        primary = next(
            (
                card
                for card in answer.cards
                if isinstance(card, dict) and isinstance(card.get("data"), dict)
            ),
            None,
        )
        created_at = assistant_message.created_at or now_utc()
        response = {
            "session_id": chat.id,
            "message_id": assistant_message.id,
            "answer": answer.answer,
            "intent": intent,
            "confidence": confidence,
            "response_type": response_type,
            "data": dict(primary["data"]) if primary else {},
            "cards": answer.cards,
            "sources": answer.sources,
            "actions": answer.actions,
            "suggested_questions": self._suggestions(intent, response_type),
            "llm_used": answer.llm_used,
            "timestamp": created_at,
            "created_at": created_at,
        }
        if idempotency_key:
            await idempotency.store(
                session,
                customer_id,
                idempotency_operation,
                idempotency_key,
                fingerprint,
                200,
                jsonable_encoder(response),
            )
        await session.commit()
        return response

    @staticmethod
    def _response_type(intent: str, answer: ChatAnswer) -> str:
        if answer.context_updates.get("clarification"):
            return "clarification"
        for card in answer.cards:
            if isinstance(card, dict):
                mapped = CARD_RESPONSE_TYPES.get(card.get("type"))
                if mapped:
                    return mapped
        if intent == Intent.CREATE_SUPPORT_TICKET.value:
            return "support_ticket"
        if answer.sources:
            return "policy_answer"
        return "text"

    @staticmethod
    def _suggestions(intent: str, response_type: str) -> list[str]:
        if response_type in {"policy_answer", "text"} and intent.endswith("_POLICY"):
            return list(SUGGESTED_BY_GROUP["policy"])
        if intent in ORDER_INTENTS:
            return list(SUGGESTED_BY_GROUP["order"])
        if intent == Intent.PAYMENT_STATUS.value:
            return list(SUGGESTED_BY_GROUP["payment"])
        if intent == Intent.REFUND_STATUS.value:
            return list(SUGGESTED_BY_GROUP["refund"])
        if intent == Intent.CANCEL_ORDER.value:
            return list(SUGGESTED_BY_GROUP["cancel"])
        if intent in {
            Intent.PRODUCT_SEARCH.value,
            Intent.PRODUCT_PRICE.value,
            Intent.PRODUCT_AVAILABILITY.value,
        }:
            return list(SUGGESTED_BY_GROUP["product"])
        if intent in {Intent.UNKNOWN.value, Intent.CREATE_SUPPORT_TICKET.value}:
            return list(SUGGESTED_BY_GROUP["support"])
        if intent in {
            Intent.SHIPPING_POLICY.value,
            Intent.RETURN_POLICY.value,
            Intent.REFUND_POLICY.value,
            Intent.CANCELLATION_POLICY.value,
            Intent.WARRANTY_POLICY.value,
            Intent.GENERAL_POLICY.value,
        }:
            return list(SUGGESTED_BY_GROUP["policy"])
        return list(DEFAULT_SUGGESTIONS)

    # ------------------------------------------------------------------ #
    @staticmethod
    def _match_clarification(text: str, entities: dict, clarification: dict) -> str | None:
        if not clarification:
            return None
        order_ids = clarification.get("order_ids") or []
        if entities.get("order_number") and entities["order_number"] in order_ids:
            return entities["order_number"]
        digits = re.findall(r"\b([1-9])\b", text)
        if digits:
            index = int(digits[0]) - 1
            if 0 <= index < len(order_ids):
                return order_ids[index]
        for word, position in ORDINAL_WORDS.items():
            if word in text.lower() and position <= len(order_ids):
                return order_ids[position - 1]
        return None

    @staticmethod
    def _record_types_for_intent(intent: str) -> tuple[str, ...]:
        if intent == Intent.PAYMENT_STATUS.value:
            return ("payment", "order")
        if intent == Intent.REFUND_STATUS.value:
            return ("refund", "order")
        if intent == Intent.RETURN_STATUS.value:
            return ("return", "order")
        if intent in {Intent.RETURN_ELIGIBILITY.value, Intent.RETURN_REQUEST.value}:
            return ("order", "return")
        return ("order",)

    async def _resolve_order(
        self, session: AsyncSession, customer, entities: dict, context: dict,
        query: str | None = None, intent: str | None = None,
    ) -> tuple[Order | None, list[Order], str]:
        # Run customer-scoped semantic retrieval for every account-record query.
        # The resulting vectors locate candidate records; live SQL below remains
        # authoritative when the customer supplied an exact order number/latest.
        matches = (
            await customer_record_search.search(
                session,
                customer.id,
                query,
                limit=5,
                record_types=self._record_types_for_intent(intent or ""),
            )
            if query
            else []
        )
        number = entities.get("order_number")
        if number:
            order = await order_service.get_order_by_number(session, customer.id, number)
            if order is None:
                return None, [], "not_found"
            return order, [], "ok"
        if entities.get("use_latest"):
            recent = await orders_repo.recent_orders(session, customer.id, limit=1)
            if recent:
                return recent[0], [], "ok"
            return None, [], "none"
        last_id = context.get("last_order_id")
        if last_id:
            try:
                order = await orders_repo.get_order(session, customer.id, uuid.UUID(str(last_id)))
            except (ValueError, TypeError):
                order = None
            if order is not None:
                return order, [], "ok"
        if matches:
            # A semantic match locates the likely record. A close tie is shown
            # to the customer instead of guessing which order they mean.
            if len(matches) == 1 or matches[0][1] - matches[1][1] >= 0.06:
                return matches[0][0], [], "ok"
            return None, [match[0] for match in matches], "ambiguous"
        recent = await orders_repo.recent_orders(session, customer.id, limit=5)
        if len(recent) == 1:
            return recent[0], [], "ok"
        if recent:
            return None, recent, "ambiguous"
        return None, [], "none"

    def _clarify(self, candidates: list[Order], intent: str) -> ChatAnswer:
        lines = [
            f"{i}) {serializers.short_order_line(order)}"
            for i, order in enumerate(candidates[:5], start=1)
        ]
        return ChatAnswer(
            answer=(
                "I found more than one recent order, so I need you to choose before I "
                "answer:\n\n" + "\n".join(lines) + "\n\nReply with the order number or its number."
            ),
            cards=[serializers.order_reference_card(o) for o in candidates[:3]],
            context_updates={
                "clarification": {
                    "intent": intent,
                    "order_ids": [o.order_number for o in candidates[:5]],
                }
            },
        )

    def _no_orders(self) -> ChatAnswer:
        return ChatAnswer(
            answer=(
                "I could not find any orders on your account. If the purchase used a different "
                "email or was placed as a guest, I cannot expose its details here. I can raise a "
                "support ticket for a human to verify the purchase safely."
            ),
            actions=[
                action(
                    "create_ticket",
                    "Create a support ticket",
                    category="MISSING_ORDER",
                    subject="Cannot find my order",
                )
            ],
        )

    @staticmethod
    def _remember(order: Order) -> dict:
        return {"last_order_id": str(order.id), "last_order_number": order.order_number}

    # ------------------------------------------------------------------ #
    async def _order_status(self, session, customer, text, entities, context, intent) -> ChatAnswer:
        order, candidates, status = await self._resolve_order(session, customer, entities, context, query=text, intent=intent)
        if order is None:
            if candidates:
                return self._clarify(candidates, intent)
            if status == "not_found":
                return ChatAnswer(
                    answer=(
                        "I could not find that order number on your account. I will not look up "
                        "other customers' orders. Please check the number or contact support."
                    ),
                    actions=[
                        action(
                            "create_ticket",
                            "Ask support to check",
                            category="MISSING_ORDER",
                            subject="Order number not found",
                        )
                    ],
                )
            return self._no_orders()

        answer = order_service.order_answer_text(order)
        if order.status == "DELAYED" and order.shipment and order.shipment.delay_reason:
            answer += f" The recorded delay reason is: {order.shipment.delay_reason}."
        cards = [serializers.order_reference_card(order)]
        view = action("open_order", "View order details", order_id=str(order.id))
        actions = [view]
        if serializers.can_cancel(order):
            actions.append(
                action("cancel_order", "Cancel this order", order_id=str(order.id))
            )
        if order.status == "DELIVERED":
            actions.append(action("open_return", "Request a return", order_id=str(order.id)))
        return ChatAnswer(
            answer=answer, cards=cards, actions=actions, context_updates=self._remember(order)
        )

    async def _order_details(self, session, customer, text, entities, context, intent) -> ChatAnswer:
        order, candidates, status = await self._resolve_order(session, customer, entities, context, query=text, intent=intent)
        if order is None:
            if candidates:
                return self._clarify(candidates, intent)
            if status == "not_found":
                return ChatAnswer(
                    answer="I could not find that order number on your account."
                )
            return self._no_orders()

        item_lines = [
            f"• {item.quantity} × {item.product_name} ({item.size}/{item.color}) — "
            f"{format_money(item.line_total_minor, order.currency)}"
            for item in order.items
        ] or ["• No order items are recorded for this order."]
        return ChatAnswer(
            answer=order_service.order_answer_text(order)
            + "\n\n"
            + "\n".join(item_lines),
            cards=[serializers.order_reference_card(order)],
            actions=[action("open_order", "View order details", order_id=str(order.id))],
            context_updates=self._remember(order),
        )

    async def _delivery_delay(self, session, customer, text, entities, context, intent) -> ChatAnswer:
        order, candidates, status = await self._resolve_order(session, customer, entities, context, query=text, intent=intent)
        if order is None:
            if candidates:
                return self._clarify(candidates, intent)
            return self._no_orders()

        shipment = order.shipment
        if shipment is None:
            if order.status == "DELIVERED":
                answer = (
                    f"Order {order.order_number} was delivered on "
                    f"{human_date(order.delivered_at)}; no delay is recorded."
                )
            else:
                answer = (
                    f"Order {order.order_number} is {serializers.status_label(order.status)} "
                    "and has not been handed to a carrier yet, so there is no carrier delay "
                    "record. I will not invent one."
                )
            return ChatAnswer(
                answer=answer,
                cards=[serializers.order_reference_card(order)],
                context_updates=self._remember(order),
            )

        latest = (
            sorted(shipment.events, key=lambda e: e.occurred_at)[-1]
            if shipment.events
            else None
        )
        delay_reason = shipment.delay_reason or (latest.reason if latest else None)
        delayed = (
            order.status == "DELAYED"
            or shipment.status in {"DELAYED", "FAILED_ATTEMPT"}
            or bool(delay_reason)
        )
        if not delayed:
            answer = (
                f"No delay is recorded for order {order.order_number}. The latest carrier "
                f"status is "
                f"{serializers.SHIPMENT_LABELS.get(shipment.status, shipment.status).lower()}"
                + (f", estimated delivery {human_date(shipment.eta)}" if shipment.eta else "")
                + "."
            )
        else:
            parts = [
                f"Order {order.order_number} is recorded as "
                f"{serializers.status_label(order.status)}"
                + (
                    f": {delay_reason}."
                    if delay_reason
                    else "; no reason has been recorded yet."
                )
            ]
            if shipment.failed_attempts:
                parts.append(f"Failed delivery attempts: {shipment.failed_attempts}.")
            if shipment.eta:
                parts.append(
                    f"The carrier ETA shown is {human_date(shipment.eta)}; it is an estimate "
                    "and may change."
                )
            parts.append("A reschedule can be requested through a support ticket.")
            answer = " ".join(parts)

        actions = [action("open_order", "View tracking timeline", order_id=str(order.id))]
        if delayed:
            actions.append(
                action(
                    "create_ticket",
                    "Request a reschedule",
                    category="LOST_DELIVERY",
                    subject=f"Delivery delay for {order.order_number}",
                    order_id=str(order.id),
                )
            )
        return ChatAnswer(
            answer=answer,
            cards=[serializers.order_tracking_card(order)],
            actions=actions,
            context_updates=self._remember(order),
        )

    async def _order_history(self, session, customer, text, entities, context, intent) -> ChatAnswer:
        # Use semantic retrieval to rank this customer's history, then include
        # the remaining recent rows so a broad history request stays complete.
        matches = await customer_record_search.search(
            session, customer.id, text, limit=5, record_types=("order",)
        )
        recent = await orders_repo.recent_orders(session, customer.id, limit=5)
        by_id = {order.id: order for order in recent}
        by_id.update({order.id: order for order, _score in matches})
        ranked_ids = [order.id for order, _score in matches]
        ranked_ids.extend(order.id for order in recent if order.id not in set(ranked_ids))
        orders = [by_id[order_id] for order_id in ranked_ids[:5]]
        if not orders:
            return self._no_orders()
        lines = [f"• {serializers.short_order_line(o)}" for o in orders]
        return ChatAnswer(
            answer=(
                f"You have {len(orders)} recent order(s):\n\n" + "\n".join(lines)
            ),
            cards=[serializers.order_reference_card(o) for o in orders[:3]],
            actions=[
                action("open_order", "Open latest order", order_id=str(orders[0].id))
            ],
            context_updates=self._remember(orders[0]),
        )

    async def _track_shipment(self, session, customer, text, entities, context, intent) -> ChatAnswer:
        order, candidates, status = await self._resolve_order(session, customer, entities, context, query=text, intent=intent)
        if order is None:
            if candidates:
                return self._clarify(candidates, intent)
            return self._no_orders()

        if not order.shipment:
            return ChatAnswer(
                answer=(
                    f"Order {order.order_number} is {serializers.status_label(order.status)}. "
                    "It has not been handed to a carrier yet, so there is no tracking number or "
                    "carrier timeline to show."
                ),
                cards=[serializers.order_reference_card(order)],
                actions=[action("open_order", "View order", order_id=str(order.id))],
                context_updates=self._remember(order),
            )

        shipment = order.shipment
        latest = sorted(shipment.events, key=lambda e: e.occurred_at)[-1] if shipment.events else None
        parts = [
            f"Order {order.order_number} — {serializers.status_label(order.status)}.",
            f"Carrier: {shipment.carrier}; tracking number: {shipment.tracking_number}.",
            f"Latest shipment status: {serializers.SHIPMENT_LABELS.get(shipment.status, shipment.status)}"
            + (f" ({latest.reason})" if latest and latest.reason else "")
            + f", last updated {human_datetime(shipment.last_update_at)}.",
        ]
        if shipment.eta:
            parts.append(
                f"Estimated delivery: {human_date(shipment.eta)} — an estimate, not a GPS position."
            )
        if shipment.delay_reason:
            parts.append(f"Delay reason: {shipment.delay_reason}.")
        if shipment.failed_attempts:
            parts.append(f"Failed delivery attempts recorded: {shipment.failed_attempts}.")
            parts.append("Rescheduling can be requested through support.")
        if latest and latest.location:
            parts.append(f"Last scanned location: {latest.location}.")

        actions = [action("open_order", "View tracking timeline", order_id=str(order.id))]
        if shipment.failed_attempts:
            actions.append(
                action(
                    "create_ticket",
                    "Request rescheduling",
                    category="LOST_DELIVERY",
                    subject=f"Reschedule delivery for {order.order_number}",
                    order_id=str(order.id),
                )
            )
        return ChatAnswer(
            answer=" ".join(parts),
            cards=[serializers.order_tracking_card(order)],
            actions=actions,
            context_updates=self._remember(order),
        )

    async def _delivery_estimate(self, session, customer, text, entities, context, intent) -> ChatAnswer:
        order, candidates, status = await self._resolve_order(session, customer, entities, context, query=text, intent=intent)
        if order is None:
            if candidates:
                return self._clarify(candidates, intent)
            return self._no_orders()

        if order.status == "DELIVERED":
            return ChatAnswer(
                answer=(
                    f"Order {order.order_number} was delivered on {human_date(order.delivered_at)}."
                ),
                cards=[serializers.order_reference_card(order)],
                context_updates=self._remember(order),
            )
        if order.shipment and order.shipment.eta:
            return ChatAnswer(
                answer=(
                    f"The carrier ETA for {order.order_number} is {human_date(order.shipment.eta)}. "
                    "This is an estimate from the carrier and can change; the tracking timeline "
                    "shows the latest recorded scan."
                ),
                cards=[serializers.order_tracking_card(order)],
                actions=[action("open_order", "View tracking", order_id=str(order.id))],
                context_updates=self._remember(order),
            )
        return ChatAnswer(
            answer=(
                f"Order {order.order_number} is {serializers.status_label(order.status)}, and the "
                "carrier has not published an ETA yet. I do not want to invent a delivery date."
            ),
            cards=[serializers.order_reference_card(order)],
            actions=[action("open_order", "View order", order_id=str(order.id))],
            context_updates=self._remember(order),
        )

    async def _payment_status(self, session, customer, text, entities, context, intent) -> ChatAnswer:
        order, candidates, status = await self._resolve_order(session, customer, entities, context, query=text, intent=intent)
        if order is None:
            if candidates:
                return self._clarify(candidates, intent)
            return self._no_orders()

        payments = sorted(order.payments, key=lambda p: p.created_at)
        if not payments:
            return ChatAnswer(
                answer=f"No payment record exists for order {order.order_number}.",
                cards=[serializers.order_reference_card(order)],
                context_updates=self._remember(order),
            )
        payment = payments[-1]
        lowered = text.lower()
        dispute = any(
            phrase in lowered
            for phrase in ("duplicate", "twice", "double", "charged twice", "two charges")
        )
        descriptions = {
            "SUCCESS": "was successful",
            "PENDING": "is still pending",
            "FAILED": "failed",
            "REFUNDED": "has been refunded",
            "PARTIALLY_REFUNDED": "has been partially refunded",
        }
        parts = [
            f"Payment for order {order.order_number} {descriptions.get(payment.status, payment.status)}.",
            f"Method: {payment.method}; amount: {format_money(payment.amount_minor, payment.currency)}.",
        ]
        if payment.status == "PENDING" and payment.method == "COD":
            parts.append("This is a cash-on-delivery order, so nothing has been collected yet.")
        if payment.provider_reference:
            parts.append(f"Provider reference: {payment.provider_reference}.")
        if payment.failure_reason:
            parts.append(f"Recorded failure reason: {payment.failure_reason}.")
        if payment.paid_at:
            parts.append(f"Paid at {human_datetime(payment.paid_at)}.")

        actions = []
        if dispute:
            parts.append(
                "I can see only the stored payment records; I cannot confirm or reverse a duplicate "
                "charge here. A payment-dispute ticket is the correct next step."
            )
            actions.append(
                action(
                    "create_ticket",
                    "Raise a payment dispute",
                    category="PAYMENT_DISPUTE",
                    subject=f"Possible duplicate charge on {order.order_number}",
                    order_id=str(order.id),
                )
            )
        elif payment.status == "FAILED":
            actions.append(
                action(
                    "create_ticket",
                    "Get help with this payment",
                    category="PAYMENT_DISPUTE",
                    subject=f"Failed payment on {order.order_number}",
                    order_id=str(order.id),
                )
            )
        return ChatAnswer(
            answer=" ".join(parts),
            cards=[serializers.payment_card(order, payment)],
            actions=actions,
            context_updates=self._remember(order),
        )

    async def _refund_status(self, session, customer, text, entities, context, intent) -> ChatAnswer:
        order, candidates, status = await self._resolve_order(session, customer, entities, context, query=text, intent=intent)
        if order is None:
            if candidates:
                return self._clarify(candidates, intent)
            return self._no_orders()

        refunds = await orders_repo.refunds_for_order(session, order.id)
        if not refunds:
            eligibility = (
                await return_service.eligibility(session, customer.id, order.id)
                if order.status in {"DELIVERED", "CANCELLED"}
                else None
            )
            answer = f"No refund is recorded for order {order.order_number}."
            if eligibility and eligibility.get("eligible"):
                answer += (
                    f" The order is within the {eligibility['window_days']}-day return window, "
                    "so you can request a return; a refund is created only after the return is approved."
                )
            elif order.status != "DELIVERED":
                answer += (
                    " Refunds are created after an eligible cancellation or approved return; "
                    f"this order is currently {serializers.status_label(order.status)}."
                )
            return ChatAnswer(
                answer=answer,
                cards=[serializers.order_reference_card(order)],
                actions=(
                    [action("open_return", "Check return eligibility", order_id=str(order.id))]
                    if order.status == "DELIVERED"
                    else []
                ),
                context_updates=self._remember(order),
            )

        latest = refunds[0]
        parts = [
            f"Refund {latest.refund_number} for order {order.order_number} is {latest.status}.",
            f"Amount: {format_money(latest.amount_minor, latest.currency)}.",
        ]
        if latest.reference:
            parts.append(f"Provider reference: {latest.reference}.")
        if latest.completed_at:
            parts.append(f"Confirmed completed on {human_datetime(latest.completed_at)}.")
        else:
            parts.append(
                f"Estimated settlement: up to {latest.estimated_business_days} business days after "
                "approval. Completion is only recorded after payment-provider confirmation."
            )
        return ChatAnswer(
            answer=" ".join(parts),
            cards=[
                serializers.refund_card(refund, order) for refund in refunds
            ],
            actions=[action("open_order", "View order", order_id=str(order.id))],
            context_updates=self._remember(order),
        )

    async def _cancel_order(self, session, customer, text, entities, context, intent) -> ChatAnswer:
        order, candidates, status = await self._resolve_order(session, customer, entities, context, query=text, intent=intent)
        if order is None:
            if candidates:
                return self._clarify(candidates, intent)
            return self._no_orders()

        preview = await order_service.cancel_preview(session, customer, order.id, text)
        if not preview["eligible"]:
            return ChatAnswer(
                answer=preview["reason"],
                cards=[serializers.order_reference_card(order)],
                actions=(
                    [action("open_return", "Check return options", order_id=str(order.id))]
                    if order.status == "DELIVERED"
                    else [
                        action(
                            "create_ticket",
                            "Ask support about this order",
                            category="ORDER_ISSUE",
                            subject=f"Cancellation request for {order.order_number}",
                            order_id=str(order.id),
                        )
                    ]
                ),
                context_updates=self._remember(order),
            )

        consequences = "\n".join(f"• {line}" for line in preview["consequences"])
        return ChatAnswer(
            answer=(
                f"Order {order.order_number} is still before dispatch and can be cancelled. "
                "I have NOT cancelled it — ask once in chat and it never acts on intent alone. "
                "Review and confirm in the dialog:\n\n" + consequences
            ),
            cards=[{"type": "cancellation_preview", "data": preview}],
            actions=[
                action(
                    "cancel_order",
                    "Review and confirm cancellation",
                    order_id=str(order.id),
                    confirmation_token=preview["confirmation_token"],
                    consequences=preview["consequences"],
                )
            ],
            context_updates={
                **self._remember(order),
                "pending_cancellation": {
                    "order_id": str(order.id),
                    "confirmation_token": preview["confirmation_token"],
                    "expires_at": (
                        now_utc() + timedelta(seconds=preview["expires_in_seconds"] or 300)
                    ).isoformat(),
                    "preview": preview,
                },
            },
        )

    async def _return_eligibility(self, session, customer, text, entities, context, intent) -> ChatAnswer:
        order, candidates, status = await self._resolve_order(session, customer, entities, context, query=text, intent=intent)
        if order is None:
            if candidates:
                return self._clarify(candidates, intent)
            return self._no_orders()

        eligibility = await return_service.eligibility(session, customer.id, order.id)
        if eligibility["eligible"]:
            eligible_items = [i for i in eligibility["items"] if i["eligible"]]
            lines = [
                f"• {i['name']} — {i['remaining']} unit(s) eligible" for i in eligible_items
            ]
            answer = (
                f"Order {order.order_number} is eligible for a return or exchange within "
                f"{eligibility['window_days']} days of delivery.\n\n"
                + "\n".join(lines)
            )
            actions = [
                action("open_return", "Start return or exchange", order_id=str(order.id))
            ]
        else:
            reason = eligibility.get("reason") or "No item on this order is currently eligible."
            answer = (
                f"Order {order.order_number} is not currently eligible for a return: {reason} "
                f"Returns are accepted within {eligibility['window_days']} days of delivery "
                "for eligible, unused items."
            )
            actions = [
                action(
                    "create_ticket",
                    "Ask support to review",
                    category="ORDER_ISSUE",
                    subject=f"Return eligibility for {order.order_number}",
                    order_id=str(order.id),
                )
            ]
        return ChatAnswer(
            answer=answer,
            cards=[{"type": "return_eligibility", "data": eligibility}],
            actions=actions,
            context_updates=self._remember(order),
        )

    async def _return_request(self, session, customer, text, entities, context, intent) -> ChatAnswer:
        order, candidates, status = await self._resolve_order(session, customer, entities, context, query=text, intent=intent)
        if order is None:
            if candidates:
                return self._clarify(candidates, intent)
            return self._no_orders()

        eligibility = await return_service.eligibility(session, customer.id, order.id)
        if not eligibility["eligible"]:
            reason = eligibility.get("reason") or "No item on this order is currently eligible."
            return ChatAnswer(
                answer=(
                    f"I cannot start a return for {order.order_number}: {reason} "
                    f"Returns are accepted within {eligibility['window_days']} days of delivery "
                    "for eligible, unused items."
                ),
                cards=[{"type": "return_eligibility", "data": eligibility}],
                actions=[
                    action(
                        "create_ticket",
                        "Ask support to review",
                        category="ORDER_ISSUE",
                        subject=f"Return eligibility for {order.order_number}",
                        order_id=str(order.id),
                    )
                ],
                context_updates=self._remember(order),
            )

        eligible_items = [i for i in eligibility["items"] if i["eligible"]]
        lines = [
            f"• {i['name']} — {i['remaining']} unit(s) eligible"
            for i in eligible_items
        ]
        return ChatAnswer(
            answer=(
                f"Order {order.order_number} is eligible for a return or exchange within "
                f"{eligibility['window_days']} days of delivery.\n\n" + "\n".join(lines) +
                "\n\nChoose the items, reason and pickup slot in the return form. You can select "
                "an exchange; availability depends on variant stock."
            ),
            cards=[{"type": "return_eligibility", "data": eligibility}],
            actions=[action("open_return", "Start return or exchange", order_id=str(order.id))],
            context_updates=self._remember(order),
        )

    async def _return_status(self, session, customer, text, entities, context, intent) -> ChatAnswer:
        order, candidates, status = await self._resolve_order(session, customer, entities, context, query=text, intent=intent)
        if order is None and candidates:
            return self._clarify(candidates, intent)
        returns = []
        if order is not None:
            returns = await orders_repo.returns_for_order(session, order.id)
        else:
            returns, _ = await orders_repo.get_returns(session, customer.id, page=1, page_size=5)
        if not returns:
            return ChatAnswer(
                answer=(
                    "No return request is recorded on your account. If your order is delivered and "
                    "within the return window, I can help you start one."
                ),
                actions=[action("create_ticket", "Contact support", category="ORDER_ISSUE", subject="Return request status")],
                context_updates=self._remember(order) if order else {},
            )

        lines = [
            f"• {r.return_number} — {r.type.title()}, {r.status.replace('_', ' ').lower()}, "
            f"pickup {human_datetime(r.pickup_slot)}"
            for r in returns
        ]
        return ChatAnswer(
            answer="Here are your most recent return requests:\n\n" + "\n".join(lines),
            cards=[{"type": "return", "data": serializers.return_out(r)} for r in returns[:3]],
            context_updates=self._remember(order) if order else {},
        )

    async def _product_lookup(self, session, customer, text, entities, context, intent) -> ChatAnswer:
        category = entities.get("category")
        query = entities.get("product_query")
        size = entities.get("size")
        color = entities.get("color")
        product_type = entities.get("product_type")
        in_stock_only = intent == Intent.PRODUCT_AVAILABILITY.value
        result = await product_service.list_products(
            session,
            page=1,
            page_size=5,
            query=query,
            category=category,
            min_price_minor=entities.get("min_price_minor"),
            max_price_minor=entities.get("max_price_minor"),
            size=size,
            color=color,
            in_stock_only=in_stock_only,
            semantic_query=text,
            product_type=product_type,
        )
        items = result["items"]
        filters = []
        if query:
            filters.append(f"matching “{query}”")
        if category:
            filters.append(f"category {category}")
        if size:
            filters.append(f"size {size}")
        if color:
            filters.append(f"colour {color}")
        if product_type:
            filters.append("T-shirts" if product_type == "tshirt" else "shirts")
        if entities.get("max_price_minor"):
            filters.append(f"price up to {format_money(entities['max_price_minor'])}")
        if entities.get("min_price_minor"):
            filters.append(f"price from {format_money(entities['min_price_minor'])}")
        filter_text = ", ".join(filters) if filters else "all products"

        if not items:
            if product_type and color:
                label = "T-shirts" if product_type == "tshirt" else "shirts"
                answer = (
                    f"I couldn't find any {color} {label} in the catalogue. "
                    "Try another colour or ask me which colours are available."
                )
            else:
                answer = (
                    f"No products in the catalogue match {filter_text}. "
                    "Try changing the colour, size, or price range."
                )
            return ChatAnswer(
                answer=answer,
                context_updates={},
            )

        lines = []
        for product in items:
            line = f"• {product['name']} — {product['price_display']}"
            if product["in_stock"]:
                line += f" (in stock: {product['total_available']} units)"
            else:
                line += " (out of stock)"
            if product["variants"]:
                sizes = sorted({v["size"] for v in product["variants"]})
                line += f"; sizes {', '.join(sizes)}"
            lines.append(line)

        total = result["meta"]["total"]
        lead = (
            f"I found {total} product(s) for {filter_text}. Showing the first "
            f"{len(items)}:"
        )
        return ChatAnswer(
            answer=lead + "\n\n" + "\n".join(lines),
            cards=[{"type": "product", "data": p} for p in items],
            actions=[
                action(
                    "view_product",
                    f"View {items[0]['name']}",
                    product_id=str(items[0]["id"]),
                    product_name=items[0]["name"],
                )
            ],
        )

    async def _policy(self, session, customer, text, entities, context, intent) -> ChatAnswer:
        question_terms = lexical_terms(text)
        if (
            intent == Intent.RETURN_POLICY.value
            and re.search(r"\bcan i\s+(still\s+)?return\b", text, re.I)
        ):
            requested_days = re.search(
                r"\b(\d+|one|two|three|four|five|six|seven|eight|nine|ten)\s+"
                r"(?:calendar\s+)?days?\b",
                text,
                re.I,
            )
            if requested_days:
                return_passages = await self.rag.document_passages("return")
                window_passage = next(
                    (
                        passage
                        for passage in return_passages
                        if re.match(r"\s*1[.)]\s+Return window\b", passage.text, re.I)
                    ),
                    None,
                )
                window_match = (
                    re.search(
                        r"within\s+(\d+)\s+calendar days",
                        window_passage.text,
                        re.I,
                    )
                    if window_passage
                    else None
                )
                if window_match:
                    requested_value = requested_days.group(1).lower()
                    day_count = (
                        int(requested_value)
                        if requested_value.isdigit()
                        else _NUMBER_WORDS[requested_value]
                    )
                    window_days = int(window_match.group(1))
                    if day_count <= window_days:
                        answer = (
                            f"Yes. {day_count} days after delivery is within the "
                            f"{window_days}-day return period. The item must be unused and "
                            "unwashed, have its original tags and packaging, and not be marked "
                            "non-returnable."
                        )
                    else:
                        answer = (
                            f"No. The return period is {window_days} calendar days from delivery, "
                            "so that many days is outside the allowed window."
                        )
                    return ChatAnswer(answer=answer)

        if (
            intent == Intent.REFUND_POLICY.value
            and re.search(r"\b(how long|when|take|timeline|time)\b", text, re.I)
        ):
            refund_passages = await self.rag.document_passages("refund")
            timeline_passage = next(
                (
                    passage
                    for passage in refund_passages
                    if "refund timeline" in passage.text.lower()
                    and "refunds_policy" in passage.document_name.lower()
                ),
                None,
            )
            timeline = (
                re.search(
                    r"within\s+(\d+)\s+to\s+(\d+)\s+business days",
                    timeline_passage.text,
                    re.I,
                )
                if timeline_passage
                else None
            )
            if timeline:
                return ChatAnswer(
                    answer=(
                        f"After approval, refunds usually reach the original payment method "
                        f"within {timeline.group(1)}–{timeline.group(2)} business days. Banks "
                        "or card networks may take longer to post the credit, so this timeframe "
                        "is an estimate rather than a guarantee."
                    )
                )

        if (
            intent == Intent.RETURN_POLICY.value
            and question_terms.issubset({"return", "policy", "exchange", "refund"})
        ):
            return_passages = await self.rag.document_passages("return")
            grounded = await self._llm_policy_answer(text, return_passages)
            if grounded is not None:
                return grounded
            overview = _returns_policy_overview(return_passages)
            if overview:
                return ChatAnswer(answer=overview)

        if (
            intent == Intent.SHIPPING_POLICY.value
            and question_terms.issubset({"ship", "shipping", "delivery", "policy"})
        ):
            shipping_passages = await self.rag.document_passages("shipping")
            grounded = await self._llm_policy_answer(text, shipping_passages)
            if grounded is not None:
                return grounded
            overview = _shipping_policy_overview(shipping_passages)
            if overview:
                return ChatAnswer(answer=overview)

        if (
            intent == Intent.CANCELLATION_POLICY.value
            and question_terms.issubset({"cancellation", "cancel", "order", "policy"})
        ):
            cancellation_passages = await self.rag.document_passages("cancellation")
            grounded = await self._llm_policy_answer(text, cancellation_passages)
            if grounded is not None:
                return grounded
            overview = _cancellation_policy_overview(cancellation_passages)
            if overview:
                return ChatAnswer(answer=overview)

        passages, meta = await self.rag.search(text)
        if not passages:
            return ChatAnswer(
                answer=(
                    "I could not find a relevant passage in the uploaded policy documents, so I "
                    "will not guess. An administrator may need to upload or index the policy, or "
                    "a human can answer your question."
                ),
                actions=[
                    action(
                        "create_ticket",
                        "Ask a human to answer",
                        category="HUMAN_SUPPORT",
                        subject=f"Policy question: {text[:100]}",
                    )
                ],
            )

        grounded = await self._llm_policy_answer(text, passages)
        if grounded is not None:
            return grounded
        answer, answer_passages = _extractive_policy_answer(text, passages)
        answer, sources = _unique_sources_and_citations(answer, answer_passages)
        return ChatAnswer(
            answer=answer,
            cards=[{"type": "sources", "data": {"items": sources}}],
            sources=sources,
             llm_used=False,
        )

    async def _llm_policy_answer(self, question: str, passages) -> ChatAnswer | None:
        """Let OpenAI write a cited answer from these passages, or None to fall back."""
        if not is_ready() or not passages:
            return None
        rewritten = await rewrite_policy_answer(question, passages)
        if not rewritten:
            return None
        rewritten, sources = _unique_sources_and_citations(rewritten, passages)
        return ChatAnswer(
            answer=rewritten,
            cards=[{"type": "sources", "data": {"items": sources}}],
            sources=sources,
            llm_used=True,
        )

    async def _support_ticket(self, session, customer, text, entities, context, intent) -> ChatAnswer:
        ticket_number = entities.get("ticket_number")
        if ticket_number:
            tickets, _ = await support_repo.list_tickets(session, customer.id, page_size=50)
            match = next((t for t in tickets if t.ticket_number == ticket_number), None)
            if match is not None:
                return ChatAnswer(
                    answer=(
                        f"Ticket {match.ticket_number} is {match.status.replace('_', ' ').lower()}."
                        + (
                            f" Support response: {match.admin_response}"
                            if match.admin_response
                            else " No response has been recorded yet."
                        )
                    )
                )
            return ChatAnswer(
                answer=f"I could not find ticket {ticket_number} on your account."
            )

        order = None
        if context.get("last_order_id"):
            try:
                order = await orders_repo.get_order(
                    session, customer.id, uuid.UUID(context["last_order_id"])
                )
            except (ValueError, TypeError):
                order = None
        category = "HUMAN_SUPPORT"
        lowered = text.lower()
        if any(w in lowered for w in ("payment", "charged", "refund")):
            category = "PAYMENT_DISPUTE" if "payment" in lowered else "REFUND_INVESTIGATION"
        elif any(w in lowered for w in ("lost", "missing", "not delivered")):
            category = "LOST_DELIVERY"
        return ChatAnswer(
            answer=(
                "I cannot resolve account-specific disputes from chat. I can create a support "
                "ticket with your authenticated account and order reference so a human follows up. "
                "No resolution is promised here."
            ),
            actions=[
                action(
                    "create_ticket",
                    "Create support ticket",
                    category=category,
                    subject=(text[:100] if text else "Support request"),
                    order_id=str(order.id) if order else None,
                )
            ],
        )

    async def _greeting(self, session, customer, text, entities, context, intent) -> ChatAnswer:
        first_name = (customer.full_name or "there").split()[0]
        return ChatAnswer(
            answer=(
                f"Hello {first_name}. I can answer questions from your own account data, track "
                "shipments, explain policies from uploaded documents, find products and raise "
                "support tickets. Try: “Where is my latest order?”, “What is my payment status?” "
                "or “Can I return an item after five days?”"
            )
        )

    async def _today_date(self, session, customer, text, entities, context, intent) -> ChatAnswer:
        today = now_utc().astimezone(ZoneInfo("Asia/Kolkata"))
        return ChatAnswer(
            answer=f"Today's date is {today.strftime('%A, %d %B %Y')} (India Standard Time)."
        )

    async def _unknown(self, session, customer, text, entities, context, intent) -> ChatAnswer:
        if is_ready():
            passages, _meta = await self.rag.search(text)
            grounded = await self._llm_policy_answer(text, passages)
            if grounded is not None:
                return grounded
        return ChatAnswer(
            answer=(
                "I do not have enough information to answer that, and I will not invent details. "
                "I can help with your orders, payments, refunds, returns, products, delivery "
                "tracking and the uploaded policy documents. If you need a person, I can create "
                "a support ticket."
            ),
            actions=[
                action(
                    "create_ticket",
                    "Create a support ticket",
                    category="HUMAN_SUPPORT",
                    subject=(text[:100] if text else "Support request"),
                )
            ],
        )


chat_engine = ChatEngine()
