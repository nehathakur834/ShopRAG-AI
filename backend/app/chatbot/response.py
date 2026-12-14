"""Structured chatbot response objects and small formatting helpers."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.core.utils import format_money


@dataclass
class ChatAnswer:
    answer: str
    cards: list[dict[str, Any]] = field(default_factory=list)
    sources: list[dict[str, Any]] = field(default_factory=list)
    actions: list[dict[str, Any]] = field(default_factory=list)
    context_updates: dict[str, Any] = field(default_factory=dict)
    llm_used: bool = False


def action(kind: str, label: str, **payload) -> dict:
    return {"type": kind, "label": label, **payload}


def source_citation(passage, index: int) -> str:
    page = f", page {passage.page_number}" if passage.page_number else ""
    return f"[{index}] {passage.document_name}{page}"


def quote_passage(passage, index: int) -> str:
    text = " ".join(passage.text.split())
    return f"{source_citation(passage, index)}: “{text}”"


def money(amount_minor: int, currency: str = "INR") -> str:
    return format_money(amount_minor, currency)
