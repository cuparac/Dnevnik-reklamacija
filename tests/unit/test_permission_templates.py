"""Šabloni prava i pojedinačna prava (ADR-032) – bez baze."""

from reklamacije.apps.desktop.presenters import role_text
from reklamacije.core.security.permissions import (
    ACTION_LABELS, CUSTOM_ACTIONS, ROLE_ACTIONS, ROLE_HINTS, ROLE_LABELS, Action, AuthContext, Role, Scope,
    effective_actions, format_actions, parse_actions,
)


def test_every_template_is_described_and_sees_data():
    for role in Role:
        assert ROLE_LABELS[role] and ROLE_HINTS[role] and Action.VIEW in ROLE_ACTIONS[role]
    assert set(ACTION_LABELS) == set(CUSTOM_ACTIONS)
    # korisnici i organizacija – samo administrator firme
    for role in Role:
        if role is not Role.TENANT_ADMIN:
            assert not ROLE_ACTIONS[role] & {Action.MANAGE_USERS, Action.MANAGE_ORG}


def test_custom_rights_never_include_admin_rights():
    assert effective_actions(Role.OPERATOR, frozenset({Action.APPROVE})) == {Action.VIEW, Action.APPROVE}
    sneaky = frozenset({Action.MANAGE_USERS, Action.MANAGE_ORG, Action.EDIT})
    assert effective_actions(Role.READ_ONLY, sneaky) == {Action.VIEW, Action.EDIT}
    assert effective_actions(Role.TENANT_ADMIN, frozenset()) == frozenset(Action)  # administrator – sva
    assert effective_actions(None, None) == frozenset()


def test_stored_format():
    assert parse_actions(None) is None and parse_actions("") == frozenset()
    assert parse_actions("edit,approve,manage_users,nepoznato") == {Action.EDIT, Action.APPROVE}
    assert format_actions(frozenset({Action.APPROVE, Action.EDIT})) == "edit,approve"
    assert format_actions(None) is None


def test_context_and_list_text():
    ctx = AuthContext(user_id=None, tenant_id=None, role=Role.OPERATOR,  # type: ignore[arg-type]
                      actions=frozenset({Action.EXPORT}), scopes=(Scope(store_id=None),))
    assert ctx.can(Action.EXPORT) and not ctx.can(Action.CREATE) and ctx.can(Action.VIEW)
    assert not ctx.is_full_admin
    assert role_text(Role.OPERATOR, None) == "Prodavac / operater"
    assert role_text(Role.OPERATOR, frozenset({Action.EDIT})) == "Prodavac / operater – prilagođeno"
    assert role_text(Role.OPERATOR, ROLE_ACTIONS[Role.OPERATOR] - {Action.VIEW}) == "Prodavac / operater"
