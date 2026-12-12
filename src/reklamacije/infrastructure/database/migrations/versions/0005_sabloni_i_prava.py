"""šabloni prava (radna mesta) i pojedinačna prava korisnika (ADR-032)

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-12
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0005'
down_revision: str | None = '0004'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Podaci su SNIMAK u trenutku migracije – namerno ne uvoze kod aplikacije.
NEW_ROLES = [("store_manager", "Poslovođa prodavnice"), ("complaints_officer", "Referent za reklamacije"),
             ("sales_rep", "Komercijalista (veleprodaja)"), ("service", "Magacin / servis"),
             ("accounting", "Knjigovodstvo / kontrola")]
RENAMED = [("manager", "Rukovodilac (direktor, menadžer)"), ("operator", "Prodavac / operater")]
ROLE_PERMS = {
    "tenant_admin": ["catalog"], "manager": ["catalog"], "operator": ["catalog"],
    "store_manager": ["view", "create", "edit", "approve", "export", "catalog"],
    "complaints_officer": ["view", "create", "edit", "approve", "export"],
    "sales_rep": ["view", "create", "edit", "export", "catalog"],
    "service": ["view", "edit"],
    "accounting": ["view", "export"],
}


def _seed() -> None:
    roles = sa.table("roles", sa.column("code", sa.String), sa.column("name", sa.String))
    perms = sa.table("permissions", sa.column("code", sa.String), sa.column("description", sa.String))
    rp = sa.table("role_permissions", sa.column("role_code", sa.String),
                  sa.column("permission_code", sa.String))
    op.bulk_insert(perms, [{"code": "catalog", "description": "Poslovni partneri i artikli"}])
    op.bulk_insert(roles, [{"code": c, "name": n} for c, n in NEW_ROLES])
    for code, name in RENAMED:
        op.execute(roles.update().where(roles.c.code == code).values(name=name))
    op.bulk_insert(rp, [{"role_code": r, "permission_code": p} for r, ps in ROLE_PERMS.items() for p in ps])


def upgrade() -> None:
    with op.batch_alter_table('tenant_users') as b:
        b.add_column(sa.Column('permissions', sa.String(length=200), nullable=True))
    _seed()


def downgrade() -> None:
    # stara verzija ne zna nove šablone ni pojedinačna prava: korisnici dobijaju UŽI stari šablon
    op.execute("UPDATE tenant_users SET role_code = 'read_only' WHERE role_code = 'accounting'")
    op.execute("UPDATE tenant_users SET role_code = 'operator' WHERE role_code IN "
               "('store_manager', 'complaints_officer', 'sales_rep', 'service')")
    op.execute("DELETE FROM role_permissions WHERE permission_code = 'catalog' OR role_code IN "
               "('store_manager', 'complaints_officer', 'sales_rep', 'service', 'accounting')")
    op.execute("DELETE FROM roles WHERE code IN "
               "('store_manager', 'complaints_officer', 'sales_rep', 'service', 'accounting')")
    op.execute("DELETE FROM permissions WHERE code = 'catalog'")
    op.execute("UPDATE roles SET name = 'Rukovodilac' WHERE code = 'manager'")
    op.execute("UPDATE roles SET name = 'Operater' WHERE code = 'operator'")
    with op.batch_alter_table('tenant_users') as b:
        b.drop_column('permissions')
