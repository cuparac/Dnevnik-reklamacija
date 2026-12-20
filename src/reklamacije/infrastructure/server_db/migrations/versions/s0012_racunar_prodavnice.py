"""Server – isto kao lokalna 0010: računar određen za unos reklamacija prodavnice (ADR-045)

Revision ID: s0012
Revises: s0011
Create Date: 2026-12-20
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 's0012'
down_revision: str | None = 's0011'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("stores", sa.Column("device_id", sa.Uuid(), nullable=True))
    op.add_column("stores", sa.Column("device_name", sa.String(length=200), nullable=True))


def downgrade() -> None:
    raise NotImplementedError("Vraćanje šeme unazad nije podržano – koristite rezervnu kopiju.")
