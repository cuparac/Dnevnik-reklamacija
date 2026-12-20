"""Server – isto kao lokalna 0011: rok koji ističe u neradni dan (ADR-046)

Revision ID: s0013
Revises: s0012
Create Date: 2026-12-20
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 's0013'
down_revision: str | None = 's0012'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


NOTE = ("Rok počinje narednog dana, računaju se kalendarski dani (N1, N2). Ako ističe u nedelju ili na praznik, pomera se na "
        "prvi naredni radni dan (N3 – advokat 20.12.2026; ZOO čl. 77). Ostale pretpostavke čekaju pravnu proveru "
        "(docs/legal/ZAKONSKI-ROKOVI.md).")


def upgrade() -> None:
    conn = op.get_bind()
    conn.execute(sa.text("UPDATE legal_rules SET shift_if_nonworking = :yes, note = :note WHERE code LIKE 'ZZP2026%'"),
                 {"yes": True, "note": NOTE})
    # Rokovi postojećih reklamacija: preračunava ih program posle migracije (SettingsService.apply_changed_rules).
    if conn.execute(sa.text("SELECT 1 FROM complaints LIMIT 1")).first() is not None:
        conn.execute(sa.text("INSERT INTO app_meta (key, value) VALUES ('pravila_rokova_promenjena', '1')"))


def downgrade() -> None:
    raise NotImplementedError("Vraćanje šeme unazad nije podržano – koristite rezervnu kopiju.")
