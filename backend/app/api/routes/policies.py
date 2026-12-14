"""Public policy browsing: indexed documents and cited passages.

Guests may read the indexed policy library; nothing here exposes uploads,
storage paths or customer data.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import client_ip
from app.core.rate_limit import limiter
from app.database.session import get_session
from app.models import UploadedDocument
from app.rag.service import rag_service

router = APIRouter(prefix="/api/policies", tags=["policies"])


@router.get("")
async def list_policies(session: AsyncSession = Depends(get_session)) -> dict:
    docs = (
        (
            await session.execute(
                select(UploadedDocument)
                .where(
                    UploadedDocument.status == "INDEXED",
                    UploadedDocument.superseded_by.is_(None),
                )
                .order_by(UploadedDocument.filename)
            )
        )
        .scalars()
        .all()
    )
    return {
        "items": [
            {
                "id": doc.id,
                "filename": doc.filename,
                "page_count": doc.page_count,
                "chunk_count": doc.chunk_count,
                "indexed_at": doc.indexed_at,
            }
            for doc in docs
        ],
        "index": await rag_service.stats(),
    }


@router.get("/search")
async def search_policies(
    request: Request,
    q: str = Query(..., min_length=3, max_length=200),
    top_k: int = Query(4, ge=1, le=8),
    session: AsyncSession = Depends(get_session),
) -> dict:
    await limiter.check(f"policy_search:{client_ip(request)}", limit=30, window_seconds=60)
    passages, meta = await rag_service.search(q, top_k=top_k)
    return {
        "query": q,
        "passages": [p.as_source() for p in passages],
        "index": meta,
        "answered_from_documents": bool(passages),
    }
