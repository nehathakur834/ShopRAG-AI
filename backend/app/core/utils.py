"""Small shared helpers: money formatting, time, pagination, filenames."""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def ensure_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def normalize_email(email: str) -> str:
    return email.strip().lower()


def format_money(amount_minor: int, currency: str = "INR") -> str:
    symbols = {"INR": "₹", "USD": "$", "EUR": "€", "GBP": "£"}
    amount = Decimal(amount_minor) / Decimal(100)
    quantized = amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    whole, _, frac = f"{quantized:.2f}".partition(".")
    sign = "-" if whole.startswith("-") else ""
    whole = whole.lstrip("-")
    if len(whole) > 3:
        if currency == "INR":
            head, tail = whole[:-3], whole[-3:]
            parts = []
            while len(head) > 2:
                parts.insert(0, head[-2:])
                head = head[:-2]
            if head:
                parts.insert(0, head)
            whole = ",".join(parts) + "," + tail
        else:
            whole = f"{int(whole):,}"
    symbol = symbols.get(currency.upper(), f"{currency.upper()} ")
    return f"{sign}{symbol}{whole}.{frac}"


def human_date(value: datetime | None) -> str | None:
    if value is None:
        return None
    return ensure_utc(value).strftime("%d %b %Y")


def human_datetime(value: datetime | None) -> str | None:
    if value is None:
        return None
    return ensure_utc(value).strftime("%d %b %Y, %H:%M UTC")


def clamp_page(page: int, page_size: int, max_page_size: int = 100) -> tuple[int, int]:
    page = max(page, 1)
    page_size = min(max(page_size, 1), max_page_size)
    return page, page_size


def safe_filename(filename: str) -> str:
    """Return a filesystem-safe basename. Never trusts the uploaded name."""
    base = unicodedata.normalize("NFKD", filename or "document")
    base = base.encode("ascii", "ignore").decode("ascii")
    base = base.replace("\\", "/").split("/")[-1]
    base = re.sub(r"[^A-Za-z0-9._-]+", "_", base).strip("._")
    return base[:120] or "document"


def relative_time(value: datetime | None) -> str | None:
    if value is None:
        return None
    delta = now_utc() - ensure_utc(value)
    seconds = int(delta.total_seconds())
    if seconds < 60:
        return "just now"
    if seconds < 3600:
        return f"{seconds // 60} min ago"
    if seconds < 86400:
        return f"{seconds // 3600} h ago"
    return f"{seconds // 86400} d ago"
