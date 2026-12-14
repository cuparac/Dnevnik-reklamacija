"""nalog prodavnice sa prodavcima i slanje robe na pregled (ADR-038)

Kolone se dodaju bez ponovnog pravljenja tabela (ALTER TABLE ADD COLUMN): istorija statusa ima okidače
koji zabranjuju izmene, a ponovno pravljenje tabele bi ih uklonilo.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-14
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0006'
down_revision: str | None = '0005'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

COLUMNS = [
    ("tenant_users", sa.Column("sellers", sa.Text(), nullable=True)),
    ("complaints", sa.Column("seller_name", sa.String(length=200), nullable=True)),
    ("complaints", sa.Column("inspection_place", sa.String(length=200), nullable=True)),
    ("complaints", sa.Column("inspection_sent_on", sa.Date(), nullable=True)),
    ("complaints", sa.Column("inspection_returned_on", sa.Date(), nullable=True)),
    ("complaint_status_history", sa.Column("seller_name", sa.String(length=200), nullable=True)),
]


def upgrade() -> None:
    for table, column in COLUMNS:
        op.add_column(table, column)


def downgrade() -> None:
    # bez ponovnog pravljenja tabela (okidači istorije ostaju); SQLite ≥ 3.35 briše kolonu direktno
    for table, column in reversed(COLUMNS):
        op.execute(f"ALTER TABLE {table} DROP COLUMN {column.name}")
