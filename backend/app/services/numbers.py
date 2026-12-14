"""Human-readable business identifiers backed by PostgreSQL sequences."""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def next_number(session: AsyncSession, prefix: str, sequence: str) -> str:
    value = await session.scalar(text(f"SELECT nextval('{sequence}')"))
    return f"{prefix}-{100000 + int(value or 1)}"
