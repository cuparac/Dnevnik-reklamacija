"""šablon izgleda dokumenata po pravnom licu (ADR-025)

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-07
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0003'
down_revision: str | None = '0002'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('business_entities') as b:
        b.add_column(sa.Column('document_style', sa.Text(), nullable=False, server_default=''))


def downgrade() -> None:
    with op.batch_alter_table('business_entities') as b:
        b.drop_column('document_style')
