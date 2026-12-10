"""Prilozi na serveru (podfaza 7.3): iste tabele kao lokalna baza priloga, u bazi servera.

Pristupa im samo sistemska veza (uloga aplikacije nema prava) – prilog se čita isključivo kroz
servis, koji prvo pod RLS-om proveri da dokument pripada firmi korisnika.
Napomena: strani ključevi serverskih tabela (s0001) nisu u modelima, pa ih automatsko poređenje
predlaže za brisanje – ovde su namerno izostavljeni.

Revision ID: s0002
Revises: s0001
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 's0002'
down_revision: str | None = 's0001'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('blob_chunks',
                    sa.Column('blob_id', sa.Uuid(), nullable=False),
                    sa.Column('chunk_index', sa.Integer(), nullable=False),
                    sa.Column('data', sa.LargeBinary(), nullable=False),
                    sa.PrimaryKeyConstraint('blob_id', 'chunk_index'))
    op.create_table('blobs',
                    sa.Column('id', sa.Uuid(), nullable=False),
                    sa.Column('sha256', sa.String(length=64), nullable=False),
                    sa.Column('size', sa.Integer(), nullable=False),
                    sa.Column('chunks', sa.Integer(), nullable=False),
                    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
                    sa.PrimaryKeyConstraint('id'))
    # odloženo do kraja transakcije: blokovi i zapis priloga upisuju se u istoj transakciji, redom
    # koji bira ORM
    op.create_foreign_key("fk_chunk_blob", "blob_chunks", "blobs", ["blob_id"], ["id"],
                          deferrable=True, initially="DEFERRED")


def downgrade() -> None:
    raise NotImplementedError("Vraćanje šeme unazad nije podržano – koristite rezervnu kopiju.")
