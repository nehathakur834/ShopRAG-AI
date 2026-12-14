"""RAG service: persist policy embeddings in PostgreSQL and retrieve with pgvector."""

from __future__ import annotations

import asyncio
import logging
import re
import uuid
from dataclasses import dataclass

import anyio
from sqlalchemy import distinct, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.database.session import session_scope
from app.models import DocumentChunk, UploadedDocument
from app.rag.embeddings import DIMENSION, get_embedder

logger = logging.getLogger(__name__)

_STOP_WORDS = {
    "a", "an", "and", "are", "can", "do", "does", "for", "how", "i",
    "in", "is", "it", "me", "my", "of", "on", "or", "the", "this",
    "to", "we", "what", "when", "where", "which", "who", "why", "you",
    "your",
}


def lexical_terms(text: str) -> set[str]:
    """Normalize useful query and passage terms for a small lexical reranker."""
    terms: set[str] = set()
    for word in re.findall(r"[a-z0-9]+", text.lower()):
        if len(word) < 3 or word in _STOP_WORDS:
            continue
        if word.endswith("ically") and len(word) > 7:
            word = word[:-5] + "al"
        elif word.endswith("ly") and len(word) > 5:
            word = word[:-2]
        elif word.endswith("ing") and len(word) > 6:
            word = word[:-3]
            if len(word) > 3 and word[-1] == word[-2]:
                word = word[:-1]
        elif word.endswith("ed") and len(word) > 5:
            word = word[:-2]
        elif word.endswith("s") and not word.endswith("ss") and len(word) > 4:
            word = word[:-1]
        terms.add(word)
    return terms


@dataclass
class Passage:
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_name: str
    page_number: int | None
    text: str
    score: float

    def as_source(self) -> dict:
        return {
            "chunk_id": str(self.chunk_id),
            "document_id": str(self.document_id),
            "document": self.document_name,
            "page": self.page_number,
            "score": round(self.score, 4),
            "snippet": self.text[:400],
        }


class RagService:
    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._loaded = False

    @staticmethod
    async def _get_embedder():
        return await anyio.to_thread.run_sync(get_embedder)

    async def ensure_index(self) -> None:
        """Backfill vectors if chunks exist without embeddings (for upgrades)."""
        if self._loaded:
            return
        embedder = await self._get_embedder()
        model_name = self._model_name(embedder)
        async with session_scope() as session:
            missing = await session.scalar(
                select(func.count(DocumentChunk.id))
                .join(UploadedDocument, UploadedDocument.id == DocumentChunk.document_id)
                .where(
                    UploadedDocument.status == "INDEXED",
                    UploadedDocument.superseded_by.is_(None),
                    DocumentChunk.embedding.is_(None)
                    | DocumentChunk.embedding_model.is_distinct_from(model_name),
                )
            )
        if missing:
            await self.rebuild()
        else:
            self._loaded = True

    async def rebuild(self) -> dict:
        """Re-embed active policy chunks and save their vectors in PostgreSQL."""
        async with self._lock:
            async with session_scope() as session:
                chunks = (
                    (
                        await session.execute(
                            select(DocumentChunk)
                            .join(
                                UploadedDocument,
                                UploadedDocument.id == DocumentChunk.document_id,
                            )
                            .where(
                                UploadedDocument.status == "INDEXED",
                                UploadedDocument.superseded_by.is_(None),
                            )
                            .order_by(
                                DocumentChunk.document_id,
                                DocumentChunk.chunk_index,
                            )
                        )
                    )
                    .scalars()
                    .all()
                )
                embedder = await self._get_embedder()
                if not chunks:
                    self._loaded = True
                    return await self._stats(embedder=embedder)

                vectors = await anyio.to_thread.run_sync(
                    embedder.encode, [chunk.text for chunk in chunks]
                )
                if vectors.ndim != 2 or vectors.shape != (len(chunks), DIMENSION):
                    raise ValueError(
                        f"Embedding model must return {DIMENSION}-dimensional vectors; "
                        f"received {getattr(vectors, 'shape', None)}. "
                        "Use a compatible model and migrate the vector column to change dimensions."
                    )
                for chunk, vector in zip(chunks, vectors, strict=True):
                    chunk.embedding = vector.tolist()
                    chunk.embedding_model = self._model_name(embedder)

            self._loaded = True
            logger.info("Stored pgvector embeddings for %s document chunks", len(chunks))
            return await self._stats(embedder=embedder)

    async def search(
        self, query: str, *, top_k: int | None = None, threshold: float | None = None
    ) -> tuple[list[Passage], dict]:
        await self.ensure_index()
        embedder = await self._get_embedder()
        top_k = top_k or settings.rag_top_k
        cutoff = embedder.relevance_threshold if threshold is None else threshold
        encoded = await anyio.to_thread.run_sync(embedder.encode, [query])
        if encoded.ndim != 2 or encoded.shape != (1, DIMENSION):
            raise ValueError(
                f"Embedding model must return {DIMENSION}-dimensional query vectors; "
                f"received {getattr(encoded, 'shape', None)}."
            )
        query_vector = encoded[0].tolist()
        distance = DocumentChunk.embedding.cosine_distance(query_vector).label("distance")
        lexical_query = lexical_terms(query)

        async with session_scope() as session:
            vector_rows = (
                await session.execute(
                    select(DocumentChunk, UploadedDocument, distance)
                    .join(
                        UploadedDocument,
                        UploadedDocument.id == DocumentChunk.document_id,
                    )
                    .where(
                        DocumentChunk.embedding.is_not(None),
                        UploadedDocument.status == "INDEXED",
                        UploadedDocument.superseded_by.is_(None),
                    )
                    .order_by(distance)
                    .limit(max(top_k * 3, top_k))
                )
            ).all()

            lexical_rows = []
            if lexical_query:
                lexical_rows = (
                    await session.execute(
                        select(DocumentChunk, UploadedDocument, distance)
                        .join(
                            UploadedDocument,
                            UploadedDocument.id == DocumentChunk.document_id,
                        )
                        .where(
                            DocumentChunk.embedding.is_not(None),
                            UploadedDocument.status == "INDEXED",
                            UploadedDocument.superseded_by.is_(None),
                            or_(
                                *(
                                    DocumentChunk.text.ilike(f"%{term}%")
                                    for term in lexical_query
                                )
                            ),
                        )
                        .limit(100)
                    )
                ).all()

        passages: list[Passage] = []
        candidates: dict[uuid.UUID, tuple[DocumentChunk, UploadedDocument, float]] = {}
        for chunk, document, cosine_distance in [*vector_rows, *lexical_rows]:
            semantic_score = 1.0 - float(cosine_distance)
            passage_terms = lexical_terms(chunk.text)
            lexical_score = (
                len(lexical_query & passage_terms) / len(lexical_query)
                if lexical_query
                else 0.0
            )
            score = max(semantic_score, lexical_score)
            if semantic_score < cutoff and lexical_score < 0.34:
                continue
            previous = candidates.get(chunk.id)
            if previous is None or score > previous[2]:
                candidates[chunk.id] = (chunk, document, score)

        ranked = sorted(candidates.values(), key=lambda row: row[2], reverse=True)
        for chunk, document, score in ranked[:top_k]:
            passages.append(
                Passage(
                    chunk_id=chunk.id,
                    document_id=document.id,
                    document_name=document.filename,
                    page_number=chunk.page_number,
                    text=chunk.text,
                    score=score,
                )
            )
            if len(passages) >= top_k:
                break
        return passages, await self._stats(embedder=embedder)

    async def document_passages(self, filename_term: str) -> list[Passage]:
        """Return active indexed chunks from a policy document matching a topic."""
        async with session_scope() as session:
            rows = (
                await session.execute(
                    select(DocumentChunk, UploadedDocument)
                    .join(
                        UploadedDocument,
                        UploadedDocument.id == DocumentChunk.document_id,
                    )
                    .where(
                        UploadedDocument.status == "INDEXED",
                        UploadedDocument.superseded_by.is_(None),
                        UploadedDocument.filename.ilike(f"%{filename_term}%"),
                    )
                    .order_by(
                        UploadedDocument.created_at.desc(),
                        DocumentChunk.chunk_index,
                    )
                    .limit(100)
                )
            ).all()

        passages: list[Passage] = []
        for chunk, document in rows:
            passages.append(
                Passage(
                    chunk_id=chunk.id,
                    document_id=document.id,
                    document_name=document.filename,
                    page_number=chunk.page_number,
                    text=chunk.text,
                    score=1.0,
                )
            )
        return passages

    async def _stats(self, *, embedder=None) -> dict:
        async with session_scope() as session:
            chunks, documents = (
                await session.execute(
                    select(
                        func.count(DocumentChunk.id),
                        func.count(distinct(DocumentChunk.document_id)),
                    )
                    .join(
                        UploadedDocument,
                        UploadedDocument.id == DocumentChunk.document_id,
                    )
                    .where(
                        DocumentChunk.embedding.is_not(None),
                        UploadedDocument.status == "INDEXED",
                        UploadedDocument.superseded_by.is_(None),
                    )
                )
            ).one()
        embedder = embedder or await self._get_embedder()
        return {
            "chunks": chunks,
            "documents": documents,
            "embedder": embedder.kind,
            "model": self._model_name(embedder),
            "dimension": DIMENSION,
            "store": "postgresql+pgvector",
            "indexed": chunks > 0,
        }

    @staticmethod
    def _model_name(embedder) -> str:
        if embedder.kind == "sentence":
            return settings.embedding_model
        return f"hash-{DIMENSION}"

    async def stats(self) -> dict:
        await self.ensure_index()
        return await self._stats()


rag_service = RagService()
