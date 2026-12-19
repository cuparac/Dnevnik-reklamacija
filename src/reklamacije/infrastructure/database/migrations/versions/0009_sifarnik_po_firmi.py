"""artikli i poslovni partneri pripadaju pravnom licu (ADR-042)

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-19
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0009'
down_revision: str | None = '0008'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# jedno pravno lice u firmi: sve pripada njemu; više njih: ostaje zajedničko (program ne pogađa čije je)
ASSIGN = """
    UPDATE {table} SET business_entity_id = (SELECT e.id FROM business_entities e WHERE e.tenant_id = {table}.tenant_id)
    WHERE {where} (SELECT count(*) FROM business_entities e WHERE e.tenant_id = {table}.tenant_id) = 1
"""


# Alembic pri ponovnom pravljenju tabele ne prenosi CHECK ograničenja – navode se izričito
CHECKS = {"customers": [sa.CheckConstraint("kind IN ('person','company')", name="ck_customer_kind")], "products": []}
KEYS = {"customers": "fk_customer_entity", "products": "fk_product_entity"}


def upgrade() -> None:
    for table, key in KEYS.items():
        with op.batch_alter_table(table, table_args=CHECKS[table]) as b:
            b.add_column(sa.Column("business_entity_id", sa.Uuid(), nullable=True))
            b.create_foreign_key(key, "business_entities", ["tenant_id", "business_entity_id"], ["tenant_id", "id"])
    op.execute(ASSIGN.format(table="products", where=""))
    op.execute(ASSIGN.format(table="customers", where="kind = 'company' AND"))


def downgrade() -> None:
    for table, key in KEYS.items():
        with op.batch_alter_table(table, table_args=CHECKS[table]) as b:
            b.drop_constraint(key, type_="foreignkey")
            b.drop_column("business_entity_id")
