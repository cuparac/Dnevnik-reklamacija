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


def test_unlock_asks_again_after_any_server_error(monkeypatch):
    """ADR-070: greška koja nije „pogrešna lozinka“ ne sme da ostavi program sakriven bez prozora za lozinku."""
    from types import SimpleNamespace

    import wx

    from reklamacije.apps.desktop import dialogs
    from reklamacije.core.errors import ValidationError

    answers, told = [ValidationError("prodavac"), RuntimeError("server"), None], []

    def unlock(*_a) -> None:
        if (exc := answers.pop(0)) is not None:
            raise exc

    monkeypatch.setattr(wx, "PasswordEntryDialog", lambda *_a: SimpleNamespace(
        ShowModal=lambda: wx.ID_OK, GetValue=lambda: "x", Destroy=lambda: None))
    monkeypatch.setattr(wx, "MessageBox", lambda text, *_a: told.append(text))
    state = SimpleNamespace(session=SimpleNamespace(unlock=unlock), authenticator=None, username="ana", clock=lambda: None)
    assert dialogs.unlock(None, state) and told == ["prodavac", "server"]  # type: ignore[arg-type]


def test_version_is_sent_only_to_a_server_that_accepts_it():
    from types import SimpleNamespace as N

    from reklamacije.apps.desktop.complaint_dialogs import _version
    from reklamacije.infrastructure.remote.info import ServerInfo

    def sent(server) -> dict:  # noqa: ANN001
        return _version(N(server=server), N(version=5))  # type: ignore[arg-type]

    assert sent(None) == sent(N(info=ServerInfo(revision=34))) == {"expected_version": 5}
    assert sent(N(info=ServerInfo(revision=33))) == {}
