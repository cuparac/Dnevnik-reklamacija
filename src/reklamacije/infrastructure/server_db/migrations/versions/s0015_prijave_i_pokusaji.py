"""Prijave i pokušaji prijave sa IP adresom (ADR-053)

Revision ID: s0015
Revises: s0014
Create Date: 2026-12-27
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 's0015'
down_revision: str | None = 's0014'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # samo sistemska veza servera: uloga aplikacije (dnevnik_app) ne dobija nikakva prava na ovu tabelu
    op.create_table(
        "access_log",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=True),
        sa.Column("event", sa.String(20), nullable=False),
        sa.Column("reason", sa.String(20), nullable=False),
        sa.Column("ip", sa.String(45), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("name_hint", sa.String(80), nullable=False),
        sa.Column("device_id", sa.Uuid(), nullable=True),
        sa.Column("device_name", sa.String(200), nullable=False),
        sa.Column("device_kind", sa.String(12), nullable=False),
        sa.Column("first_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("count", sa.Integer(), nullable=False),
    )
    op.create_index("ix_access_log_last", "access_log", ["last_at"])


def downgrade() -> None:
    raise NotImplementedError("Vraćanje šeme unazad nije podržano – koristite rezervnu kopiju.")
