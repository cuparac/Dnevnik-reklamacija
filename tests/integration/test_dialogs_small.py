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


@pytest.mark.local_only
def test_chosen_entity_stays_after_saving(world, frame):
    from reklamacije.apps.desktop.views.admin import OrganizationView
    from reklamacije.core.services.org import EntityData

    st = state(world)
    added = [st.org.create_business_entity(world.admin, EntityData(name=n)) for n in ("Žuta firma", "Žuta firma 2")]
    view = OrganizationView(frame, st, lambda: None)
    view.refresh_all(added[0])
    assert view.entities.selected().id == added[0]  # type: ignore[union-attr]
    view.refresh_all()
    assert view.entities.selected().id == added[0]  # type: ignore[union-attr]
    st.org.archive_business_entity(world.admin, added[0])
    view.refresh_all()
    assert view.entities.selected() is not None


def test_dashboard_follows_server_changes():
    from reklamacije.apps.desktop.main_frame import MainFrame

    done: list[str] = []
    me = SimpleNamespace(IsShown=lambda: True, _sent_seen=0, _changes_seen=0, _problems_told=set(), _telling=False,
                         sidebar=SimpleNamespace(active="dashboard"), refresh_current=lambda: done.append(me.sidebar.active))
    mode = SimpleNamespace(sent_count=0, change_count=1, unsent=lambda: [])
    for active, count in (("dashboard", 1), ("dashboard", 1), ("reports", 2), ("dashboard", 3)):
        me.sidebar.active, mode.change_count = active, count
        MainFrame._unsent_news(me, mode)  # type: ignore[arg-type]
    assert done == ["dashboard", "dashboard"]  # bez promene i na drugoj stranici se ne osvežava
    mode.sent_count, mode.change_count = 1, 4
    MainFrame._unsent_news(me, mode)  # type: ignore[arg-type]
    assert len(done) == 3  # poslato i primljeno zajedno – jedno osvežavanje


def test_mark_all_stops_at_first_error(frame, monkeypatch):
    from reklamacije.apps.desktop import widgets
    from reklamacije.apps.desktop.views.notifications import NotificationsView

    told: list[str] = []
    monkeypatch.setattr(widgets, "show_error", lambda _p, text: told.append(text))

    def refuse(*_a):
        raise ValidationError("Nema veze")

    me = SimpleNamespace(list=SimpleNamespace(data=[SimpleNamespace(id=i) for i in range(14)]), refresh_all=lambda: None,
                         state=SimpleNamespace(user=None, settings=SimpleNamespace(mark_read=refuse)))
    NotificationsView._mark_all(me, None)  # type: ignore[arg-type]
    assert told == ["Nema veze"]
    marked: list[int] = []
    me.state.settings.mark_read = lambda _u, i: marked.append(i)
    NotificationsView._mark_all(me, None)  # type: ignore[arg-type]
    assert len(marked) == 14


def test_long_preview_shows_first_pages(frame, monkeypatch):
    import io

    from reportlab.pdfgen.canvas import Canvas

    from reklamacije.apps.desktop import pdf_preview

    out = io.BytesIO()
    c = Canvas(out, pagesize=(300, 300))
    for _ in range(5):
        c.drawString(50, 50, "x")
        c.showPage()
    c.save()
    for limit, pages, text in ((10**9, 5, "Strana: 5"), (1, 1, "prvih 1 od 5")):
        monkeypatch.setattr(pdf_preview, "MAX_PREVIEW", limit)
        dlg = pdf_preview.PdfPreviewDialog(frame, out.getvalue(), "t", "t.pdf")
        assert dlg.pages_sizer.GetItemCount() == pages and text in dlg.pages_label.GetLabel()
        dlg.Destroy()


def test_new_password_without_pasted_space(frame, monkeypatch):
    from reklamacije.apps.desktop.views import admin

    class Entry:
        def __init__(self, *_a) -> None: ...
        def ShowModal(self) -> int: return wx.ID_OK  # noqa: N802, E704
        def GetValue(self) -> str: return "proba123 "  # noqa: N802, E704
        def Destroy(self) -> None: ...  # noqa: N802

    saved: list[str] = []
    monkeypatch.setattr(wx, "PasswordEntryDialog", Entry)
    monkeypatch.setattr(admin, "show_info", lambda *_a: None)
    me = SimpleNamespace(_sel=lambda: SimpleNamespace(display_name="Ana", user_id=1), state=SimpleNamespace(
        user=None, users=SimpleNamespace(reset_password=lambda _c, _u, pwd: saved.append(pwd))))
    admin.UsersView._reset(me, None)  # type: ignore[arg-type]
    assert saved == ["proba123"]


def test_table_keeps_the_same_complaint_selected(frame):
    from reklamacije.apps.desktop.widgets import Column, VirtualTable

    table = VirtualTable(frame, [Column("Broj", 80, lambda r: str(r.id))])
    a, b, c = (SimpleNamespace(id=i) for i in "abc")
    table.set_rows([a, b])
    table.Select(0)
    table.set_rows([c, a, b])  # nova reklamacija na vrhu
    assert table.selected() is a and table.GetSelectedItemCount() == 1
    table.set_rows([c, b])
    assert table.selected() is None


def test_list_stays_where_the_user_scrolled(frame):
    from reklamacije.apps.desktop.widgets import Column, VirtualTable

    table = VirtualTable(frame, [Column("Broj", 80, lambda r: str(r.id))])
    table.SetSize(300, 200)
    rows = [SimpleNamespace(id=i) for i in range(60)]
    table.set_rows(rows)
    table.Select(0)
    table.EnsureVisible(50)
    top = table.GetTopItem()
    assert top > 1
    table.set_rows([SimpleNamespace(id=99), *rows])
    assert table.GetTopItem() == top and table.selected() is rows[0]


@pytest.mark.local_only
def test_open_complaint_reloads_after_unlock(world, frame, tmp_path):
    from reklamacije.apps.desktop.main_frame import MainFrame
    from reklamacije.apps.desktop.views.detail import ComplaintDetailDialog
    from reklamacije.core.complaints.status import Status
    from integration.test_complaints import b2c

    complaints = world.svc["complaints"]
    cid = b2c(world).complaint_id
    dlg = ComplaintDetailDialog(frame, state(world), cid, tmp_path)
    dlg.Show()
    before = dlg.c.status
    complaints.change_status(world.admin, cid, Status.U_OBRADI)
    edit = wx.Dialog(dlg)
    edit.Show()
    MainFrame._reload_open_complaint(SimpleNamespace())  # type: ignore[arg-type]
    assert dlg.c.status == before  # započeta izmena ostaje vezana za stare podatke
    edit.Destroy()
    MainFrame._reload_open_complaint(SimpleNamespace())  # type: ignore[arg-type]
    assert dlg.c.status == Status.U_OBRADI
    dlg.Destroy()
