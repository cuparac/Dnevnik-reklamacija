"""dokumenti: pismo dokumenata po pravnom licu, način dostavljanja odgovora

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-07
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0002'
down_revision: str | None = '0001'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('business_entities') as b:
        b.add_column(sa.Column('document_script', sa.String(length=10), nullable=False,
                               server_default='latinica'))
    with op.batch_alter_table('complaints') as b:
        b.add_column(sa.Column('response_delivery_method', sa.String(length=30), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('complaints') as b:
        b.drop_column('response_delivery_method')
    with op.batch_alter_table('business_entities') as b:
        b.drop_column('document_script')
