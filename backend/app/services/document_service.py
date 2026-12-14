"""Admin policy document ingestion and indexing status."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import uuid
from pathlib import Path

import anyio
from fastapi import UploadFile
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.errors import ConflictError, NotFoundError, ValidationError
from app.core.utils import now_utc, safe_filename
from app.database.session import session_scope
from app.models import DocumentChunk, UploadedDocument
from app.rag.chunk import chunk_pages
from app.rag.extract import ExtractionError, extract_pages, validate_upload
from app.rag.service import rag_service
from app.services import audit

logger = logging.getLogger(__name__)

CHUNK_READ_SIZE = 1024 * 1024


def document_out(doc: UploadedDocument, deduplicated: bool = False) -> dict:
    return {
        "id": doc.id,
        "filename": doc.filename,
        "content_type": doc.content_type,
        "size_bytes": doc.size_bytes,
        "status": doc.status,
        "version": doc.version,
        "page_count": doc.page_count,
        "chunk_count": doc.chunk_count,
        "error": doc.error,
        "indexed_at": doc.indexed_at,
        "created_at": doc.created_at,
        "deduplicated": deduplicated,
    }


async def save_upload(
    session: AsyncSession, admin, upload: UploadFile, ip_address: str | None = None
) -> dict:
    filename = safe_filename(upload.filename or "document")
    data = bytearray()
    limit = settings.max_upload_mb * 1024 * 1024
    while True:
        read = await upload.read(CHUNK_READ_SIZE)
        if not read:
            break
        data.extend(read)
        if len(data) > limit:
            raise ValidationError(
                f"File exceeds the {settings.max_upload_mb} MB limit",
                code="document_too_large",
            )
    payload = bytes(data)
    ext = validate_upload(filename, upload.content_type, payload)

    digest = hashlib.sha256(payload).hexdigest()
    existing = (
        await session.execute(
            select(UploadedDocument).where(UploadedDocument.file_hash == digest)
        )
    ).scalar_one_or_none()
    if existing is not None:
        return document_out(existing, deduplicated=True)

    settings.ensure_runtime_dirs()
    stored_name = f"{digest[:12]}_{filename}"
    stored_path = settings.upload_path / stored_name
    await anyio.to_thread.run_sync(stored_path.write_bytes, payload)

    doc = UploadedDocument(
        filename=filename,
        safe_filename=stored_name,
        stored_path=str(stored_path),
        content_type=(upload.content_type or "application/octet-stream")[:120],
        file_hash=digest,
        size_bytes=len(payload),
        version=1,
        status="PENDING",
        uploaded_by=admin.id,
    )
    session.add(doc)
    await audit.record(
        session,
        actor_id=admin.id,
        actor_role=admin.role,
        action="document.uploaded",
        resource_type="uploaded_document",
        resource_id=str(doc.id),
        ip_address=ip_address,
        meta={"filename": filename, "size": len(payload), "ext": ext},
    )
    await session.commit()

    # Index in the background so the HTTP request returns quickly.
    asyncio.create_task(index_document_task(doc.id))
    return {**document_out(doc), "message": "Upload accepted and queued for indexing."}


async def index_document_task(
    document_id: uuid.UUID, *, rebuild_vectors: bool = True
) -> None:
    try:
        async with session_scope() as session:
            doc = await session.get(UploadedDocument, document_id)
            if doc is None:
                return
            doc.status = "INDEXING"
            doc.error = None
    except Exception as exc:  # noqa: BLE001
        logger.exception("Failed to mark document %s indexing: %s", document_id, exc)
        return

    try:
        async with session_scope() as session:
            doc = await session.get(UploadedDocument, document_id)
            if doc is None:
                return
            ext = Path(doc.safe_filename).suffix.lower()
            pages = await anyio.to_thread.run_sync(
                extract_pages, Path(doc.stored_path), ext
            )
            chunks = chunk_pages(
                pages,
                chunk_words=settings.rag_chunk_words,
                overlap=settings.rag_chunk_overlap,
            )
            if not chunks:
                raise ExtractionError("No indexable text found", code="empty_document")

            await session.execute(
                delete(DocumentChunk).where(DocumentChunk.document_id == doc.id)
            )
            for chunk in chunks:
                session.add(
                    DocumentChunk(
                        document_id=doc.id,
                        chunk_index=chunk.index,
                        page_number=chunk.page_number,
                        text=chunk.text,
                        word_count=chunk.word_count,
                    )
                )
            doc.page_count = max(
                (p.page_number or 0) for p in pages
            ) if pages else 0
            doc.chunk_count = len(chunks)
            doc.status = "INDEXED"
            doc.indexed_at = now_utc()
            doc.error = None
        if rebuild_vectors:
            await rag_service.rebuild()
        logger.info("Indexed document %s (%s chunks)", document_id, len(chunks))
    except Exception as exc:  # noqa: BLE001
        logger.warning("Document %s indexing failed: %s", document_id, exc)
        try:
            async with session_scope() as session:
                doc = await session.get(UploadedDocument, document_id)
                if doc is not None:
                    doc.status = "FAILED"
                    doc.error = str(exc)[:500]
        except Exception:  # noqa: BLE001
            logger.exception("Could not persist indexing failure for %s", document_id)


async def list_documents(session: AsyncSession) -> dict:
    docs = (
        (
            await session.execute(
                select(UploadedDocument).order_by(UploadedDocument.created_at.desc()).limit(100)
            )
        )
        .scalars()
        .all()
    )
    return {
        "items": [document_out(d) for d in docs],
        "index": await rag_service.stats(),
    }


async def delete_document(
    session: AsyncSession, admin, document_id: uuid.UUID, ip_address: str | None = None
) -> dict:
    doc = await session.get(UploadedDocument, document_id)
    if doc is None:
        raise NotFoundError("Document not found", code="document_not_found")

    stored_path = Path(doc.stored_path) if doc.stored_path else None
    filename = doc.filename
    await session.execute(
        delete(DocumentChunk).where(DocumentChunk.document_id == doc.id)
    )
    await audit.record(
        session,
        actor_id=admin.id,
        actor_role=admin.role,
        action="document.deleted",
        resource_type="uploaded_document",
        resource_id=str(doc.id),
        ip_address=ip_address,
        meta={"filename": filename},
    )
    await session.delete(doc)
    await session.commit()

    # Remove the stored file and rebuild PostgreSQL embeddings so stale vectors disappear.
    if stored_path is not None:
        try:
            await anyio.to_thread.run_sync(stored_path.unlink, True)
        except OSError as exc:  # pragma: no cover - filesystem edge case
            logger.warning("Could not remove stored document %s: %s", stored_path, exc)
    stats = await rag_service.rebuild()
    return {
        "message": "Document removed and the PostgreSQL vector index rebuilt.",
        "document_id": doc.id,
        "deleted": True,
        **stats,
    }


async def reindex(
    session: AsyncSession, admin, document_id: uuid.UUID | None, ip_address: str | None = None
) -> dict:
    if document_id is not None:
        doc = await session.get(UploadedDocument, document_id)
        if doc is None:
            raise NotFoundError("Document not found", code="document_not_found")
        doc.status = "PENDING"
        await audit.record(
            session,
            actor_id=admin.id,
            actor_role=admin.role,
            action="document.reindex_requested",
            resource_type="uploaded_document",
            resource_id=str(doc.id),
            ip_address=ip_address,
        )
        await session.commit()
        asyncio.create_task(index_document_task(doc.id))
        return {"message": "Document reindexing queued.", "document_id": doc.id}

    document_ids = (
        await session.execute(
            select(UploadedDocument.id)
            .where(
                UploadedDocument.status == "INDEXED",
                UploadedDocument.superseded_by.is_(None),
            )
            .order_by(UploadedDocument.filename)
        )
    ).scalars().all()
    for current_id in document_ids:
        await index_document_task(current_id, rebuild_vectors=False)

    stats = await rag_service.rebuild()
    return {
        "message": "Policy chunks and PostgreSQL vector embeddings rebuilt from indexed documents.",
        **stats,
    }
