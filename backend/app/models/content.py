"""Policy knowledge base: uploaded documents and chunks."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    PrimaryKeyConstraint,
    String,
    Text,
    UniqueConstraint,
    text as sql_text,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from pgvector.sqlalchemy import VECTOR

from app.models.base import Base, TimestampMixin, UUIDMixin
from app.models.enums import DOCUMENT_STATUSES

_doc_status_sql = ", ".join(f"'{s}'" for s in DOCUMENT_STATUSES)


class UploadedDocument(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "uploaded_documents"
    __table_args__ = (
        CheckConstraint(f"status IN ({_doc_status_sql})", name="status_valid"),
        CheckConstraint("size_bytes > 0", name="size_positive"),
        Index("ix_uploaded_documents_status_created_at", "status", "created_at"),
    )

    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    safe_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    stored_path: Mapped[str] = mapped_column(String(500), nullable=False)
    content_type: Mapped[str] = mapped_column(String(120), nullable=False)
    file_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="PENDING")
    error: Mapped[str | None] = mapped_column(Text)
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("customers.id", ondelete="SET NULL")
    )
    page_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    chunk_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    indexed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    superseded_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("uploaded_documents.id", ondelete="SET NULL")
    )

    chunks: Mapped[list["DocumentChunk"]] = relationship(
        back_populates="document", cascade="all, delete-orphan"
    )


class DocumentChunk(UUIDMixin, Base):
    __tablename__ = "document_chunks"
    __table_args__ = (
        UniqueConstraint("document_id", "chunk_index", name="uq_document_chunks_doc_index"),
        Index("ix_document_chunks_document_id", "document_id"),
        Index(
            "ix_document_chunks_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
            postgresql_where=sql_text("embedding IS NOT NULL"),
        ),
    )

    document_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("uploaded_documents.id", ondelete="CASCADE"),
        nullable=False,
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    page_number: Mapped[int | None] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    embedding: Mapped[list[float] | None] = mapped_column(VECTOR(384))
    embedding_model: Mapped[str | None] = mapped_column(String(200))
    word_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    embedding_ref: Mapped[str | None] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default="now()"
    )

    document: Mapped[UploadedDocument] = relationship(back_populates="chunks")


class CustomerRecordEmbedding(Base):
    """Customer-scoped semantic summaries used only to locate live records."""

    __tablename__ = "customer_record_embeddings"
    __table_args__ = (
        PrimaryKeyConstraint(
            "customer_id", "record_type", "record_id", name="pk_customer_record_embeddings"
        ),
        CheckConstraint(
            "record_type IN ('order','payment','refund','return')",
            name="record_type_valid",
        ),
        Index(
            "ix_customer_record_embeddings_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
            postgresql_where=sql_text("embedding IS NOT NULL"),
        ),
        Index(
            "ix_customer_record_embeddings_scope",
            "customer_id",
            "record_type",
        ),
    )

    customer_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("customers.id", ondelete="CASCADE"), nullable=False
    )
    record_type: Mapped[str] = mapped_column(String(24), nullable=False)
    record_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    order_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("orders.id", ondelete="CASCADE"), nullable=False
    )
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    embedding: Mapped[list[float] | None] = mapped_column(VECTOR(384))
    embedding_model: Mapped[str | None] = mapped_column(String(200))
