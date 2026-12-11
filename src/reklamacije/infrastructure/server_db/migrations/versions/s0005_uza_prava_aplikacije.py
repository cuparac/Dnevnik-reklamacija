"""Uža prava uloge aplikacije nad zajedničkim tabelama (bezbednosni pregled Faze 7).

Uloga ``dnevnik_app`` (podaci firmi, RLS) imala je puna prava nad tabelama bez kolone firme, pa ih
RLS nije štitio: korisnici (heš lozinke, oznaka vlasnika platforme), firme, podešavanja, praznici,
zakonska pravila, uloge. Servisi to nisu koristili, ali greška u servisu ne bi bila zaustavljena u
bazi. Sada:

* zakonska pravila, uloge, ovlašćenja, firme – samo čitanje (menjaju ih migracije i sistemska veza);
  firma vidi samo svoj zapis u ``tenants``;
* korisnici – čitanje; dodavanje bez oznake vlasnika platforme; izmena samo lozinke i brojača
  neuspelih prijava, samo sopstvenog naloga ili člana svoje firme (ne vlasnika platforme); bez brisanja;
* podešavanja (``app_meta``) – samo ključevi svoje firme (``<firma>:<ključ>``);
* praznici – čitanje svima; izmena samo bez firme (vlasnik platforme, ADR-029);
* ``devices``, ``sync_state`` (samo lokalni program) – bez prava.

Sistemska veza (vlasnik šeme) ne podleže RLS-u i radi kao i ranije.

Revision ID: s0005
Revises: s0004
"""
from collections.abc import Sequence

from alembic import op

revision: str = 's0005'
down_revision: str | None = 's0004'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

APP_ROLE = "dnevnik_app"
_MY_KEY = "key LIKE replace(app_tenant()::text, '-', '') || ':%'"


def upgrade() -> None:
    op.execute(f"""
        REVOKE INSERT, UPDATE, DELETE ON legal_rules, roles, permissions, role_permissions, tenants FROM {APP_ROLE};
        REVOKE ALL ON devices, sync_state FROM {APP_ROLE};

        ALTER TABLE tenants ENABLE ROW LEVEL SECURITY;
        CREATE POLICY firma ON tenants FOR SELECT USING (id = app_tenant());

        REVOKE UPDATE, DELETE ON users FROM {APP_ROLE};
        GRANT UPDATE (password_hash, failed_logins, locked_until, updated_at, updated_by, version)
            ON users TO {APP_ROLE};
        ALTER TABLE users ENABLE ROW LEVEL SECURITY;
        CREATE POLICY citanje ON users FOR SELECT USING (true);
        CREATE POLICY dodavanje ON users FOR INSERT WITH CHECK (NOT is_platform_owner);
        CREATE POLICY izmena ON users FOR UPDATE USING (
            id = app_user() OR (NOT is_platform_owner AND EXISTS (
                SELECT 1 FROM tenant_users tu WHERE tu.user_id = users.id AND tu.tenant_id = app_tenant())));

        REVOKE DELETE ON app_meta FROM {APP_ROLE};
        ALTER TABLE app_meta ENABLE ROW LEVEL SECURITY;
        CREATE POLICY firma ON app_meta USING ({_MY_KEY}) WITH CHECK ({_MY_KEY});

        ALTER TABLE holidays ENABLE ROW LEVEL SECURITY;
        CREATE POLICY citanje ON holidays FOR SELECT USING (true);
        CREATE POLICY vlasnik_dodaje ON holidays FOR INSERT WITH CHECK (app_tenant() IS NULL);
        CREATE POLICY vlasnik_menja ON holidays FOR UPDATE USING (app_tenant() IS NULL);
        CREATE POLICY vlasnik_brise ON holidays FOR DELETE USING (app_tenant() IS NULL);
    """)


def downgrade() -> None:
    raise NotImplementedError("Vraćanje šeme unazad nije podržano – koristite rezervnu kopiju.")
