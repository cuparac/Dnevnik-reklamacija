"""Server – isto kao lokalna 0006: nalog prodavnice sa prodavcima i slanje robe na pregled (ADR-038)

Kolone se dodaju bez ponovnog pravljenja tabela (ALTER TABLE ADD COLUMN): istorija statusa ima okidače
koji zabranjuju izmene, a ponovno pravljenje tabele bi ih uklonilo.

Revision ID: s0008
Revises: s0007

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 's0008'
down_revision: str | None = 's0007'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

COLUMNS = [
    ("tenant_users", sa.Column("sellers", sa.Text(), nullable=True)),
    ("complaints", sa.Column("seller_name", sa.String(length=200), nullable=True)),
    ("complaints", sa.Column("inspection_place", sa.String(length=200), nullable=True)),
    ("complaints", sa.Column("inspection_sent_on", sa.Date(), nullable=True)),
    ("complaints", sa.Column("inspection_returned_on", sa.Date(), nullable=True)),
    ("complaint_status_history", sa.Column("seller_name", sa.String(length=200), nullable=True)),
    # samo server: izabrani prodavac važi za sesiju (prijavu) – server ga dodaje u prava svakog zahteva
    ("api_sessions", sa.Column("seller_name", sa.String(length=200), nullable=True)),
]


def upgrade() -> None:
    for table, column in COLUMNS:
        op.add_column(table, column)


def downgrade() -> None:
    raise NotImplementedError("Vraćanje šeme unazad nije podržano – koristite rezervnu kopiju.")
