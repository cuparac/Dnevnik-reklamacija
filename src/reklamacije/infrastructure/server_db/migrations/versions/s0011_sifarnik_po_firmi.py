"""Server – isto kao lokalna 0009: artikli i poslovni partneri pripadaju pravnom licu (ADR-042)

Revision ID: s0011
Revises: s0010
Create Date: 2026-12-19
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 's0011'
down_revision: str | None = 's0010'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# jedno pravno lice u firmi: sve pripada njemu; više njih: ostaje zajedničko (program ne pogađa čije je)
ASSIGN = """
    UPDATE {table} SET business_entity_id = (SELECT e.id FROM business_entities e WHERE e.tenant_id = {table}.tenant_id)
    WHERE {where} (SELECT count(*) FROM business_entities e WHERE e.tenant_id = {table}.tenant_id) = 1
"""


KEYS = {"customers": "fk_customer_entity", "products": "fk_product_entity"}


def upgrade() -> None:
    for table, key in KEYS.items():
        op.add_column(table, sa.Column("business_entity_id", sa.Uuid(), nullable=True))
        op.create_foreign_key(key, table, "business_entities", ["tenant_id", "business_entity_id"], ["tenant_id", "id"])
    op.execute(ASSIGN.format(table="products", where=""))
    op.execute(ASSIGN.format(table="customers", where="kind = 'company' AND"))


def downgrade() -> None:
    raise NotImplementedError("Vraćanje šeme unazad nije podržano – koristite rezervnu kopiju.")
