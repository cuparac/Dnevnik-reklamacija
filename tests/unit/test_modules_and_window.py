"""B2C/B2B po opsegu korisnika i pamćenje glavnog prozora (ADR-039)."""

import uuid

from reklamacije.apps.desktop import preferences
from reklamacije.core.security.permissions import AuthContext, Role, Scope

E1, E2, STORE = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()


def ctx(*scopes):
    return AuthContext(user_id=uuid.uuid4(), tenant_id=uuid.uuid4(), role=Role.OPERATOR, scopes=tuple(scopes))


def test_modules_by_scope():
    assert ctx().modules_in(E1) == {"B2C", "B2B"}
    assert ctx(Scope(module="B2C")).modules_in(E1) == {"B2C"}
    assert ctx(Scope(E1, module="B2B")).modules_in(E1) == {"B2B"}
    assert ctx(Scope(E1, module="B2B")).modules_in(E2) == frozenset()
    assert ctx(Scope(E1)).modules_in(E1) == {"B2C", "B2B"}
    assert ctx(Scope(E1, STORE)).modules_in(E1) == {"B2C"}  # prodavnica je uvek B2C
    assert ctx(Scope(E1, STORE, "B2C"), Scope(E1, module="B2B")).modules_in(E1) == {"B2C", "B2B"}


def test_window_is_remembered_and_bad_file_ignored(tmp_path):
    assert preferences.load_window(tmp_path) is None
    preferences.save_window(tmp_path, (-50, 20, 1200, 800, True))
    assert preferences.load_window(tmp_path) == (-50, 20, 1200, 800, True)
    for bad in ("{", "[]", '{"x": 1}', '{"x": 0, "y": 0, "sirina": 5, "visina": 5}'):
        (tmp_path / preferences.WINDOW_FILE).write_text(bad, encoding="utf-8")
        assert preferences.load_window(tmp_path) is None
