"""Dnevnik izmena za lokalnu kopiju na računarima (podfaza 7.4, ADR-028).

Svaki upis, izmena i brisanje u tabelama firme koje program kopira beleži se u ``sync_changes``
(okidač u bazi – ne zavisi od koda servisa). Program traži izmene posle poslednjeg broja koji je
primio (kursor), u delovima, pa prekinut prenos nastavlja tamo gde je stao.

Redosled: okidač uzima isto zaključavanje kao evidencija (``audit.AUDIT_LOCK``) pre dodele broja, pa
se transakcije upisuju redom kojim dobijaju brojeve – program nikad ne preskoči izmenu koja je
potvrđena kasnije sa manjim brojem.

Revision ID: s0003
Revises: s0002
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 's0003'
down_revision: str | None = 's0002'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

APP_ROLE = "dnevnik_app"
AUDIT_LOCK = 7245_0001  # isto kao core/services/audit.py
# Tabele firme koje program drži u lokalnoj kopiji (sve imaju tenant_id i ključ id)
SYNC_TABLES = (
    "business_entities", "stores", "numbering_sequences", "customers", "suppliers", "products",
    "tenant_users", "user_permissions", "complaints", "complaint_items", "complaint_documents",
    "complaint_deadlines", "complaint_status_history", "notifications",
)


def upgrade() -> None:
    op.create_table(
        "sync_changes",
        sa.Column("seq", sa.BigInteger(), sa.Identity(always=True), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("table_name", sa.String(64), nullable=False),
        sa.Column("row_id", sa.Uuid(), nullable=False),
        sa.Column("deleted", sa.Boolean(), nullable=False),
    )
    op.create_index("ix_sync_changes_tenant_seq", "sync_changes", ["tenant_id", "seq"])
    op.execute(f"""
        CREATE FUNCTION sync_log() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
            SET search_path = public AS $$
        BEGIN
            PERFORM pg_advisory_xact_lock({AUDIT_LOCK});
            IF TG_OP = 'DELETE' THEN
                INSERT INTO sync_changes (tenant_id, table_name, row_id, deleted)
                    VALUES (OLD.tenant_id, TG_TABLE_NAME, OLD.id, true);
            ELSE
                INSERT INTO sync_changes (tenant_id, table_name, row_id, deleted)
                    VALUES (NEW.tenant_id, TG_TABLE_NAME, NEW.id, false);
            END IF;
            RETURN NULL;
        END $$;""")
    for table in SYNC_TABLES:
        op.execute(f"CREATE TRIGGER {table}_sync AFTER INSERT OR UPDATE OR DELETE ON {table} "
                   f"FOR EACH ROW EXECUTE FUNCTION sync_log()")
        # postojeći podaci: prvi prenos (kursor 0) ih dobija kao i nove
        op.execute(f"INSERT INTO sync_changes (tenant_id, table_name, row_id, deleted) "
                   f"SELECT tenant_id, '{table}', id, false FROM {table} ORDER BY id")
    # uloga aplikacije: samo čitanje svoje firme; upis isključivo kroz okidač
    op.execute(f"GRANT SELECT ON sync_changes TO {APP_ROLE}")
    op.execute("ALTER TABLE sync_changes ENABLE ROW LEVEL SECURITY")
    op.execute("CREATE POLICY firma ON sync_changes USING (tenant_id = app_tenant())")


def downgrade() -> None:
    raise NotImplementedError("Vraćanje šeme unazad nije podržano – koristite rezervnu kopiju.")
