"""Program koji ostane otvoren preko noći i promena prodavnice na drugoj strani spiska (ADR-083)."""

import pytest

from integration.test_complaints import b2c

wx = pytest.importorskip("wx")


@pytest.mark.local_only  # ekran Podešavanja čita folder lokalnih podataka
def test_screens_follow_today_and_selection(world):
    from reklamacije.apps.desktop import theme
    from reklamacije.apps.desktop.presenters import fmt_date
    from reklamacije.apps.desktop.state import AppState
    from reklamacije.apps.desktop.views.complaints import ComplaintsView
    from reklamacije.apps.desktop.views.reports import ReportsView
    from reklamacije.apps.desktop.views.settings import SettingsView

    app = wx.App.Get() or wx.App()
    theme.apply(False)
    for _n in range(3):
        b2c(world)
    b2c(world, store=world.store_b)
    st = AppState(world.store, clock=world.clock)
    st.ctx, st.username = world.admin, "admin"
    st.selection.business_entity_id, st.selection.store_id = world.entity, world.store_a
    frame = wx.Frame(None)
    try:
        table = ComplaintsView(frame, st, lambda _r: None, lambda: None)
        reports, settings = ReportsView(frame, st), SettingsView(frame, st, lambda: None, lambda: None)
        table.filter.page_size = 1
        table.refresh_all()
        table._page(1)
        table.refresh_all()
        assert table.filter.page == 2  # zatvaranje reklamacije ne menja stranu
        st.selection.store_id = world.store_b
        table.refresh_all()
        assert (table.filter.page, len(table.table.rows)) == (1, 1)
        table._page(1)  # strana koja više ne postoji
        assert (table.filter.page, len(table.table.rows)) == (1, 1)

        due = table.table.rows[0].response_due
        world.clock.advance(days=(due - table._today()).days + 1)
        today = fmt_date(table._today())
        for page in (table, reports, settings):
            page.refresh_all()
        assert table.table.OnGetItemText(0, 6) == f"{fmt_date(due)} (ISTEKAO)"
        assert reports.date_to.GetValue() == settings.audit_to.GetValue() == today

        reports.date_to.SetValue("05.12.2026")  # ručno upisan datum ostaje
        world.clock.advance(days=1)
        reports.refresh_all()
        assert reports.date_to.GetValue() == "05.12.2026"
    finally:
        frame.Destroy()
        del app
