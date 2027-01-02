"""Administracija: pravna lica i prodavnice, korisnici i ovlašćenja, poslovni partneri, katalog artikala."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

import wx

from reklamacije.apps.desktop import admin_dialogs as ad
from reklamacije.apps.desktop import theme
from reklamacije.apps.desktop.i18n import _
from reklamacije.apps.desktop.presenters import role_text
from reklamacije.core.complaints import lists
from reklamacije.core.complaints.activities import unpack
from reklamacije.core.complaints.lists import category_name
from reklamacije.apps.desktop.state import AppState
from reklamacije.apps.desktop.widgets import SimpleList, button, confirm, on_search, read_file, run_action, show_info
from reklamacije.core.security.permissions import Action, Scope
from reklamacije.core.services.users import UserRow
from reklamacije.core.text import natural_key


def _toolbar(parent: wx.Window, items: list[tuple[str, Callable[[wx.CommandEvent], None]]]) -> wx.BoxSizer:
    s = wx.BoxSizer(wx.HORIZONTAL)
    for label, handler in items:
        s.Add(button(parent, label, handler), 0, wx.RIGHT, 6)
    return s


def pick_xlsx(parent: wx.Window, title: str) -> Path | None:
    with wx.FileDialog(parent, title, wildcard="Excel (*.xlsx)|*.xlsx", style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST) as dlg:
        return Path(dlg.GetPath()) if dlg.ShowModal() == wx.ID_OK else None


def read_xlsx(parent: wx.Window, title: str) -> bytes | None:
    path = pick_xlsx(parent, title)
    return read_file(parent, path) if path else None


def save_example_xlsx(parent: wx.Window, default: str, content: Callable[[], bytes]) -> None:
    with wx.FileDialog(parent, _("Sačuvaj primer"), defaultFile=default, wildcard="Excel (*.xlsx)|*.xlsx",
                       style=wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT) as dlg:
        if dlg.ShowModal() != wx.ID_OK:
            return
        target = Path(dlg.GetPath())
    if target.suffix.lower() != ".xlsx":
        target = target.with_suffix(".xlsx")
    if run_action(parent, lambda: target.write_bytes(content())) is not None:
        show_info(parent, _(f"Primer je sačuvan:\n{target}"))


def confirm_import(parent: wx.Window, sheet: str, count: int, noun: str, sample: list[str],
                   warnings: list[str]) -> bool:
    notes = "\n".join(f"• {w}" for w in warnings[:8])
    more = _(f"\n… i još {len(warnings) - 8} napomena") if len(warnings) > 8 else ""
    if not count:
        show_info(parent, _(f"U fajlu nema {noun} za uvoz.") + ("\n\n" + notes if notes else ""))
        return False
    lines = "\n".join(f"  {x}" for x in sample[:3])
    return confirm(parent, _(f"List „{sheet}“: pronađeno {count} ({noun}), npr.:\n{lines}\n\n")
                   + (notes + more + "\n\n" if notes else "") + _("Uvesti?"))


def import_summary(added: int, updated: int, unchanged: int, duplicates: int) -> str:
    return _(f"Uvoz završen.\nNovih: {added}\nIzmenjenih: {updated}\nBez promene: {unchanged}\n"
             f"Ponovljeno u fajlu (preskočeno): {duplicates}")


def activity_names(stored: str | None) -> str:
    chosen = unpack(stored)
    return ", ".join(name for v, name, _cats in lists.current().activities if v in chosen)


class OrganizationView(wx.Panel):
    def __init__(self, parent: wx.Window, state: AppState, on_changed: Callable[[], None]) -> None:
        super().__init__(parent)
        self.SetBackgroundColour(theme.colour(theme.PAGE_BG))
        self.state, self.on_changed = state, on_changed
        s = wx.BoxSizer(wx.VERTICAL)
        s.Add(theme.heading(self, _("Organizacija")), 0, wx.ALL, 18)
        s.Add(theme.heading(self, _("Pravna lica"), 13), 0, wx.LEFT, 18)
        self.entities = SimpleList(self, [(_("Naziv"), 240), (_("PIB"), 110), (_("Matični broj"), 110),
                                          (_("Mesto"), 140), (_("Logo"), 60), (_("Delatnost"), 300)])
        self.entities.SetMinSize(wx.Size(-1, 150))
        self.entities.Bind(wx.EVT_LIST_ITEM_SELECTED, lambda _e: self._load_stores())
        self.entities.Bind(wx.EVT_LIST_ITEM_ACTIVATED, lambda _e: self._edit_entity(None))
        s.Add(self.entities, 0, wx.EXPAND | wx.ALL, 18)
        s.Add(_toolbar(self, [(_("Novo pravno lice…"), self._new_entity), (_("Izmeni…"), self._edit_entity),
                              (_("B2B numeracija…"), self._b2b_numbering),
                              (_("Šablon dokumenata…"), self._document_style), (_("Arhiviraj"), self._archive)]),
              0, wx.LEFT, 18)
        self.stores_title = theme.heading(self, _("Prodavnice"), 13)
        s.Add(self.stores_title, 0, wx.LEFT | wx.TOP, 18)
        self.stores = SimpleList(self, [(_("Naziv"), 220), (_("Oznaka"), 80), (_("Adresa"), 220), (_("Mesto"), 130),
                                        (_("Status"), 90)]
                                 + ([(_("Računar za unos"), 220)] if state.server is not None else []))
        self.stores.Bind(wx.EVT_LIST_ITEM_ACTIVATED, lambda _e: self._edit_store(None))
        s.Add(self.stores, 1, wx.EXPAND | wx.ALL, 18)
        items = [(_("Nova prodavnica…"), self._new_store), (_("Izmeni prodavnicu i numeraciju…"), self._edit_store)]
        # rad bez veze (ADR-045) – samo uz server koji to podržava
        if state.server is not None and state.server.info.actions is not None and state.supports("complaints", "receive_b2c"):
            items.append((_("Računar za unos…"), self._store_device))
        if state.supports("org", "delete_store"):  # izmena 32; stariji server ne briše prodavnice
            items.append((_("Obriši prodavnicu…"), self._delete_store))
        s.Add(_toolbar(self, items), 0, wx.LEFT | wx.BOTTOM, 18)
        self.SetSizer(s)

    def refresh_all(self, select: uuid.UUID | None = None) -> None:
        """Izabrano ostaje isto pravno lice (ili ``select``, npr. tek dodato) – inače bi nova prodavnica otišla u prvo."""
        current = self.entities.selected()
        wanted = select or (current.id if current is not None else None)
        ents = run_action(self, lambda: self.state.org.list_business_entities(self.state.user)) or []
        self.entities.set_rows([(e, [e.name, e.pib, e.maticni_broj, e.city, "da" if e.logo_ref else "",
                                    activity_names(e.activities)]) for e in ents])
        if ents:
            i = next((n for n, e in enumerate(ents) if e.id == wanted), 0)
            self.entities.Select(i)
            self.entities.EnsureVisible(i)
        self._load_stores()

    def _entity(self):  # noqa: ANN202
        e = self.entities.selected()
        if e is None:
            show_info(self, _("Izaberite pravno lice."))
        return e

    def _load_stores(self) -> None:
        e = self.entities.selected()
        stores = (run_action(self, lambda: self.state.org.list_stores(self.state.user, e.id)) or []) if e else []
        self.stores_title.SetLabel(_(f"Prodavnice – {e.name}") if e else _("Prodavnice"))
        self.stores.set_rows([(st, [st.name, st.code, st.address, st.city, "aktivna" if st.is_active else "neaktivna"]
                               + ([st.device_name or _("svi, samo uz vezu")] if self.state.server is not None else []))
                              for st in stores])

    def _run(self, dlg: wx.Dialog) -> None:
        if dlg.ShowModal() == wx.ID_OK:
            self.refresh_all(dlg.entity_id if isinstance(dlg, ad.EntityDialog) else None)
            self.on_changed()
        dlg.Destroy()

    def _new_entity(self, _evt: wx.CommandEvent) -> None:
        self._run(ad.EntityDialog(self, self.state))

    def _edit_entity(self, _evt: wx.CommandEvent | None) -> None:
        e = self._entity()
        if e is not None:
            self._run(ad.EntityDialog(self, self.state, e))

    def _b2b_numbering(self, _evt: wx.CommandEvent) -> None:
        e = self._entity()
        if e is not None:
            self._run(ad.B2BNumberingDialog(self, self.state, e))

    def _document_style(self, _evt: wx.CommandEvent) -> None:
        from reklamacije.apps.desktop.document_dialogs import DocumentStyleDialog

        e = self._entity()
        if e is not None:
            dlg = DocumentStyleDialog(self, self.state, e.id, e.name)
            dlg.ShowModal()
            dlg.Destroy()

    def _archive(self, _evt: wx.CommandEvent) -> None:
        e = self._entity()
        if e is not None and confirm(self, _(f"Arhivirati pravno lice „{e.name}“? Postojeće reklamacije ostaju "
                                             "sačuvane, ali se pravno lice više ne nudi za unos.")):
            run_action(self, lambda: self.state.org.archive_business_entity(self.state.user, e.id))
            self.refresh_all()
            self.on_changed()

    def _new_store(self, _evt: wx.CommandEvent) -> None:
        e = self._entity()
        if e is not None:
            self._run(ad.StoreDialog(self, self.state, e.id))

    def _edit_store(self, _evt: wx.CommandEvent | None) -> None:
        e, st = self.entities.selected(), self.stores.selected()
        if e is None or st is None:
            show_info(self, _("Izaberite prodavnicu."))
            return
        self._run(ad.StoreDialog(self, self.state, e.id, st))

    def _delete_store(self, _evt: wx.CommandEvent) -> None:
        st = self.stores.selected()
        if st is None:
            show_info(self, _("Izaberite prodavnicu."))
            return
        if not confirm(self, _(f"Obrisati prodavnicu „{st.name}“? Ovo se ne može vratiti.\n\n"
                               "Brisanje je moguće samo ako prodavnica nema nijednu reklamaciju. Ostale isključite: "
                               "„Izmeni prodavnicu i numeraciju…“ → „Aktivna“.")):
            return
        if run_action(self, lambda: self.state.org.delete_store(self.state.user, st.id) or True):
            show_info(self, _("Prodavnica je obrisana."))
            self.refresh_all()
            self.on_changed()

    def _store_device(self, _evt: wx.CommandEvent) -> None:
        from reklamacije.apps.desktop.unsent_ui import choose_store_device

        e, st = self.entities.selected(), self.stores.selected()
        if e is None or st is None:
            show_info(self, _("Izaberite prodavnicu."))
            return
        choose_store_device(self, self.state, e.id, st, self._load_stores)


def describe_scopes(state: AppState, scopes: tuple[Scope, ...]) -> str:
    if not scopes:
        return _("cela firma")
    names = {e.id: e.name for e in state.org.list_business_entities(state.user)}
    parts = []
    for sc in scopes:
        p = [names.get(sc.business_entity_id, "?") if sc.business_entity_id else _("sva pravna lica")]
        if sc.store_id:
            try:
                p.append(state.org.get_store(state.user, sc.store_id).name)
            except Exception:  # noqa: BLE001
                p.append("?")
        if sc.module:
            p.append(sc.module)
        parts.append(" / ".join(p))
    return "; ".join(parts)


class UsersView(wx.Panel):
    def __init__(self, parent: wx.Window, state: AppState) -> None:
        super().__init__(parent)
        self.SetBackgroundColour(theme.colour(theme.PAGE_BG))
        self.state = state
        s = wx.BoxSizer(wx.VERTICAL)
        s.Add(theme.heading(self, _("Korisnici i ovlašćenja")), 0, wx.ALL, 18)
        self.list = SimpleList(self, [(_("Ime i prezime"), 200), (_("Korisničko ime"), 140), (_("Prava"), 240),
                                      (_("Status"), 90), (_("Opseg"), 300),
                                      (_("Prodavci"), 200)])
        s.Add(self.list, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 18)
        top = _toolbar(self, [(_("Novi korisnik…"), self._new), (_("Izmeni…"), self._edit),
                              (_("Prava…"), self._role), (_("Opseg…"), self._add_scope),
                              (_("Cela firma"), self._clear_scopes), (_("Nova lozinka…"), self._reset)])
        s.Add(top, 0, wx.LEFT | wx.RIGHT | wx.TOP, 18)
        row = _toolbar(self, [(_("Prodavci…"), self._sellers), (_("Aktiviraj / deaktiviraj"), self._toggle),
                              (_("Obriši…"), self._delete)])
        # dugmad koja stariji server ne podržava se ne prikazuju (ADR-040)
        self.by_method = {"update_user": top.GetItem(1).GetWindow(), "set_sellers": row.GetItem(0).GetWindow(),
                          "delete_user": row.GetItem(2).GetWindow()}
        self.show_inactive = wx.CheckBox(self, label=_("Prikaži i neaktivne"))
        self.show_inactive.Bind(wx.EVT_CHECKBOX, lambda _e: self.refresh_all())
        row.Add(self.show_inactive, 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT, 12)
        s.Add(row, 0, wx.ALL, 18)
        s.Add(theme.muted(self, _("Bez opsega korisnik vidi celu firmu u okviru svoje uloge. Sa opsegom vidi samo\n"
                                  "navedena pravna lica / prodavnice / module.")), 0, wx.LEFT | wx.BOTTOM, 18)
        self.SetSizer(s)

    def refresh_all(self) -> None:
        for method, btn in self.by_method.items():
            btn.Show(self.state.supports("users", method))
        self.Layout()
        rows: list[UserRow] = run_action(self, lambda: self.state.users.list_users(self.state.user)) or []
        rows = sorted(rows, key=lambda r: natural_key(r.display_name or r.username))  # i uz stariji server
        if not self.show_inactive.GetValue():
            rows = [r for r in rows if r.active]
        self.list.set_rows([(r, [r.display_name, r.username, role_text(r.role, r.actions),
                                 "aktivan" if r.active else "neaktivan", describe_scopes(self.state, r.scopes),
                                 ", ".join(r.sellers)])
                            for r in rows])

    def _sel(self) -> UserRow | None:
        r = self.list.selected()
        if r is None:
            show_info(self, _("Izaberite korisnika."))
        return r

    def _new(self, _evt: wx.CommandEvent) -> None:
        dlg = ad.UserDialog(self, self.state)
        if dlg.ShowModal() == wx.ID_OK:
            self.refresh_all()
        dlg.Destroy()

    def _edit(self, _evt: wx.CommandEvent) -> None:
        r = self._sel()
        if r is None:
            return
        dlg = ad.EditUserDialog(self, self.state, r)
        if dlg.ShowModal() == wx.ID_OK:
            self.refresh_all()
        dlg.Destroy()

    def _sellers(self, _evt: wx.CommandEvent) -> None:
        r = self._sel()
        if r is None:
            return
        dlg = ad.SellersDialog(self, self.state, r)
        if dlg.ShowModal() == wx.ID_OK:
            self.refresh_all()
        dlg.Destroy()

    def _delete(self, _evt: wx.CommandEvent) -> None:
        r = self._sel()
        if r is None or not confirm(self, _(f"Obrisati korisnika {r.display_name} ({r.username})?\n\n"
                                            "Brisanje je moguće samo ako se korisnik nikad nije prijavio. "
                                            "Ko je već radio, ostaje u istoriji – njega deaktivirajte.")):
            return
        if run_action(self, lambda: self.state.users.delete_user(self.state.user, r.user_id) or True):
            show_info(self, _("Korisnik je obrisan."))
        self.refresh_all()

    def _role(self, _evt: wx.CommandEvent) -> None:
        r = self._sel()
        if r is None:
            return
        dlg = ad.RightsDialog(self, self.state, r.user_id, r.display_name, r.role, r.actions)
        if dlg.ShowModal() == wx.ID_OK:
            self.refresh_all()
        dlg.Destroy()

    def _add_scope(self, _evt: wx.CommandEvent) -> None:
        r = self._sel()
        if r is None:
            return
        dlg = ad.ScopeDialog(self, self.state)
        ok = dlg.ShowModal() == wx.ID_OK and dlg.scope is not None
        scope = dlg.scope
        dlg.Destroy()
        if not ok or scope is None:
            return
        scopes = [scope]
        if r.scopes:  # već ima opseg: novi ga zamenjuje (npr. premeštaj u drugu prodavnicu) ili se dodaje
            ask = wx.MessageDialog(self, _(f"{r.display_name} već ima opseg: {describe_scopes(self.state, r.scopes)}.\n\n"
                                           "Da li novi opseg zamenjuje postojeći ili se dodaje uz njega?"),
                                   _("Opseg"), wx.YES_NO | wx.CANCEL | wx.ICON_QUESTION)
            ask.SetYesNoCancelLabels(_("Zameni"), _("Dodaj uz postojeći"), _("Odustani"))
            answer = ask.ShowModal()
            ask.Destroy()
            if answer == wx.ID_CANCEL:
                return
            if answer == wx.ID_NO:
                scopes = [*r.scopes, scope]
        run_action(self, lambda: self.state.users.set_scopes(self.state.user, r.user_id, scopes))
        self.refresh_all()

    def _clear_scopes(self, _evt: wx.CommandEvent) -> None:
        r = self._sel()
        if r is not None and confirm(self, _(f"Ukloniti ograničenja opsega za {r.display_name}? Korisnik će "
                                             "videti celu firmu u okviru svoje uloge.")):
            run_action(self, lambda: self.state.users.set_scopes(self.state.user, r.user_id, []))
            self.refresh_all()

    def _reset(self, _evt: wx.CommandEvent) -> None:
        r = self._sel()
        if r is None:
            return
        dlg = wx.PasswordEntryDialog(self, _(f"Nova lozinka za {r.display_name}:"), _("Nova lozinka"))
        if dlg.ShowModal() == wx.ID_OK:
            pwd = dlg.GetValue().strip()  # kao pri prijavi: nalepljen razmak ne sme da ostane u lozinki
            if run_action(self, lambda: self.state.users.reset_password(self.state.user, r.user_id, pwd) or True):
                show_info(self, _("Lozinka je postavljena."))
        dlg.Destroy()

    def _toggle(self, _evt: wx.CommandEvent) -> None:
        r = self._sel()
        if r is not None:
            run_action(self, lambda: self.state.users.set_active(self.state.user, r.user_id, not r.active))
            self.refresh_all()


class _FirmCatalog(wx.Panel):
    """Zajedničko za artikle i partnere: podaci su pravnog lica izabranog u gornjoj traci (ADR-042)."""

    state: AppState
    list: SimpleList
    KIND = ""
    NOUN = ""

    def firm_bar(self, title: str) -> wx.BoxSizer:
        s = wx.BoxSizer(wx.VERTICAL)
        s.Add(theme.heading(self, title), 0, wx.BOTTOM, 4)
        self.firm = theme.muted(self, "")
        s.Add(self.firm)
        self.shared_row = wx.BoxSizer(wx.HORIZONTAL)
        self.shared_text = theme.muted(self, "")
        self.shared_btn = button(self, _("Dodeli ovoj firmi…"), self._assign)
        self.shared_row.Add(self.shared_text, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 10)
        self.shared_row.Add(self.shared_btn, 0, wx.ALIGN_CENTER_VERTICAL)
        s.Add(self.shared_row, 0, wx.TOP, 6)
        self.shared = 0
        return s

    @property
    def entity_id(self) -> uuid.UUID | None:
        return self.state.selection.business_entity_id

    def ready(self) -> bool:
        """Nov zapis mora da ima firmu."""
        if self.entity_id is None:
            show_info(self, _("Prvo unesite pravno lice (meni Organizacija)."))
            return False
        return True

    def refresh_firm(self) -> None:
        st = self.state
        self.names = {e.id: e.name for e in run_action(self, lambda: st.org.list_business_entities(st.user)) or []}
        if not st.catalog_by_entity:
            self.firm.SetLabel(_("Zajedničko za sve firme u programu (server je starija verzija)."))
        else:
            name = self.names.get(self.entity_id, "") if self.entity_id else ""
            self.firm.SetLabel(_(f"Firma: {name} (bira se gore, polje „Pravno lice“)") if name else "")
        self.shared = (run_action(self, lambda: st.catalog.count_shared(st.user, self.KIND)) or 0
                       if st.catalog_by_entity else 0)
        self.shared_text.SetLabel(_(f"Uneto ranije, vide ih sve firme – {self.NOUN}: {self.shared}"))
        self.shared_row.ShowItems(bool(self.shared))
        self.shared_btn.Show(bool(self.shared) and self.entity_id is not None and st.can(Action.MANAGE_ORG))
        self.Layout()

    def owner_name(self, row: Any) -> str:
        return self.names.get(row.business_entity_id, "?") if row.business_entity_id else _("sve firme")

    def _assign(self, _evt: wx.CommandEvent) -> None:
        eid = self.entity_id
        if eid is None:
            return
        name, row = self.names.get(eid, ""), self.list.selected()
        one = row if row is not None and row.business_entity_id is None else None
        text = _(f"Posle ovoga ih vidi samo firma „{name}“. Korišćeni u reklamacijama druge firme ostaju zajednički.")
        dlg = wx.MessageDialog(self, text, _(f"Dodela firmi „{name}“"), wx.YES_NO | wx.CANCEL | wx.ICON_QUESTION
                               if one is not None else wx.OK | wx.CANCEL | wx.ICON_QUESTION)
        if one is not None:
            dlg.SetYesNoCancelLabels(_("Samo izabrani"), _(f"Svi zajednički ({self.shared})"), _("Otkaži"))
        else:
            dlg.SetOKCancelLabels(_(f"Svi zajednički ({self.shared})"), _("Otkaži"))
        answer = dlg.ShowModal()
        dlg.Destroy()
        if answer == wx.ID_CANCEL:
            return
        ids = [one.id] if one is not None and answer == wx.ID_YES else None
        res = run_action(self, lambda: self.state.catalog.assign_to_entity(self.state.user, self.KIND, eid, ids))
        if res is not None:
            show_info(self, _(f"Dodeljeno firmi „{name}“: {res.assigned}.")
                      + (_(f"\nOstalo zajedničko (u reklamacijama druge firme): {res.kept}.") if res.kept else ""))
            self.refresh_all()

    def refresh_all(self) -> None:
        raise NotImplementedError


class PartnersView(_FirmCatalog):
    KIND, NOUN = "partners", "partnera"
    LIMIT = 1000

    def __init__(self, parent: wx.Window, state: AppState) -> None:
        super().__init__(parent)
        self.SetBackgroundColour(theme.colour(theme.PAGE_BG))
        self.state = state
        s = wx.BoxSizer(wx.VERTICAL)
        s.Add(self.firm_bar(_("Poslovni partneri (B2B)")), 0, wx.ALL, 18)
        self.search = wx.SearchCtrl(self, size=wx.Size(300, -1), style=wx.TE_PROCESS_ENTER)
        self.search.SetDescriptiveText(_("Naziv ili PIB…"))
        on_search(self.search, self.refresh_all)
        top = wx.BoxSizer(wx.HORIZONTAL)
        top.Add(self.search, 0, wx.RIGHT, 12)
        self.count = theme.muted(self, "")
        top.Add(self.count, 0, wx.ALIGN_CENTER_VERTICAL)
        s.Add(top, 0, wx.LEFT | wx.BOTTOM, 18)
        self.list = SimpleList(self, [(_("Naziv"), 240), (_("PIB"), 110), (_("Mesto"), 130), (_("Kontakt"), 160),
                                      (_("Rok odgovor"), 90), (_("Rok rešavanje"), 100), (_("Firma"), 160)])
        self.list.Bind(wx.EVT_LIST_ITEM_ACTIVATED, lambda _e: self._edit(None))
        s.Add(self.list, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 18)
        self.toolbar = _toolbar(self, [(_("Novi partner…"), self._new), (_("Izmeni…"), self._edit),
                                       (_("Uvezi iz Excel-a…"), self._import),
                                       (_("Sačuvaj primer Excel fajla…"), self._example)])
        s.Add(self.toolbar, 0, wx.ALL, 18)
        self.SetSizer(s)

    def refresh_all(self) -> None:
        self.refresh_firm()
        rows = run_action(self, lambda: self.state.catalog.search_partners(
            self.state.user, self.search.GetValue(), limit=self.LIMIT, entity_id=self.entity_id)) or []
        self.list.set_rows([(p, [p.name, p.pib, p.city, p.contact_person, str(p.agreed_response_days or ""),
                                 str(p.agreed_resolution_days or ""), self.owner_name(p)]) for p in rows])
        self.count.SetLabel(_(f"Prikazano prvih {len(rows)} – za ostale upišite naziv ili PIB.") if len(rows) >= self.LIMIT else "")
        self.Layout()

    def _new(self, _evt: wx.CommandEvent) -> None:
        if not self.state.can_any(Action.CATALOG):
            show_info(self, _("Nemate pravo unosa."))
            return
        if not self.ready():
            return
        dlg = ad.PartnerDialog(self, self.state, entity_id=self.entity_id)
        if dlg.ShowModal() == wx.ID_OK:
            self.refresh_all()
        dlg.Destroy()

    def _edit(self, _evt: wx.CommandEvent | None) -> None:
        p = self.list.selected()
        if p is None:
            show_info(self, _("Izaberite partnera."))
            return
        dlg = ad.PartnerDialog(self, self.state, p)
        if dlg.ShowModal() == wx.ID_OK:
            self.refresh_all()
        dlg.Destroy()

    def _import(self, _evt: wx.CommandEvent) -> None:
        from reklamacije.apps.desktop.import_dialogs import choose_layout
        from reklamacije.infrastructure.documents.partner_excel import FIELDS, detect_partners, read_partners

        if not self.state.can(Action.MANAGE_ORG):
            show_info(self, _("Uvoz partnera može da uradi samo administrator firme."))
            return
        if not self.ready():
            return
        data = read_xlsx(self, _("Izaberite Excel fajl sa poslovnim partnerima"))
        layout = choose_layout(self, data, FIELDS, detect_partners, _("poslovni partneri")) if data else None
        got = run_action(self, lambda: read_partners(data, layout)) if data and layout else None
        if got is None or not confirm_import(self, got.sheet, len(got.rows), _("partnera"),
                                             [f"{r.pib}  {r.name}" for r in got.rows], got.warnings):
            return
        res = run_action(self, lambda: self.state.catalog.import_partners(
            self.state.user, got.rows, entity_id=self.entity_id))
        if res is not None:
            show_info(self, import_summary(res.added, res.updated, res.unchanged, res.duplicates)
                      + _("\n\nUgovorene rokove partnera unesite ručno (Izmeni…)."))
            self.refresh_all()

    def _example(self, _evt: wx.CommandEvent) -> None:
        from reklamacije.infrastructure.documents.partner_excel import example_xlsx

        save_example_xlsx(self, "Primer-uvoz-partnera.xlsx", example_xlsx)


class ProductsView(_FirmCatalog):
    """Katalog artikala (šifra i naziv) – za brži unos reklamacija; uvoz iz Excel-a (ADR-025)."""

    KIND, NOUN = "products", "artikala"

    LIMIT = 1000

    def __init__(self, parent: wx.Window, state: AppState) -> None:
        super().__init__(parent)
        self.SetBackgroundColour(theme.colour(theme.PAGE_BG))
        self.state = state
        s = wx.BoxSizer(wx.VERTICAL)
        s.Add(self.firm_bar(_("Artikli (šifarnik)")), 0, wx.ALL, 18)
        self.search = wx.SearchCtrl(self, size=wx.Size(300, -1), style=wx.TE_PROCESS_ENTER)
        self.search.SetDescriptiveText(_("Šifra ili naziv…"))
        on_search(self.search, self.refresh_all)
        top = wx.BoxSizer(wx.HORIZONTAL)
        top.Add(self.search, 0, wx.RIGHT, 12)
        self.count = theme.muted(self, "")
        top.Add(self.count, 0, wx.ALIGN_CENTER_VERTICAL)
        s.Add(top, 0, wx.LEFT | wx.BOTTOM, 18)
        self.list = SimpleList(self, [(_("Šifra"), 120), (_("Naziv"), 380), (_("Vrsta robe"), 160), (_("Firma"), 180)])
        self.list.Bind(wx.EVT_LIST_ITEM_ACTIVATED, lambda _e: self._edit(None))
        s.Add(self.list, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 18)
        self.toolbar = _toolbar(self, [(_("Novi artikal…"), self._new), (_("Izmeni…"), self._edit),
                                       (_("Uvezi iz Excel-a…"), self._import),
                                       (_("Sačuvaj primer Excel fajla…"), self._example)])
        s.Add(self.toolbar, 0, wx.LEFT | wx.RIGHT | wx.TOP, 18)
        s.Add(theme.muted(self, _("Uvoz: prvi red tabele su zaglavlja „Šifra“ i „Naziv“ (po želji „Vrsta robe“). "
                                  "Postojeći artikal sa istom šifrom dobija novi naziv; ništa se ne briše.")),
              0, wx.ALL, 18)
        self.SetSizer(s)

    def refresh_all(self) -> None:
        u = self.state.user
        self.refresh_firm()
        rows = run_action(self, lambda: self.state.catalog.search_products(
            u, self.search.GetValue(), limit=self.LIMIT, entity_id=self.entity_id)) or []
        total = run_action(self, lambda: self.state.catalog.count_products(u, entity_id=self.entity_id)) or 0
        self.list.set_rows([(p, [p.code, p.name, category_name(p.category), self.owner_name(p)]) for p in rows])
        shown = _(f"prikazano prvih {len(rows)}") if len(rows) >= self.LIMIT else _(f"prikazano {len(rows)}")
        self.count.SetLabel(_(f"Ukupno artikala: {total} ({shown})"))
        self.Layout()

    def _new(self, _evt: wx.CommandEvent) -> None:
        if not self.state.can_any(Action.CATALOG):
            show_info(self, _("Nemate pravo unosa."))
            return
        if not self.ready():
            return
        dlg = ad.ProductDialog(self, self.state, entity_id=self.entity_id)
        if dlg.ShowModal() == wx.ID_OK:
            self.refresh_all()
        dlg.Destroy()

    def _edit(self, _evt: wx.CommandEvent | None) -> None:
        p = self.list.selected()
        if p is None:
            show_info(self, _("Izaberite artikal."))
            return
        dlg = ad.ProductDialog(self, self.state, p, entity_id=self.entity_id)
        if dlg.ShowModal() == wx.ID_OK:
            self.refresh_all()
        dlg.Destroy()

    def _import(self, _evt: wx.CommandEvent) -> None:
        from reklamacije.apps.desktop.import_dialogs import choose_layout
        from reklamacije.infrastructure.documents.product_excel import FIELDS, detect_products, read_products

        if not self.state.can(Action.MANAGE_ORG):
            show_info(self, _("Uvoz artikala može da uradi samo administrator firme."))
            return
        if not self.ready():
            return
        data = read_xlsx(self, _("Izaberite Excel fajl sa artiklima"))
        layout = choose_layout(self, data, FIELDS, detect_products, _("artikli")) if data else None
        got = run_action(self, lambda: read_products(
            data, layout, ad.catalog_categories(self.state, self.entity_id))) if data and layout else None
        if got is None or not confirm_import(self, got.sheet, len(got.rows), _("artikala"),
                                             [f"{r.code or '—'}  {r.name}" for r in got.rows], got.warnings):
            return
        if self.state.server is not None and not self.state.server.info.keeps_category and any(
                not r.category for r in got.rows):
            show_info(self, _("Neki artikli u fajlu nemaju vrstu robe. Za takav uvoz prvo nadogradite server na izmenu 36 "
                              "ili u Excel-u popunite kolonu „Vrsta robe“. Ništa nije uvezeno."))
            return
        res = run_action(self, lambda: self.state.catalog.import_products(
            self.state.user, got.rows, entity_id=self.entity_id))
        if res is not None:
            show_info(self, import_summary(res.added, res.updated, res.unchanged, res.duplicates))
            self.refresh_all()

    def _example(self, _evt: wx.CommandEvent) -> None:
        from reklamacije.infrastructure.documents.product_excel import example_xlsx

        save_example_xlsx(self, "Primer-uvoz-artikala.xlsx", lambda: example_xlsx(
            ad.catalog_categories(self.state, self.entity_id)))
