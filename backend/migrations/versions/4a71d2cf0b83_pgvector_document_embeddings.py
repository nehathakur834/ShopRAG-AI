"""Store policy embeddings in PostgreSQL with pgvector.

Revision ID: 4a71d2cf0b83
Revises: 9f2c1d7b4a10
Create Date: 2026-12-02 12:00:00.000000
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import VECTOR

revision = "4a71d2cf0b83"
down_revision = "9f2c1d7b4a10"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.add_column("document_chunks", sa.Column("embedding", VECTOR(384), nullable=True))
    op.add_column("document_chunks", sa.Column("embedding_model", sa.String(length=200)))
    op.execute(
        "CREATE INDEX ix_document_chunks_embedding_hnsw "
        "ON document_chunks USING hnsw (embedding vector_cosine_ops) "
        "WHERE embedding IS NOT NULL"
    )


def downgrade() -> None:
    op.drop_index("ix_document_chunks_embedding_hnsw", table_name="document_chunks")
    op.drop_column("document_chunks", "embedding_model")
    op.drop_column("document_chunks", "embedding")
    # Keep the extension installed; other tables may use it independently.
