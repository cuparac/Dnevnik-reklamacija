"""pročitana obaveštenja po korisniku (ADR-039)

Staro zajedničko ``notifications.read_at`` se više ne koristi: ne zna se ko je pročitao, pa se posle
nadogradnje još aktivni podsetnici svakome prikažu ponovo, dok ih sam ne pročita.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-19
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0007'
down_revision: str | None = '0006'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "notification_reads",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("complaint_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=40), nullable=False),
        sa.Column("remind_on", sa.Date(), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id", "complaint_id"], ["complaints.tenant_id", "complaints.id"],
                                name="fk_notif_read_complaint"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "complaint_id", "kind", "remind_on", name="uq_notification_read"),
    )


def downgrade() -> None:
    op.drop_table("notification_reads")
