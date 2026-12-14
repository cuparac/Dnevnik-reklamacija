"""Serverska šema: migracije, početni podaci, RLS po firmi, nepromenljive tabele, evidencija."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, ProgrammingError

from reklamacije.core.security.permissions import Role as RoleEnum
from reklamacije.core.services.audit import AuditService, record
from reklamacije.infrastructure.database.models import BusinessEntity, LegalRule, Role, Tenant
from reklamacije.infrastructure.server_db.migrate import current_revision, head_revision
from reklamacije.infrastructure.server_db.store import request_context


def _tenant_with_entity(s, name: str) -> uuid.UUID:  # noqa: ANN001
    t = Tenant(name=name)
    s.add(t)
    s.flush()
    s.add(BusinessEntity(tenant_id=t.id, name=f"{name} d.o.o.", pib="100000001", maticni_broj="12345678",
                         address="Ulica 1", city="Beograd"))
    return t.id


def test_migration_creates_schema_with_seed(server_db):
    assert current_revision(server_db.system.engine) == head_revision()
    with server_db.system.session() as s:
        assert {r.code for r in s.scalars(select(Role))} == {r.value for r in RoleEnum}  # ADR-032
        assert s.scalar(select(LegalRule.days).where(LegalRule.code == "ZZP2026_ODGOVOR")) == 8


def test_row_level_security_isolates_tenants(server_db):
    with server_db.system.session() as s, s.begin():
        a, b = _tenant_with_entity(s, "Firma A"), _tenant_with_entity(s, "Firma B")
    with request_context(a, None), server_db.data.session() as s:
        assert [e.name for e in s.scalars(select(BusinessEntity))] == ["Firma A d.o.o."]
    with request_context(b, None), server_db.data.session() as s:
        assert [e.name for e in s.scalars(select(BusinessEntity))] == ["Firma B d.o.o."]
    with request_context(None, None), server_db.data.session() as s:  # bez firme – ništa
        assert list(s.scalars(select(BusinessEntity))) == []
    with request_context(a, None), server_db.data.session() as s, pytest.raises(ProgrammingError):
        with s.begin():  # upis za drugu firmu odbija sama baza
            s.add(BusinessEntity(tenant_id=b, name="Uljez", pib="1", maticni_broj="1", address="x", city="x"))


def test_app_role_cannot_touch_server_tables_or_bypass(server_db):
    with server_db.data.session() as s, pytest.raises(ProgrammingError):
        s.execute(text("SELECT count(*) FROM api_sessions"))
    with server_db.data.session() as s:
        assert s.execute(text("SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = current_user"
                              )).scalar_one() is False


def test_app_role_cannot_change_shared_tables(server_db):
    """s0005: zajedničke tabele (bez kolone firme) baza štiti i kada bi servis pogrešio."""
    from datetime import date

    from reklamacije.infrastructure.database.models import AppMeta, Holiday, TenantUser, User

    def denied(tid, uid, sql, **params):  # noqa: ANN001, ANN202
        with request_context(tid, uid), server_db.data.session() as s, \
                pytest.raises(ProgrammingError, match="permission denied|row-level security"):
            with s.begin():
                s.execute(text(sql), params)

    def affected(tid, uid, sql, **params) -> int:  # noqa: ANN001
        with request_context(tid, uid), server_db.data.session() as s, s.begin():
            return s.execute(text(sql), params).rowcount

    with server_db.system.session() as s, s.begin():
        a, b = _tenant_with_entity(s, "Firma A"), _tenant_with_entity(s, "Firma B")
        owner = User(username="vlasnik", display_name="V", password_hash="x", is_platform_owner=True)
        ua = User(username="ana", display_name="A", password_hash="x")
        ub = User(username="boris", display_name="B", password_hash="x")
        s.add_all([owner, ua, ub])
        s.flush()
        s.add_all([TenantUser(tenant_id=a, user_id=ua.id, role_code="tenant_admin"),
                   TenantUser(tenant_id=b, user_id=ub.id, role_code="tenant_admin"),
                   AppMeta(key=f"{b.hex}:tajna", value="b"), AppMeta(key="prilozi_provera", value="k"),
                   Holiday(day=date(2026, 12, 25), name="Probni praznik")])
        owner_id, ua_id, ub_id = owner.id, ua.id, ub.id

    # korisnici: bez oznake vlasnika, bez tuđih naloga; brisanje (s0007, ADR-038) samo nikad prijavljenog
    # korisnika koji nije član druge firme
    denied(a, ua_id, "UPDATE users SET is_platform_owner = true WHERE id = :u", u=ua_id)
    denied(a, ua_id, "UPDATE users SET last_login_at = NULL WHERE id = :u", u=ua_id)
    assert affected(a, ua_id, "DELETE FROM users WHERE id = :u", u=ub_id) == 0  # član druge firme
    assert affected(a, ua_id, "DELETE FROM users WHERE id = :u", u=owner_id) == 0
    assert affected(a, ua_id, "UPDATE users SET username = 'x1' WHERE id = :u", u=ub_id) == 0
    assert affected(a, ua_id, "UPDATE users SET display_name = 'Ana A.' WHERE id = :u", u=ua_id) == 1
    with server_db.system.session() as s, s.begin():
        used, fresh = (User(username="radio", display_name="R", password_hash="x"),
                       User(username="greska", display_name="G", password_hash="x"))
        s.add_all([used, fresh])
        s.flush()
        used.last_login_at = s.execute(text("SELECT now()")).scalar_one()
        s.add_all([TenantUser(tenant_id=a, user_id=used.id, role_code="operator"),
                   TenantUser(tenant_id=a, user_id=fresh.id, role_code="operator")])
        used_id, fresh_id = used.id, fresh.id
    assert affected(a, ua_id, "DELETE FROM tenant_users WHERE user_id = :u", u=used_id) == 1
    assert affected(a, ua_id, "DELETE FROM users WHERE id = :u", u=used_id) == 0  # prijavljivao se
    assert affected(a, ua_id, "DELETE FROM tenant_users WHERE user_id = :u", u=fresh_id) == 1
    assert affected(b, ub_id, "DELETE FROM users WHERE id = :u", u=fresh_id) == 1
    denied(a, ua_id, "INSERT INTO users (id, username, display_name, password_hash, is_platform_owner, is_active, "
                     "failed_logins, created_at, updated_at, version) VALUES (gen_random_uuid(), 'uljez', 'U', 'x', "
                     "true, true, 0, now(), now(), 1)")
    assert affected(a, ua_id, "UPDATE users SET password_hash = 'y' WHERE id = :u", u=ub_id) == 0  # druga firma
    assert affected(a, ua_id, "UPDATE users SET password_hash = 'y' WHERE id = :u", u=owner_id) == 0
    assert affected(a, ua_id, "UPDATE users SET password_hash = 'y' WHERE id = :u", u=ua_id) == 1  # svoj nalog
    # firme, pravila, uloge – samo čitanje; firma vidi samo sebe
    denied(a, ua_id, "UPDATE tenants SET status = 'active'")
    denied(a, ua_id, "UPDATE legal_rules SET days = 1")
    denied(a, ua_id, "INSERT INTO role_permissions (role_code, permission_code) VALUES ('read_only', 'manage_users')")
    with request_context(a, ua_id), server_db.data.session() as s:
        assert [t.name for t in s.scalars(select(Tenant))] == ["Firma A"]
        # podešavanja: samo ključevi svoje firme
        assert s.scalars(select(AppMeta.key)).all() == []
    assert affected(a, ua_id, "UPDATE app_meta SET value = 'z'") == 0
    denied(a, ua_id, "INSERT INTO app_meta (key, value) VALUES ('prilozi_provera2', 'z')")
    denied(a, ua_id, "SELECT count(*) FROM sync_state")
    # praznici: firma ih ne menja (vlasnik platforme – bez firme – može)
    assert affected(a, ua_id, "DELETE FROM holidays") == 0
    denied(a, ua_id, "INSERT INTO holidays (day, name) VALUES ('2026-12-31', 'x')")
    assert affected(None, owner_id, "DELETE FROM holidays") == 1


def test_audit_and_status_history_are_immutable(server_db):
    with server_db.system.session() as s, s.begin():
        record(s, s.execute(text("SELECT now()")).scalar_one(), user_id=None, tenant_id=None,
               action="proba", object_type="test")
    for sql in ("UPDATE audit_logs SET action = 'x'", "DELETE FROM audit_logs", "TRUNCATE audit_logs CASCADE",
                "TRUNCATE complaint_status_history"):  # prazna tabela: red-trigeri se ne okidaju
        with server_db.system.session() as s, pytest.raises(DBAPIError, match="ne sme menjati"):
            s.execute(text(sql))


def test_audit_chain_spans_tenants_under_rls(server_db):
    """Lanac evidencije je jedan za ceo server, iako RLS firmi ne pokazuje tuđe zapise."""
    from datetime import UTC, datetime

    with server_db.system.session() as s, s.begin():
        a, b = _tenant_with_entity(s, "Firma A"), _tenant_with_entity(s, "Firma B")
    now = datetime(2026, 12, 10, 9, 0, tzinfo=UTC)
    for tid in (a, b, a):
        with request_context(tid, None), server_db.data.session() as s, s.begin():
            record(s, now, user_id=None, tenant_id=tid, action="proba", object_type="test")
    with request_context(a, None), server_db.data.session() as s:
        assert s.execute(text("SELECT count(*) FROM audit_logs")).scalar_one() == 2  # samo svoje
    assert AuditService(server_db.system).verify_chain() == []
