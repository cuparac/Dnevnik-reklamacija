"""Izmena i brisanje korisnika firme (ADR-038) – menja ograničenja iz s0005.

Uloga aplikacije sme da menja ime i korisničko ime korisnika svoje firme (postojeća RLS politika
„izmena“: član firme, nije vlasnik platforme) i da briše korisnika koji se nikad nije prijavio i nije
član nijedne druge firme. Članstvo (``tenant_users``) se briše pre naloga; da je korisnik član druge
firme, uloga aplikacije ne vidi (RLS) – zato proveru radi funkcija sa pravima vlasnika šeme, koja
vraća samo da/ne.

Revision ID: s0007
Revises: s0006
"""
from collections.abc import Sequence

from alembic import op

revision: str = 's0007'
down_revision: str | None = 's0006'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

APP_ROLE = "dnevnik_app"


def upgrade() -> None:
    op.execute(f"""
        GRANT UPDATE (username, display_name) ON users TO {APP_ROLE};

        CREATE FUNCTION user_has_other_tenant(uid uuid) RETURNS boolean LANGUAGE sql STABLE
            SECURITY DEFINER SET search_path = public AS
            $$ SELECT EXISTS (SELECT 1 FROM tenant_users tu
                              WHERE tu.user_id = uid AND tu.tenant_id IS DISTINCT FROM app_tenant()) $$;
        REVOKE ALL ON FUNCTION user_has_other_tenant(uuid) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION user_has_other_tenant(uuid) TO {APP_ROLE};

        GRANT DELETE ON users TO {APP_ROLE};
        CREATE POLICY brisanje ON users FOR DELETE USING (
            app_tenant() IS NOT NULL AND NOT is_platform_owner AND last_login_at IS NULL
            AND NOT user_has_other_tenant(id));
    """)


def downgrade() -> None:
    raise NotImplementedError("Vraćanje šeme unazad nije podržano – koristite rezervnu kopiju.")
