"""Šabloni prava (radna mesta) i pojedinačna prava korisnika (ADR-032) – isto kao lokalna 0005.

Kolona tenant_users.permissions (NULL = prava šablona). Uloga aplikacije već ima prava nad
``tenant_users`` (RLS po firmi), a okidač dnevnika izmena prenosi izmenu na računare.

Revision ID: s0006
Revises: s0005
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 's0006'
down_revision: str | None = 's0005'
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
    op.add_column('tenant_users', sa.Column('permissions', sa.String(length=200), nullable=True))
    _seed()


def downgrade() -> None:
    raise NotImplementedError("Vraćanje šeme unazad nije podržano – koristite rezervnu kopiju.")
