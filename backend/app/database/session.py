"""Async engine, session factory and request-scoped session helpers."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import settings


def json_dumps(value: object) -> str:
    """JSONB payloads include UUIDs and datetimes; store them as ISO strings."""
    return json.dumps(value, default=str)


def _engine_kwargs() -> dict:
    kwargs: dict = {
        "echo": False,
        "json_serializer": json_dumps,
        "pool_pre_ping": True,
        "connect_args": {
            "server_settings": {
                "application_name": "shopassist-live",
                "statement_timeout": str(settings.db_statement_timeout_ms),
                "timezone": "UTC",
            },
            "timeout": 10,
        },
    }
    if settings.is_test:
        # Tests run on multiple event loops (async client + websocket client);
        # NullPool avoids cross-loop connection reuse.
        kwargs["poolclass"] = NullPool
    else:
        kwargs.update(
            pool_size=settings.db_pool_size,
            max_overflow=settings.db_max_overflow,
            pool_timeout=settings.db_pool_timeout,
            pool_recycle=settings.db_pool_recycle,
        )
    return kwargs


engine = create_async_engine(settings.database_url, **_engine_kwargs())
SessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


async def get_session() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


@asynccontextmanager
async def session_scope() -> AsyncIterator[AsyncSession]:
    """Session for background tasks; commits on success, rolls back on error."""
    async with SessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def ping_database() -> bool:
    from sqlalchemy import text

    async with engine.connect() as conn:
        result = await conn.execute(text("SELECT 1"))
        return result.scalar_one() == 1


async def dispose_engine() -> None:
    await engine.dispose()
