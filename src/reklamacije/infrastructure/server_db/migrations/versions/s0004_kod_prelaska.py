"""Kod za prelazak firme na server (podfaza 7.5, ADR-028).

Kod za prelazak izdaje vlasnik platforme pre nego što firma postoji na serveru – firma koda se
upisuje tek kada se kod iskoristi (do tada je prazna). Ostali kodovi (poziv, računar) i dalje uvek
pripadaju firmi (provera u kodu servisa).

Revision ID: s0004
Revises: s0003
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 's0004'
down_revision: str | None = 's0003'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column("one_time_codes", "tenant_id", existing_type=sa.Uuid(), nullable=True)
    op.create_check_constraint("ck_otc_tenant", "one_time_codes", "tenant_id IS NOT NULL OR kind = 'prelazak'")


def downgrade() -> None:
    op.drop_constraint("ck_otc_tenant", "one_time_codes", type_="check")
    op.execute("DELETE FROM one_time_codes WHERE tenant_id IS NULL")
    op.alter_column("one_time_codes", "tenant_id", existing_type=sa.Uuid(), nullable=False)
