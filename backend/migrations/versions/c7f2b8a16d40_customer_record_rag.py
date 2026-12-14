"""Add owner-scoped vector index for customer order records.

Revision ID: c7f2b8a16d40
Revises: b8c2f71d6a90
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import VECTOR

revision = "c7f2b8a16d40"
down_revision = "b8c2f71d6a90"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "customer_record_embeddings",
        sa.Column("customer_id", sa.UUID(), nullable=False),
        sa.Column("record_type", sa.String(length=24), nullable=False),
        sa.Column("record_id", sa.UUID(), nullable=False),
        sa.Column("order_id", sa.UUID(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("embedding", VECTOR(384), nullable=True),
        sa.Column("embedding_model", sa.String(length=200), nullable=True),
        sa.ForeignKeyConstraint(["customer_id"], ["customers.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint(
            "customer_id", "record_type", "record_id",
            name="pk_customer_record_embeddings",
        ),
        sa.CheckConstraint(
            "record_type IN ('order','payment','refund','return')",
            name="record_type_valid",
        ),
    )
    op.create_index(
        "ix_customer_record_embeddings_hnsw",  
        "customer_record_embeddings",
        ["embedding"],
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
        postgresql_where=sa.text("embedding IS NOT NULL"),
    )
    op.create_index(
        "ix_customer_record_embeddings_scope",
        "customer_record_embeddings",
        ["customer_id", "record_type"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_customer_record_embeddings_scope", table_name="customer_record_embeddings"
    )
    op.drop_index(
        "ix_customer_record_embeddings_hnsw", table_name="customer_record_embeddings"
    )
    op.drop_table("customer_record_embeddings")
