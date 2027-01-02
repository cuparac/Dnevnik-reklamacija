"""Prozori u retkim slučajevima (ADR-089): fajl koji ne može da se pročita, nepoznata vrednost, otvoren unos."""

from types import SimpleNamespace

import pytest

from reklamacije.core.errors import ValidationError

wx = pytest.importorskip("wx")


@pytest.fixture
def frame():
    from reklamacije.apps.desktop import theme

    app = wx.App.Get() or wx.App()
    theme.apply(False)
    f = wx.Frame(None)
    yield f
    f.Destroy()
    del app


def state(world):
    from reklamacije.apps.desktop.state import AppState

    st = AppState(world.store, clock=world.clock)
    st.ctx, st.username = world.admin, "admin"
    st.selection.business_entity_id, st.selection.store_id = world.entity, world.store_a
    return st


def test_unreadable_file_is_reported(frame, tmp_path, monkeypatch):
    from reklamacije.apps.desktop import widgets

    told: list[str] = []
    monkeypatch.setattr(widgets, "show_error", lambda _p, text: told.append(text))
    (tmp_path / "logo.png").write_bytes(b"x")
    assert widgets.read_file(frame, tmp_path / "logo.png") == b"x" and not told
    assert widgets.read_file(frame, tmp_path / "izvadjen-usb.png") is None and "izvadjen-usb.png" in told[0]


@pytest.mark.local_only
def test_password_typed_twice_and_partner_limit(world, frame, monkeypatch):
    from reklamacije.apps.desktop.admin_dialogs import UserDialog
    from reklamacije.apps.desktop.views.admin import PartnersView

    st = state(world)
    dlg = UserDialog(frame, st)
    for key, value in (("display", "Novi"), ("username", "novi"), ("password", "Lozinka-2027"), ("password2", "Lozinka-2026")):
        dlg.form.fields[key].SetValue(value)  # type: ignore[attr-defined]
    with pytest.raises(ValidationError, match="ne poklapaju"):
        dlg.submit()
    dlg.form.fields["password2"].SetValue("Lozinka-2027")  # type: ignore[attr-defined]
    assert dlg.submit()
    dlg.Destroy()

    view = PartnersView(frame, st)
    view.refresh_all()
    assert view.count.GetLabel() == ""
    monkeypatch.setattr(view, "LIMIT", 1)
    view.refresh_all()
    assert "prvih 1" in view.count.GetLabel()


@pytest.mark.local_only  # ekran Podešavanja čita folder lokalnih podataka
def test_settings_open_with_unknown_value(world, frame, monkeypatch):
    from reklamacije.apps.desktop.views import settings as view_module

    monkeypatch.setattr(view_module, "server_takes_videos", lambda _st: True)
    monkeypatch.setattr(view_module, "show_info", lambda *_a: None)
    st = state(world)
    view = view_module.SettingsView(frame, st, lambda: None, lambda: None)
    real, saved = st.settings.get_int, []
    monkeypatch.setattr(st.settings, "get_int", lambda key: 1440 if key in view.choices else real(key))
    monkeypatch.setattr(st.settings, "set_int", lambda _c, key, value: saved.append((key, value)))
    view.refresh_all()
    view._save_general(None)  # type: ignore[arg-type]
    assert saved == []  # nepoznata vrednost ostaje kakva jeste


def test_sign_in_question_waits_for_open_entry(frame, monkeypatch):
    from reklamacije.apps.desktop.main_frame import MainFrame

    asked: list[int] = []
    monkeypatch.setattr(wx, "MessageBox", lambda *_a: asked.append(1) or wx.NO)

    class Entry(wx.Dialog):
        def IsModal(self) -> bool:  # noqa: N802
            return True

    me = SimpleNamespace(state=SimpleNamespace(server=SimpleNamespace(needs_login=True)), _asked_relogin=False,
                         _lock_open=False, IsShown=lambda: True)
    entry = Entry(frame)
    monkeypatch.setattr(wx, "GetTopLevelWindows", lambda: [frame, entry])
    MainFrame._ask_relogin(me)  # type: ignore[arg-type]
    assert not asked and not me._asked_relogin
    monkeypatch.setattr(wx, "GetTopLevelWindows", lambda: [frame])
    MainFrame._ask_relogin(me)  # type: ignore[arg-type]
    MainFrame._ask_relogin(me)  # type: ignore[arg-type]
    assert asked == [1]
