"""Optional OpenAI adapter must be inert by default and fail closed."""

from __future__ import annotations

from app.core.config import settings
from app.rag.openai_adapter import _citations_valid, rewrite_policy_answer
from app.rag.service import Passage


def _passages() -> list[Passage]:
    import uuid

    return [
        Passage(
            chunk_id=uuid.uuid4(),
            document_id=uuid.uuid4(),
            document_name="returns_policy.txt",
            page_number=1,
            text="Returns are accepted within 7 calendar days of delivery.",
            score=0.8,
        )
    ]


async def test_disabled_by_default(monkeypatch) -> None:
    monkeypatch.setattr(settings, "openai_enabled", False)
    monkeypatch.setattr(settings, "openai_api_key", "sk-test-not-used")
    assert await rewrite_policy_answer("Can I return this?", _passages()) is None


async def test_missing_key_returns_none(monkeypatch) -> None:
    monkeypatch.setattr(settings, "openai_enabled", True)
    monkeypatch.setattr(settings, "openai_api_key", "")
    assert await rewrite_policy_answer("Can I return this?", _passages()) is None


def test_citation_validation() -> None:
    passages = _passages()
    assert _citations_valid("Returns are accepted within 7 days [1].", passages)
    assert not _citations_valid("Returns are accepted within 7 days.", passages)
    assert not _citations_valid("Returns are accepted [2].", passages)
    assert not _citations_valid("INSUFFICIENT_CONTEXT", passages)


async def test_chat_policy_answer_reports_no_llm(authed, world, db) -> None:
    from conftest import make_policy_document

    await make_policy_document(
        db,
        text=(
            "Shipping policy. Standard delivery takes 3 to 7 business days after dispatch. "
            "Tracking is updated by the carrier."
        ),
    )
    response = await authed.post(
        "/api/chat/message", json={"message": "What is the shipping policy?"}
    )
    payload = response.json()
    assert payload["llm_used"] is False
    assert payload["sources"]
