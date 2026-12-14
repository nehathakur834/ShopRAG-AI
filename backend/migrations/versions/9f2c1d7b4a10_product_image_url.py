"""product image url

Revision ID: 9f2c1d7b4a10
Revises: 834048875c1d
Create Date: 2026-12-01 14:00:00.000000

"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "9f2c1d7b4a10"
down_revision = "834048875c1d"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("products", sa.Column("image_url", sa.String(length=300), nullable=True))


def downgrade() -> None:
    op.drop_column("products", "image_url")
