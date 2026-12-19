"""Server – isto kao lokalna 0008: delatnosti pravnog lica (ADR-041)

Revision ID: s0010
Revises: s0009
Create Date: 2026-12-19
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 's0010'
down_revision: str | None = 's0009'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("business_entities", sa.Column("activities", sa.Text(), nullable=False, server_default=""))


def downgrade() -> None:
    raise NotImplementedError("Vraćanje šeme unazad nije podržano – koristite rezervnu kopiju.")
