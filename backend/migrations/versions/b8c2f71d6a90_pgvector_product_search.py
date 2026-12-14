"""Add product description embeddings for semantic catalogue search.

Revision ID: b8c2f71d6a90
Revises: 4a71d2cf0b83
Create Date: 2026-12-02 18:00:00.000000
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import VECTOR

revision = "b8c2f71d6a90"
down_revision = "4a71d2cf0b83"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table(
        "product_embeddings",
        sa.Column(
            "product_id",
            sa.UUID(as_uuid=True),
            sa.ForeignKey("products.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("embedding", VECTOR(384), nullable=True),
        sa.Column("embedding_model", sa.String(length=200), nullable=True),
    )
    op.execute(
        "CREATE INDEX ix_product_embeddings_embedding_hnsw "
        "ON product_embeddings USING hnsw (embedding vector_cosine_ops) "
        "WHERE embedding IS NOT NULL"
    )


def downgrade() -> None:
    op.drop_index(
        "ix_product_embeddings_embedding_hnsw", table_name="product_embeddings"
    )
    op.drop_table("product_embeddings")
