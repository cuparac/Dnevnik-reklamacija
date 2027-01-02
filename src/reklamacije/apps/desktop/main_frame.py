"""Glavni prozor: izbor firme / pravnog lica / modula / prodavnice, navigacija i statusna traka."""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import wx

from reklamacije import APP_DISPLAY_NAME, __version__
from reklamacije.apps.desktop import preferences, theme
from reklamacije.apps.desktop.complaint_dialogs import ComplaintFormDialog
from reklamacije.apps.desktop.dialogs import LoginDialog, choose_tenant, unlock
from reklamacije.apps.desktop.i18n import _
from reklamacije.apps.desktop.icons import apply_icon
from reklamacije.apps.desktop.presenters import fmt_datetime
from reklamacije.apps.desktop.server_ui import BackgroundSync
from reklamacije.apps.desktop.state import AppState
from reklamacije.apps.desktop.views.admin import OrganizationView, PartnersView, ProductsView, UsersView
from reklamacije.apps.desktop.views.complaints import ComplaintsView
from reklamacije.apps.desktop.views.detail import ComplaintDetailDialog
from reklamacije.apps.desktop.views.help import HelpView
from reklamacije.apps.desktop.views.notifications import NotificationsView
from reklamacije.apps.desktop.views.reports import ReportsView
from reklamacije.apps.desktop.views.settings import SettingsView
from reklamacije.apps.desktop.unsent_ui import show_unsent
from reklamacije.apps.desktop.widgets import Sidebar, conceal_windows, display_area, run_action, show_error, show_info
from reklamacije.core.complaints.enums import Module
from reklamacije.core.errors import NotSupported
from reklamacije.core.security.permissions import Action
from reklamacije.core.services.complaints import ComplaintRow
from reklamacije.core.services.settings import AUTO_BACKUP_KEEP_KEY, AUTO_BACKUP_KEY, LAST_AUTO_BACKUP_KEY
from reklamacije.infrastructure.diagnostics import SERVER_RESERVE, disk_status, server_disk_warning
from reklamacije.infrastructure.remote.config import ServerConfig
from reklamacije.infrastructure.remote.mode import ServerMode
from reklamacije.infrastructure.remote.outbox import PROBLEM

log = logging.getLogger("reklamacije.gui")
CONNECTION_STATUS = "Lokalni režim – server nije podešen"  # ADR-011; Online/Offline/Sinhronizacija – sa serverom


def run_auto_backup_if_due(state: AppState) -> bool:
    """Automatska kopija ako je prošlo podešeno vreme od poslednje. Vraća True ako je napravljena."""
    hours = state.settings.get_int(AUTO_BACKUP_KEY)
    if hours <= 0:
        return False
    last_raw = state.settings.get_text(LAST_AUTO_BACKUP_KEY)
    now = datetime.now(UTC)
    if last_raw:
        try:
            if now - datetime.fromisoformat(last_raw) < timedelta(hours=hours):
                return False
        except ValueError:
            pass
    state.backups.create("auto", keep=state.settings.get_int(AUTO_BACKUP_KEEP_KEY))
    state.settings.set_system_text(LAST_AUTO_BACKUP_KEY, now.isoformat())
    return True


class MainFrame(wx.Frame):
    def __init__(self, state: AppState, temp_dir: Path, server_cfg: ServerConfig | None = None) -> None:
        super().__init__(None, title=f"{APP_DISPLAY_NAME} {__version__}", size=wx.Size(1320, 860))
        self.state, self.temp_dir = state, temp_dir
        self.server_cfg = server_cfg
        self.background: BackgroundSync | None = None
        self._asked_relogin = False
        self._revoked_handled = False
        self._newer_told = False
        self._backup_told = False
        self._disk_told = 0  # 1 – malo prostora na serveru, 2 – server ne prima snimke
        self._sent_seen = 0
        self._changes_seen = 0
        self._problems_told: set[uuid.UUID] = set()
        self._telling = False
        apply_icon(self)
        area = display_area(self)
        self.SetMinSize(wx.Size(min(1080, area.width), min(680, area.height)))
        self.SetBackgroundColour(theme.colour(theme.PAGE_BG))
        root = wx.Panel(self)
        root.SetBackgroundColour(theme.colour(theme.PAGE_BG))
        outer = wx.BoxSizer(wx.HORIZONTAL)

        self.sidebar = Sidebar(root, APP_DISPLAY_NAME, self.show_page)
        self.sidebar.add_section(_("Reklamacije"))
        self.sidebar.add("dashboard", _("Kontrolna tabla"))
        self.sidebar.add("notifications", _("Obaveštenja"))
        self.sidebar.add("partners", _("Poslovni partneri"))
        self.sidebar.add("products", _("Artikli"))
        self.sidebar.add("reports", _("Izveštaji"))
        self.sidebar.add_section(_("Administracija"))
        self.sidebar.add("organization", _("Organizacija"))
        self.sidebar.add("users", _("Korisnici"))
        self.sidebar.add("settings", _("Podešavanja"))
        self.sidebar.add("help", _("Pomoć"))
        self.user_label = wx.StaticText(self.sidebar, label="")
        logout = wx.Button(self.sidebar, label=_("Odjava"))
        logout.Bind(wx.EVT_BUTTON, lambda _e: self.relogin())
        self.seller_label = wx.StaticText(self.sidebar, label="")
        self.seller_btn = wx.Button(self.sidebar, label=_("Promeni prodavca"))
        self.seller_btn.Bind(wx.EVT_BUTTON, lambda _e: self.choose_seller())
        self.sidebar.add_footer(self.user_label, logout, (self.seller_label, self.seller_btn))
        outer.Add(self.sidebar, 0, wx.EXPAND)

        right = wx.BoxSizer(wx.VERTICAL)
        right.Add(self._top_bar(root), 0, wx.EXPAND)
        self.book = wx.Simplebook(root)
        self.pages: dict[str, wx.Window] = {
            "dashboard": ComplaintsView(self.book, state, self.open_row, self.new_complaint),
            "notifications": NotificationsView(self.book, state, self.open_complaint, self._set_badge),
            "partners": PartnersView(self.book, state),
            "products": ProductsView(self.book, state),
            "reports": ReportsView(self.book, state),
            "organization": OrganizationView(self.book, state, self.reload_selection),
            "users": UsersView(self.book, state),
            "settings": SettingsView(self.book, state, self.after_restore, self.lock, server_cfg,
                                     open_complaint=self.open_complaint),
            "help": HelpView(self.book, state),
        }
        self._order = list(self.pages)
        for p in self.pages.values():
            self.book.AddPage(p, "")
        right.Add(self.book, 1, wx.EXPAND)
        outer.Add(right, 1, wx.EXPAND)
        root.SetSizer(outer)

        self.status = self.CreateStatusBar(4)
        self.status.SetStatusWidths([-4, -2, -2, -2] if server_cfg is not None else [-2, -2, -1, -2])
        self.Bind(wx.EVT_CLOSE, self.on_close)
        self._lock_open = False  # prozor za lozinku je otvoren
        self.lock_timer = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, self._on_lock_timer, self.lock_timer)
        self.slow_timer = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, self._on_slow_timer, self.slow_timer)
        self.after_sign_in()
        self._normal_rect = self.GetRect()
        self._restore_window()
        self.Bind(wx.EVT_SIZE, self._remember_rect)
        self.Bind(wx.EVT_MOVE, self._remember_rect)

    # ---------------------------------------------------------------- veličina i položaj prozora (po računaru)
    def _restore_window(self) -> None:
        """Kao kad je program poslednji put zatvoren; ako taj ekran više ne postoji – podrazumevano."""
        saved = preferences.load_window(self.state.store.paths.config)
        if saved is not None:
            rect = wx.Rect(*saved[:4])
            for i in range(wx.Display.GetCount()):
                area = wx.Display(i).GetClientArea()
                seen = wx.Rect(rect.x, rect.y, rect.width, 40).Intersect(area)  # naslovna traka mora da se vidi
                if seen.width >= 200 and seen.height >= 20:
                    rect.width, rect.height = min(rect.width, area.width), min(rect.height, area.height)
                    self.SetSize(rect.x, rect.y, rect.width, rect.height)
                    self._normal_rect = self.GetRect()
                    if saved[4]:
                        self.Maximize()
                    return
        if display_area(self).width < 1500:
            self.Maximize()
        else:
            self.CentreOnScreen()
            self._normal_rect = self.GetRect()

    def _remember_rect(self, evt: wx.Event) -> None:
        if not self.IsMaximized() and not self.IsIconized() and not self.IsFullScreen():
            self._normal_rect = self.GetRect()
        evt.Skip()

    def _save_window(self) -> None:
        r = self._normal_rect
        try:
            preferences.save_window(self.state.store.paths.config, (r.x, r.y, r.width, r.height, self.IsMaximized()))
        except OSError:
            log.warning("Veličina prozora nije sačuvana: fajl podešavanja nije upisiv.")

    # ---------------------------------------------------------------- gornja traka
    def _top_bar(self, parent: wx.Window) -> wx.Panel:
        bar = wx.Panel(parent)
        bar.SetBackgroundColour(theme.colour(theme.CARD_BG))
        s = wx.BoxSizer(wx.HORIZONTAL)
        self.tenant_label = wx.StaticText(bar, label="")
        self.tenant_label.SetFont(theme.font(12, bold=True))
        self.tenant_switch = wx.Button(bar, label=_("Promeni firmu…"))
        self.tenant_switch.Bind(wx.EVT_BUTTON, lambda _e: self.switch_tenant())
        self.entity_choice = wx.Choice(bar, size=wx.Size(240, -1))
        self.entity_choice.Bind(wx.EVT_CHOICE, lambda _e: self._entity_changed())
        self.b2c = wx.RadioButton(bar, label=_("B2C – maloprodaja"), style=wx.RB_GROUP)
        self.b2b = wx.RadioButton(bar, label=_("B2B – veleprodaja"))
        self.b2c.Bind(wx.EVT_RADIOBUTTON, lambda _e: self._module_changed())
        self.b2b.Bind(wx.EVT_RADIOBUTTON, lambda _e: self._module_changed())
        self.store_label = wx.StaticText(bar, label=_("Prodavnica:"))
        self.store_choice = wx.Choice(bar, size=wx.Size(220, -1))
        self.store_choice.Bind(wx.EVT_CHOICE, lambda _e: self._store_changed())
        s.Add(self.tenant_label, 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT, 16)
        s.Add(self.tenant_switch, 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT, 6)
        s.Add(wx.StaticText(bar, label=_("Pravno lice:")), 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT, 18)
        s.Add(self.entity_choice, 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT, 6)
        s.Add(self.b2c, 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT, 18)
        s.Add(self.b2b, 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT, 8)
        s.Add(self.store_label, 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT, 18)
        s.Add(self.store_choice, 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT, 6)
        outer = wx.BoxSizer(wx.VERTICAL)
        outer.Add(s, 0, wx.EXPAND | wx.TOP | wx.BOTTOM, 10)
        line = wx.Panel(bar, size=wx.Size(-1, 1))
        line.SetBackgroundColour(theme.colour(theme.BORDER))
        outer.Add(line, 0, wx.EXPAND)
        bar.SetSizer(outer)
        return bar

    # ---------------------------------------------------------------- izbor
    def after_sign_in(self) -> None:
        st = self.state
        ctx = st.user
        tenants = st.tenants()
        name = next((n for t, n in tenants if t == ctx.tenant_id), "")
        self.tenant_label.SetLabel(name)
        self.tenant_switch.Show(len(tenants) > 1)  # izbor klijenta samo ako ih ima više
        self.user_label.SetLabel(_(f"Prijavljen: {st.username}"))
        self.sidebar.show_item("organization", st.can(Action.MANAGE_ORG))
        self.sidebar.show_item("users", st.can(Action.MANAGE_USERS))
        self.sidebar.show_item("reports", st.can_role(Action.EXPORT))
        self.sellers: list[str] = run_action(self, self._my_sellers) or []
        self._show_seller()
        if self.sellers:
            self.choose_seller(first=True)
        self.reload_selection()
        start = "dashboard"
        if not self.entities and st.can(Action.MANAGE_ORG):
            start = "organization"
        self.sidebar.select(start)
        self.lock_timer.Start(15_000)
        self.slow_timer.Start(5 * 60_000)
        wx.CallLater(10_000, self._maybe_check_update)  # dnevna provera nadogradnje, ako je uključena
        if self.state.server is not None:
            if self.background is None:
                self.background = BackgroundSync(self, self.state, self._server_changed)
            self.background.start()
        self.update_status()

    # ---------------------------------------------------------------- nalog prodavnice (ADR-038)
    def choose_seller(self, first: bool = False) -> None:
        """„Ko radi?“ – izbor prodavca pod nalogom prodavnice (bez odjave, i pri smeni)."""
        if not self.sellers:
            return
        if len(self.sellers) == 1:  # samo jedan prodavac – bira se sam, bez pitanja
            run_action(self, lambda: self.state.choose_seller(self.sellers[0]))
            self._show_seller()
            return
        current = self.state.user.seller
        while True:
            dlg = wx.SingleChoiceDialog(self, _("Izaberite svoje ime:"), _("Ko radi?"), self.sellers)
            if current in self.sellers:
                dlg.SetSelection(self.sellers.index(current))
            ok = dlg.ShowModal() == wx.ID_OK
            name = self.sellers[dlg.GetSelection()] if ok else None
            dlg.Destroy()
            if name is not None:
                picked = name
                if run_action(self, lambda: self.state.choose_seller(picked) or True):
                    break
                continue
            if not first or current:
                break
            show_info(self, _("Pod ovim nalogom radi više prodavaca – izaberite svoje ime da bi se znalo ko je "
                              "primio reklamaciju."))
        self._show_seller()

    def _my_sellers(self) -> list[str]:
        try:
            return self.state.users.my_sellers(self.state.user)
        except NotSupported:  # stariji server nema naloge prodavnice
            return []

    def _show_seller(self) -> None:
        seller = self.state.user.seller if self.state.ctx is not None else None
        on = bool(getattr(self, "sellers", []))
        self.seller_label.SetLabel(_(f"Prodavac: {seller}") if seller else _("Prodavac: nije izabran"))
        self.seller_label.Show(on)
        self.seller_btn.Show(len(getattr(self, "sellers", [])) > 1)
        self.seller_label.GetParent().Layout()

    def _server_changed(self) -> None:
        """Promena veze ili kraj sinhronizacije (poziva se u glavnoj niti)."""
        mode = self.state.server
        if mode is not None and mode.revoked:
            self._device_revoked()
            return
        self._ask_relogin()
        self.update_status()
        if mode is not None:
            self._unsent_news(mode)
        settings = self.pages.get("settings")
        if isinstance(settings, SettingsView) and settings.server_panel is not None:
            settings.server_panel.refresh()

    def _ask_relogin(self) -> None:
        mode = self.state.server
        if mode is None or not mode.needs_login or self._asked_relogin or not self.IsShown() or self._lock_open:
            return
        if any(isinstance(w, wx.Dialog) and w.IsModal()
               for w in wx.GetTopLevelWindows()):  # pyright: ignore[reportCallIssue] – greška u wx stub-u
            return  # započet unos se ne prekida; ``_on_lock_timer`` pita čim se prozor zatvori
        self._asked_relogin = True
        if wx.MessageBox(_("Server je dostupan, ali prijava na server nije važeća (prijava bez veze ili je "
                           "istekla). Za rad sa serverom prijavite se ponovo.\n\nPrijaviti se sada?"),
                         _("Ponovna prijava"), wx.YES_NO | wx.ICON_QUESTION, self) == wx.YES:
            wx.CallAfter(self.relogin)

    def _unsent_news(self, mode: ServerMode) -> None:
        """Naknadno poslate reklamacije osvežavaju prikaz; za odbijenu se jednom pojavi poruka (ADR-045)."""
        if not self.IsShown():
            return
        sent, changed = mode.sent_count != self._sent_seen, mode.change_count != self._changes_seen
        self._sent_seen, self._changes_seen = mode.sent_count, mode.change_count
        # tuđe promene osvežavaju samo tablu: na drugim stranicama bi se izgubio izbor ili izveštaj
        if sent or (changed and self.sidebar.active == "dashboard"):
            self.refresh_current()
        new = {r.id for r in mode.unsent() if r.state == PROBLEM} - self._problems_told
        if not new or self._telling:
            return
        self._problems_told |= new
        self._telling = True
        try:
            if wx.MessageBox(_("Server nije primio reklamaciju koja je uneta na ovom računaru. Ništa nije izgubljeno – "
                               "reklamacija je i dalje sačuvana ovde.\n\nPogledati razlog i šta treba da se uradi?"),
                             _("Neposlata reklamacija"), wx.YES_NO | wx.ICON_WARNING, self) == wx.YES:
                show_unsent(self, self.state, self.temp_dir)
        finally:
            self._telling = False
        self.update_status()

    def reload_selection(self) -> None:
        st = self.state
        ctx = st.user
        all_entities = run_action(self, lambda: st.org.list_business_entities(ctx)) or []
        allowed = {sc.business_entity_id for sc in ctx.scopes}
        self.entities = [e for e in all_entities if not ctx.scopes or None in allowed or e.id in allowed]
        self.entity_choice.Set([e.name for e in self.entities] or [_("— nema pravnih lica —")])
        ids = [e.id for e in self.entities]
        cur = st.selection.business_entity_id
        idx = ids.index(cur) if cur is not None and cur in ids else 0
        self.entity_choice.SetSelection(idx)
        self.entity_choice.Enable(bool(self.entities))
        st.selection.business_entity_id = ids[idx] if ids else None
        self.sidebar.show_item("partners", any("B2B" in ctx.modules_in(e) for e in ids) or not ctx.scopes)
        self._apply_modules()
        self._load_stores()
        self.refresh_current()

    def _apply_modules(self) -> None:
        """B2C/B2B samo u opsegu korisnika: modul koji ne vidi je zamagljen i ne može da se izabere."""
        sel = self.state.selection
        allowed = self.state.user.modules_in(sel.business_entity_id) or frozenset({"B2C"})
        if sel.module.value not in allowed:
            sel.module = Module.B2C if "B2C" in allowed else Module.B2B
            sel.store_id = None
        self.b2c.SetValue(sel.module is Module.B2C)
        self.b2b.SetValue(sel.module is Module.B2B)
        self.b2c.Enable("B2C" in allowed)
        self.b2b.Enable("B2B" in allowed)

    def _load_stores(self) -> None:
        st = self.state
        ctx = st.user
        sel = st.selection
        b2c = sel.module is Module.B2C
        self.store_label.Show(b2c)
        self.store_choice.Show(b2c)
        self.stores = []
        if b2c and sel.business_entity_id:
            stores = run_action(self, lambda: st.org.list_stores(ctx, sel.business_entity_id)) or []  # type: ignore[arg-type]
            self.stores = [s for s in stores if ctx.can(Action.VIEW, business_entity_id=sel.business_entity_id,
                                                        store_id=s.id, module="B2C", now=st.clock())]
        restricted = bool(ctx.scopes) and all(sc.store_id for sc in ctx.scopes)
        labels = ([] if restricted else [_("Sve prodavnice")]) + \
            [s.name + ("" if s.is_active else _(" (neaktivna)")) for s in self.stores]
        self.store_choice.Set(labels or [_("— nema prodavnica —")])
        ids: list[uuid.UUID | None] = ([] if restricted else [None]) + [s.id for s in self.stores]
        self._store_ids = ids
        idx = ids.index(sel.store_id) if sel.store_id in ids else 0
        self.store_choice.SetSelection(idx)
        sel.store_id = ids[idx] if ids else None
        self.Layout()

    def _entity_changed(self) -> None:
        i = self.entity_choice.GetSelection()
        if 0 <= i < len(self.entities):
            self.state.selection.business_entity_id = self.entities[i].id
            self.state.selection.store_id = None
            self._apply_modules()
            self._load_stores()
            self.refresh_current()

    def _module_changed(self) -> None:
        self.state.selection.module = Module.B2C if self.b2c.GetValue() else Module.B2B
        self.state.selection.store_id = None
        self._load_stores()
        self.refresh_current()

    def _store_changed(self) -> None:
        i = self.store_choice.GetSelection()
        if 0 <= i < len(self._store_ids):
            self.state.selection.store_id = self._store_ids[i]
            self.refresh_current()

    # ---------------------------------------------------------------- stranice
    def show_page(self, key: str) -> None:
        self.book.SetSelection(self._order.index(key))
        self._refresh_page(key)

    def _refresh_page(self, key: str) -> None:
        page = self.pages[key]
        refresh = getattr(page, "refresh_all", None)
        if refresh is not None:
            refresh()

    def refresh_current(self) -> None:
        if self.sidebar.active:
            self._refresh_page(self.sidebar.active)
        self.refresh_badge()

    def refresh_badge(self) -> None:
        view = self.pages["notifications"]
        assert isinstance(view, NotificationsView)
        items = run_action(self, view.load)
        self._set_badge(len(items or []))

    def _set_badge(self, count: int) -> None:
        self.sidebar.set_badge("notifications", count)

    # ---------------------------------------------------------------- reklamacije
    def new_complaint(self) -> None:
        sel = self.state.selection
        if sel.business_entity_id is None:
            show_error(self, _("Prvo dodajte pravno lice (Organizacija)."))
            return
        if sel.module is Module.B2C and sel.store_id is None:
            if not self.stores:
                show_error(self, _("Za izabrano pravno lice nema prodavnica. Dodajte prodavnicu u delu Organizacija."))
                return
            active = [s for s in self.stores if s.is_active]
            names = [s.name for s in active]
            dlg = wx.SingleChoiceDialog(self, _("Izaberite prodavnicu u kojoj je reklamacija primljena:"),
                                        _("Prodavnica"), names)
            if dlg.ShowModal() != wx.ID_OK or not active:
                dlg.Destroy()
                return
            store_id = active[dlg.GetSelection()].id
            dlg.Destroy()
        else:
            store_id = sel.store_id
        form = ComplaintFormDialog(self, self.state, sel.module, store_id=store_id, entity_id=sel.business_entity_id)
        saved = form.ShowModal() == wx.ID_OK and form.result is not None
        result = form.result
        form.Destroy()
        self.refresh_current()
        if saved and result is not None:
            self.open_complaint(result.complaint_id)

    def open_row(self, row: ComplaintRow) -> None:
        self.open_complaint(row.id)

    def open_complaint(self, complaint_id: uuid.UUID) -> None:
        dlg = ComplaintDetailDialog(self, self.state, complaint_id, self.temp_dir)
        dlg.ShowModal()
        dlg.Destroy()
        self.refresh_current()

    # ---------------------------------------------------------------- sesija, zaključavanje, odjava
    def _on_lock_timer(self, _evt: wx.TimerEvent | None) -> None:
        s = self.state.session
        self.state.refresh_lock_timeout()
        # sesija može već da bude označena kao zaključana (taster posle isteka vremena) – i tada se traži lozinka
        if s is not None and not self._lock_open and s.is_locked(self.state.clock()):
            self.lock()
        else:
            self._ask_relogin()

    def lock(self) -> None:
        s = self.state.session
        if s is None or self._lock_open:
            return
        self._lock_open = True
        s.locked = True
        self.lock_timer.Stop()
        self.book.Hide()  # podaci nisu vidljivi dok je program zaključan
        show_windows = conceal_windows(self)  # ni u otvorenoj reklamaciji, pregledu dokumenta…
        unlocked = unlock(self, self.state)
        self._lock_open = False
        if unlocked:
            self.book.Show()
            show_windows()
            self.Layout()
            self.lock_timer.Start(15_000)
            self._seller_removed()
            if self.sidebar.active in ("dashboard", "notifications"):  # možda je u međuvremenu počeo nov dan
                self.refresh_current()
            self._reload_open_complaint()
        else:
            self.close_program()  # „Prekid“ na zaključanom ekranu zatvara program (ne vodi na prijavu)

    def _reload_open_complaint(self) -> None:
        """Otvorena reklamacija posle otključavanja. Ako je iz nje otvorena izmena, ne dira se: izmena mora da ostane
        vezana za podatke sa kojima je počela (inače bi tuđa novija izmena bila prepisana bez upozorenja)."""
        windows = [w for w in wx.GetTopLevelWindows() if w.IsShown()]  # pyright: ignore[reportCallIssue] – greška u wx stub-u
        for w in windows:
            if isinstance(w, ComplaintDetailDialog) and not any(x.GetParent() is w for x in windows):
                w.reload()

    def _seller_removed(self) -> None:
        """Administrator je sa spiska uklonio prodavca koji je ovde radio: posle otključavanja se bira ponovo."""
        mode, session = self.state.server, self.state.session
        if mode is None or session is None or not self.sellers or mode.ctx.seller:
            return
        self.state.ctx = session.ctx = mode.ctx
        self.sellers = run_action(self, self._my_sellers) or []
        self._show_seller()
        self.choose_seller(first=True)

    def close_program(self) -> None:
        """Zatvara program i kad je otvoren neki prozor (reklamacija, podešavanja…) iznad glavnog."""
        self.slow_timer.Stop()
        for w in wx.GetTopLevelWindows():  # pyright: ignore[reportCallIssue] – greška u wx stub-u
            if isinstance(w, wx.Dialog) and w.IsModal():
                w.EndModal(wx.ID_CANCEL)
        wx.CallLater(150, lambda: self.Close(True))  # posle izlaska iz otvorenih prozora

    def touch(self) -> None:
        s = self.state.session
        if s is not None and not s.locked:
            s.touch(self.state.clock())

    def _device_revoked(self) -> None:
        """Server je odbio ovaj računar (opoziv): lokalna kopija se briše, program se zatvara (7.5)."""
        from reklamacije.apps.desktop.server_ui import forget_this_device

        mode = self.state.server
        if mode is None or self._revoked_handled:
            return
        self._revoked_handled = True
        self.lock_timer.Stop()
        self.slow_timer.Stop()
        if self.background is not None:
            self.background.stop()
            self.background = None
        self.state.ctx = None
        left = [r.display for r in mode.unsent()]
        self.state.close_server()
        forget_this_device(self, mode.replica, self.server_cfg)
        if left:  # jedini primerak – ne briše se (ADR-045)
            show_info(self, _(f"Na ovom računaru je ostalo neposlatih reklamacija: {len(left)} ({', '.join(left[:10])}).\n\n"
                              "Nisu obrisane. Kada administrator ponovo poveže ovaj računar sa serverom firme, program "
                              "će ih poslati. Do tada ih javite administratoru sa papirnih potvrda."))
        self.Close(force=True)

    def relogin(self) -> None:
        """Odjava i nova prijava (drugi korisnik); otkazivanjem se program zatvara."""
        self.lock_timer.Stop()
        self.slow_timer.Stop()
        if self.background is not None:
            self.background.stop()
            self.background = None  # nova prijava = nov način rada sa serverom (nova veza)
        run_action(self, self.state.sign_out)
        self.Hide()
        if self._sign_in_again():
            self.book.Show()
            self.after_sign_in()
            self.Show()
        else:
            self.Close()

    def _sign_in_again(self) -> bool:
        if self.state.server is None or self.server_cfg is None:
            return sign_in_flow(self.state)
        from reklamacije.apps.desktop.server_ui import build_state, first_sync, server_sign_in

        old = self.state.server.replica
        from reklamacije.infrastructure.paths import AppPaths

        app_paths = AppPaths(old.paths.root.parent.parent)  # <podaci>/ServerKopija/<korisnik>
        sign = server_sign_in(None, app_paths, old.keystore, self.server_cfg, before_wipe=old.close)
        if sign is None:
            return False
        build_state(sign, self.state, self.server_cfg)
        old.close()
        self._asked_relogin = False
        first_sync(None, self.state, self.server_cfg)
        return True

    def switch_tenant(self) -> None:
        ctx = self.state.user
        tid = choose_tenant(self.state, ctx.user_id)
        if tid is not None and tid != ctx.tenant_id:
            self.state.sign_in(ctx.user_id, self.state.username, tid)
            self.after_sign_in()

    def after_restore(self) -> None:
        self.state.ctx = None  # baza je zamenjena – prijava ponovo
        self.relogin()

    # ---------------------------------------------------------------- statusna traka i periodične provere
    def update_status(self) -> None:
        if self.state.server is not None:
            from reklamacije.apps.desktop.server_ui import status_text

            disk = disk_status(self.state.store.paths.root)
            self.status.SetStatusText(status_text(self.state), 0)
            self.status.SetStatusText(_(f"Korisnik: {self.state.username}"), 1)
            self.status.SetStatusText(_(f"Disk: {disk.free_gb:.1f} GB slobodno") +
                                      (_(" – MALO PROSTORA!") if disk.low else ""), 2)
            newer = self.state.server.info.newer_program
            full = server_disk_warning(self.state.server.info.free_space)
            copies = self.state.server.info.backup_warning
            self.status.SetStatusText(_("SERVER: MALO PROSTORA NA DISKU!") if full else _("SERVER: POTREBNA PROVERA!") if copies else _("Dostupna je nova verzija programa") if newer else
                                      _(f"Računar: {self.server_cfg.device_name if self.server_cfg else ''}"), 3)
            if newer:
                self._newer_program_notice()
            self._server_disk_notice(full)
            if copies and not self._backup_told:  # jednom dok je program otvoren
                self._backup_told = True
                wx.CallAfter(lambda: self and wx.MessageBox(_(copies), _("Upozorenje servera"), wx.OK | wx.ICON_WARNING, self))
            return
        disk = disk_status(self.state.store.paths.root)
        last = self.state.settings.get_text(LAST_AUTO_BACKUP_KEY)
        try:
            last_txt = fmt_datetime(datetime.fromisoformat(last)) if last else _("nema")
        except ValueError:
            last_txt = _("nema")
        self.status.SetStatusText("●  " + _(CONNECTION_STATUS), 0)
        self.status.SetStatusText(_(f"Korisnik: {self.state.username}"), 1)
        self.status.SetStatusText(_(f"Disk: {disk.free_gb:.1f} GB slobodno") +
                                  (_(" – MALO PROSTORA!") if disk.low else ""), 2)
        self.status.SetStatusText(_(f"Poslednja automatska kopija: {last_txt}"), 3)

    def _server_disk_notice(self, text: str) -> None:
        """Malo prostora na serveru (ADR-061): poruka jednom, i ponovo kada server prestane da prima snimke."""
        free = self.state.server.info.free_space if self.state.server is not None else None
        level = 0 if not text or free is None else 2 if free < SERVER_RESERVE else 1
        if level > self._disk_told:
            wx.CallAfter(lambda: self and wx.MessageBox(_(text), _("Malo prostora na serveru"), wx.OK | wx.ICON_WARNING, self))
        if level or free is not None:
            self._disk_told = level

    def _newer_program_notice(self) -> None:
        """Server je iz novijeg izdanja (ADR-040): administratoru poruka, jednom dok je program otvoren;
        ostalima samo tekst u statusnoj traci. Rad se ne prekida."""
        if self._newer_told or not self.state.can(Action.MANAGE_ORG):
            return
        self._newer_told = True
        wx.CallAfter(self._tell_newer)

    def _tell_newer(self) -> None:
        if self:
            show_info(self, _("Server je nadograđen i postoji nova verzija programa za računare.\n\n"
                              "Ovaj računar i dalje radi. Nove mogućnosti dobija kada ga nadogradite: "
                              "Podešavanja → Program."))

    def _maybe_check_update(self) -> None:
        """Dnevna provera nadogradnje (ADR-031): samo ako ju je administrator uključio na ovom računaru;
        samo obaveštenje – nadogradnja ide preko Podešavanja → Program."""
        import threading
        from datetime import UTC, datetime

        from reklamacije.apps.desktop import preferences

        if not self:  # prozor je zatvoren pre isteka CallLater
            return
        st = self.state
        if st.ctx is None or not st.can(Action.MANAGE_ORG):
            return
        config, now = st.store.paths.config, datetime.now(UTC).isoformat()
        if not preferences.update_check_due(config, now):
            return
        preferences.save_update_check(config, True, now)

        def work() -> None:
            from reklamacije import __version__
            from reklamacije.infrastructure import online_update, update

            current = update.current_package()
            try:
                offer = online_update.check(current[1].version if current else __version__,
                                            current[1].target if current else update.target_name())
            except Exception as exc:  # noqa: BLE001 – bez interneta je uobičajeno; proba sutra
                log.info("Dnevna provera nadogradnje nije uspela: %s", exc)
                return
            if offer is not None:
                wx.CallAfter(self._update_available, offer.version)

        threading.Thread(target=work, name="provera-nadogradnje", daemon=True).start()

    def _update_available(self, version: str) -> None:
        if self:  # prozor možda više ne postoji
            show_info(self, _(f"Dostupna je nova verzija programa: {version}.\n\n"
                              "Nadogradnja: Podešavanja → Program → Proveri nadogradnju…"))

    def _on_slow_timer(self, _evt: wx.TimerEvent) -> None:
        self._maybe_check_update()
        if self.state.server is not None:  # rezervne kopije pravi server (ADR-028)
            self.refresh_badge()
            self.update_status()
            return
        try:
            if run_auto_backup_if_due(self.state):
                log.info("Automatska rezervna kopija napravljena")
        except Exception:  # noqa: BLE001
            log.exception("Automatska rezervna kopija nije uspela")
            self.status.SetStatusText(_("Automatska kopija NIJE uspela – napravite kopiju ručno."), 3)
            return
        self.refresh_badge()
        self.update_status()

    def on_close(self, evt: wx.CloseEvent) -> None:
        self.lock_timer.Stop()
        self.slow_timer.Stop()
        if self.background is not None:
            self.background.stop()
        self._save_window()
        self.Hide()  # odjava sa servera može potrajati nekoliko sekundi – prozor se odmah sklanja
        if self.state.ctx is not None:
            run_action(None, self.state.sign_out)
        evt.Skip()
        # glavni prozor = program: završava se i ako je ostao neki skriveni prozor (inače bi proces ostao
        # u pozadini, a nadogradnja čeka da se stara verzija zatvori)
        wx.CallAfter(wx.GetApp().ExitMainLoop)


def sign_in_flow(state: AppState, parent: wx.Window | None = None) -> bool:
    """Prijava i izbor firme. Vraća False ako korisnik odustane."""
    while True:
        dlg = LoginDialog(state)
        ok = dlg.ShowModal() == wx.ID_OK and dlg.user_id is not None
        user_id, username = dlg.user_id, dlg.username
        dlg.Destroy()
        if not ok or user_id is None:
            return False
        tid = choose_tenant(state, user_id)
        if tid is None:
            continue
        uid, chosen = user_id, tid
        run_action(parent, lambda: state.sign_in(uid, username, chosen))
        if state.ctx is None:
            continue
        return True
