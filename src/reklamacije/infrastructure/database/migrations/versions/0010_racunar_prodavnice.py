"""računar određen za unos reklamacija prodavnice, i bez veze (ADR-045)

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-20
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0010'
down_revision: str | None = '0009'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("stores", sa.Column("device_id", sa.Uuid(), nullable=True))
    op.add_column("stores", sa.Column("device_name", sa.String(length=200), nullable=True))


def downgrade() -> None:
    op.drop_column("stores", "device_name")
    op.drop_column("stores", "device_id")
