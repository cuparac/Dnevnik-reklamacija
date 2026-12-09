"""Serverska šema: migracije, početni podaci, RLS po firmi, nepromenljive tabele, evidencija."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, ProgrammingError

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
        assert {r.code for r in s.scalars(select(Role))} == {"tenant_admin", "manager", "operator", "read_only"}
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
