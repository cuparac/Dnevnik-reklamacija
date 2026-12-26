"""Vrsta uređaja: računar, telefon (veb), telefon (aplikacija) (ADR-050)

Revision ID: s0014
Revises: s0013
Create Date: 2026-12-27
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 's0014'
down_revision: str | None = 's0013'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("server_devices", sa.Column("kind", sa.String(12), nullable=False, server_default="racunar"))
    op.create_check_constraint("ck_server_device_kind", "server_devices", "kind IN ('racunar', 'veb', 'aplikacija')")
    conn = op.get_bind()
    # telefoni odobreni u izmeni 13: vrsta je bila samo u opisu sistema, a „Telefon – “ u nazivu
    for kind, mark in (("veb", "%(pregledač)"), ("aplikacija", "%(aplikacija)")):
        conn.execute(sa.text("UPDATE server_devices SET kind = :k, name = substr(name, length('Telefon – ') + 1) "
                             "WHERE os LIKE :m AND name LIKE 'Telefon – _%'"), {"k": kind, "m": mark})


def downgrade() -> None:
    raise NotImplementedError("Vraćanje šeme unazad nije podržano – koristite rezervnu kopiju.")
