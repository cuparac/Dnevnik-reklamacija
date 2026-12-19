"""Server – isto kao lokalna 0007: pročitana obaveštenja po korisniku (ADR-039)

Uloga aplikacije čita i upisuje samo zapise prijavljenog korisnika u njegovoj firmi (RLS), pa i
sinhronizacija na računar šalje samo njegove.

Revision ID: s0009
Revises: s0008

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 's0009'
down_revision: str | None = 's0008'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

APP_ROLE = "dnevnik_app"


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
    op.execute(f"""
        GRANT SELECT, INSERT ON notification_reads TO {APP_ROLE};
        ALTER TABLE notification_reads ENABLE ROW LEVEL SECURITY;
        CREATE POLICY korisnik ON notification_reads
            USING (tenant_id = app_tenant() AND user_id = app_user())
            WITH CHECK (tenant_id = app_tenant() AND user_id = app_user());
        CREATE TRIGGER notification_reads_sync AFTER INSERT OR UPDATE OR DELETE ON notification_reads
            FOR EACH ROW EXECUTE FUNCTION sync_log();
    """)


def downgrade() -> None:
    raise NotImplementedError("Vraćanje šeme unazad nije podržano – koristite rezervnu kopiju.")
