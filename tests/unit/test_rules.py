import uuid
from datetime import UTC, datetime, timedelta

import pytest

from reklamacije.core.complaints.status import FINAL, TRANSITIONS, Status, ensure_transition
from reklamacije.core.errors import PermissionDenied, ValidationError
from reklamacije.core.numbering.format import format_number, validate_pattern
from reklamacije.core.security.permissions import Action, AuthContext, Role, Scope
from reklamacije.infrastructure.database.datastore import (
    DataStoreError, format_recovery_key, parse_recovery_key,
)
from reklamacije.infrastructure.security.passwords import hash_password, validate_password, verify_password


# ---- statusi
def test_all_statuses_have_transitions_and_final_are_terminal():
    assert set(TRANSITIONS) == set(Status)
    for s in FINAL:
        assert TRANSITIONS[s] == frozenset()


def test_forbidden_transition():
    ensure_transition(Status.PRIMLJENA, Status.U_OBRADI)
    with pytest.raises(ValidationError):
        ensure_transition(Status.ZATVORENA, Status.U_OBRADI)
    with pytest.raises(ValidationError):
        ensure_transition(Status.PRIMLJENA, Status.ZATVORENA)


# ---- format broja
def test_number_format():
    assert format_number("{prefix}{broj}/{godina}", 7, 2026, 4, "MP-", "") == "MP-0007/2026"
    assert format_number("{broj}", 12, 2026, 0, "", "") == "12"
    with pytest.raises(ValidationError):
        validate_pattern("{nepoznato}")
    with pytest.raises(ValidationError):
        validate_pattern("bez-broja")


# ---- ovlašćenja
def test_roles():
    t = uuid.uuid4()
    ro = AuthContext(user_id=uuid.uuid4(), tenant_id=t, role=Role.READ_ONLY)
    assert ro.can(Action.VIEW) and not ro.can(Action.CREATE)
    op = AuthContext(user_id=uuid.uuid4(), tenant_id=t, role=Role.OPERATOR)
    assert op.can(Action.EDIT) and not op.can(Action.APPROVE) and not op.can(Action.DELETE)
    mg = AuthContext(user_id=uuid.uuid4(), tenant_id=t, role=Role.MANAGER)
    assert mg.can(Action.APPROVE) and not mg.can(Action.MANAGE_USERS)


def test_scope_limits_store_and_module():
    e, st = uuid.uuid4(), uuid.uuid4()
    ctx = AuthContext(user_id=uuid.uuid4(), tenant_id=uuid.uuid4(), role=Role.OPERATOR,
                      scopes=(Scope(business_entity_id=e, store_id=st, module="B2C"),))
    assert ctx.can(Action.CREATE, business_entity_id=e, store_id=st, module="B2C")
    assert not ctx.can(Action.CREATE, business_entity_id=e, store_id=uuid.uuid4(), module="B2C")
    assert not ctx.can(Action.CREATE, business_entity_id=e, store_id=None, module="B2B")
    with pytest.raises(PermissionDenied):
        ctx.require(Action.CREATE, business_entity_id=uuid.uuid4(), module="B2C")


def test_platform_owner_support_access_is_view_only_and_expires():
    now = datetime(2026, 12, 7, tzinfo=UTC)
    ctx = AuthContext(user_id=uuid.uuid4(), is_platform_owner=True, tenant_id=uuid.uuid4(),
                      support_access_until=now + timedelta(hours=2))
    assert ctx.can(Action.VIEW, now=now)
    assert not ctx.can(Action.EDIT, now=now)
    assert not ctx.can(Action.VIEW, now=now + timedelta(hours=3))
    no_grant = AuthContext(user_id=uuid.uuid4(), is_platform_owner=True, tenant_id=uuid.uuid4())
    assert not no_grant.can(Action.VIEW, now=now)


# ---- lozinke i ključ za oporavak
def test_password_policy_and_hash():
    validate_password("1")  # podrazumevano: bilo koja neprazna lozinka (ADR-025)
    validate_password("samoslova")
    with pytest.raises(ValidationError):
        validate_password("")
    with pytest.raises(ValidationError):
        validate_password("abc", min_length=4)  # pravilo firme
    validate_password("abcd", min_length=4)
    h = hash_password("Ispravna-lozinka-1")
    assert "Ispravna" not in h
    assert verify_password("Ispravna-lozinka-1", h)
    assert not verify_password("pogresna-lozinka-1", h)
    assert hash_password("Ispravna-lozinka-1") != h  # nasumična so


def test_recovery_key_roundtrip():
    key = bytes(range(32))
    text = format_recovery_key(key)
    assert parse_recovery_key(text.lower()) == key
    assert parse_recovery_key(text.replace("-", " ")) == key
    with pytest.raises(DataStoreError):
        parse_recovery_key("ABCD")
    with pytest.raises(DataStoreError):
        parse_recovery_key("ZZ" * 32)
