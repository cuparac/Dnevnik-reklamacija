"""više serijskih brojeva po artiklu (jedan po redu) – duže polje (ADR-026)

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-08
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0004'
down_revision: str | None = '0003'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('complaint_items') as b:
        b.alter_column('serial_number', existing_type=sa.String(length=100), type_=sa.String(length=2000),
                       existing_nullable=False)


def downgrade() -> None:
    # duži zapisi se skraćuju na 100 znakova da bi stara verzija mogla da ih čita
    op.execute("UPDATE complaint_items SET serial_number = substr(serial_number, 1, 100)")
    with op.batch_alter_table('complaint_items') as b:
        b.alter_column('serial_number', existing_type=sa.String(length=2000), type_=sa.String(length=100),
                       existing_nullable=False)
