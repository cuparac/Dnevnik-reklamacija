"""Unos reklamacije (B2C/B2B), stavke, prilozi, promena statusa i zakonski događaji."""

from __future__ import annotations

import mimetypes
import textwrap
import uuid
from decimal import Decimal
from pathlib import Path
from typing import Any

import wx
import wx.lib.scrolledpanel as scrolled

from reklamacije.apps.desktop import theme
from reklamacije.apps.desktop.admin_dialogs import PartnerDialog
from reklamacije.apps.desktop.i18n import _
from reklamacije.apps.desktop.presenters import (
    DECISION_LABELS, DELIVERY_LABELS, default_received_time, fmt_date, fmt_decimal, fmt_money, fmt_quantity, fmt_size,
    parse_date, parse_datetime, parse_int, status_label,
)
from reklamacije.apps.desktop.state import AppState
from reklamacije.apps.desktop.video_ui import SENT, VideoFile, send_video, server_takes_videos
from reklamacije.apps.desktop.widgets import (
    Form, FormDialog, SimpleList, button, confirm, on_search, place_dialog, read_file, run_action, show_error, show_info,
)
from reklamacije.core.complaints import adr, checks, lists, messages, replies
from reklamacije.core.complaints.activities import unpack
from reklamacije.core.complaints.enums import (
    Decision, DeliveryMethod, GoodsCategory, Module,
)
from reklamacije.core.complaints.serials import display_serials, normalize_serials
from reklamacije.core.complaints.status import DECISIONS, FINAL, TRANSITIONS, Status
from reklamacije.core.complaints.video import KIND as VIDEO, is_video
from reklamacije.core.errors import ValidationError
from reklamacije.core.security.permissions import Action
from reklamacije.core.services.complaints import (
    MAX_ATTACHMENT, AttachmentInput, B2BInput, B2CInput, ConsumerData, ItemInput, SaveResult,
    required_response, with_refund_receipt,
)
from reklamacije.core.text import parse_number
from reklamacije.infrastructure.database.models import Complaint

ATTACHMENT_KINDS = [("foto", "Fotografija"), ("racun", "Račun / dokaz kupovine"), ("dokument", "Dokument"), ("video", "Video snimak")]


class ItemDialog(FormDialog):
    """Dodavanje ili izmena artikla (``item`` = postojeći artikal za izmenu)."""

    def __init__(self, parent: wx.Window, module: Module, item: ItemInput | None = None,
                 state: AppState | None = None, entity_id: uuid.UUID | None = None) -> None:
        super().__init__(parent, _("Izmena artikla") if item else _("Artikal"), cols=1)
        self.state, self.entity_id = state, entity_id
        f = self.form
        f.text("name", _("Naziv artikla"), item.name if item else "", required=True, width=260)
        f.text("code", _("Šifra artikla"), item.code if item else "")
        f.text("qty", _("Količina"), fmt_quantity(item.quantity) if item else "1", required=True)
        f.text("serial", _("Serijski brojevi (jedan po redu)"), item.serial_number if item else "", multiline=True,
               width=260)
        f.text("price", _("Prodajna cena (RSD)"), fmt_decimal(item.price) if item else "")
        if module is Module.B2B:
            f.text("purchase", _("Nabavna cena (RSD)"), fmt_decimal(item.purchase_price) if item else "")
        f.text("defect", _("Opis nedostatka"), item.defect_description if item else "", multiline=True, width=260)
        self.module = module
        self.product_id = item.product_id if item else None
        self.item: ItemInput | None = None
        self.product_code = item.code if item and item.product_id else ""
        self.finish(_("Sačuvaj") if item else _("Dodaj"))
        if state is not None and state.can_any(Action.VIEW):
            self._catalog_row()

    def _catalog_row(self) -> None:
        """Pretraga šifarnika: dok se kuca, ispod polja se prikazuju predlozi (po šifri ili nazivu)."""
        box = wx.BoxSizer(wx.VERTICAL)
        row = wx.BoxSizer(wx.HORIZONTAL)
        row.Add(wx.StaticText(self.body, label=_("Iz šifarnika:")), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 10)
        self.lookup = wx.SearchCtrl(self.body, size=wx.Size(300, -1), style=wx.TE_PROCESS_ENTER)
        self.lookup.SetDescriptiveText(_("Kucajte šifru ili deo naziva"))
        self.lookup.Bind(wx.EVT_TEXT, lambda _e: self._suggest_later())
        on_search(self.lookup, self._pick_product)
        self.lookup.Bind(wx.EVT_KEY_DOWN, self._lookup_key)
        row.Add(self.lookup, 1)
        box.Add(row, 0, wx.EXPAND)
        self.suggestions = wx.ListBox(self.body, size=wx.Size(-1, 120), style=wx.LB_SINGLE)
        self.suggestions.Bind(wx.EVT_LISTBOX_DCLICK, lambda _e: self._pick_product())
        self.suggestions.Bind(wx.EVT_KEY_DOWN, self._list_key)
        self.suggestions.Hide()
        self.Bind(wx.EVT_WINDOW_DESTROY, self._on_destroy)
        box.Add(self.suggestions, 0, wx.EXPAND | wx.TOP, 4)
        self.found: list[Any] = []
        self._timer: wx.CallLater | None = None
        body = self.body.GetSizer()
        body.Insert(0, box, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 16)
        self.GetSizer().SetSizeHints(self)
        self.SetMinSize(self.GetSize())
        self.lookup.SetFocus()

    def _on_destroy(self, evt: wx.WindowDestroyEvent) -> None:
        if evt.GetEventObject() is self and self._timer is not None:
            self._timer.Stop()
        evt.Skip()

    def _suggest_later(self) -> None:
        if self._timer is not None:
            self._timer.Stop()
        self._timer = wx.CallLater(200, self._suggest)  # ne traži posle svakog slova dok se brzo kuca

    def _suggest(self) -> None:
        state = self.state
        assert state is not None
        if not self.lookup:  # prozor je zatvoren pre isteka pauze
            return
        text = self.lookup.GetValue().strip()
        found = [] if not text else (run_action(self, lambda: state.catalog.suggest_products(
            state.user, text, entity_id=self.entity_id)) or [])
        self.found = found
        self.suggestions.Set([f"{p.code or '—'}   {p.name}" for p in found] if found or not text
                             else [_("Nema artikla u šifarniku – naziv i šifru unesite ručno.")])
        if found:
            self.suggestions.SetSelection(0)
        show = bool(text)
        if show != self.suggestions.IsShown():
            self.suggestions.Show(show)
            self.GetSizer().SetSizeHints(self)
            self.Layout()

    def _lookup_key(self, evt: wx.KeyEvent) -> None:
        if evt.GetKeyCode() in (wx.WXK_DOWN, wx.WXK_UP) and self.found:
            i = self.suggestions.GetSelection() + (1 if evt.GetKeyCode() == wx.WXK_DOWN else -1)
            self.suggestions.SetSelection(max(0, min(i, len(self.found) - 1)))
            return
        evt.Skip()

    def _list_key(self, evt: wx.KeyEvent) -> None:
        if evt.GetKeyCode() in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER):
            self._pick_product()
            return
        evt.Skip()

    def _pick_product(self) -> None:
        if self._timer is not None and self._timer.IsRunning():
            self._timer.Stop()
            self._suggest()  # Enter pre isteka pauze – predlozi za ceo uneti tekst
        if not self.found:
            return
        i = self.suggestions.GetSelection()
        p = self.found[i if 0 <= i < len(self.found) else 0]
        name, code = self.form.fields["name"], self.form.fields["code"]
        assert isinstance(name, wx.TextCtrl) and isinstance(code, wx.TextCtrl)
        name.ChangeValue(p.name)
        code.ChangeValue(p.code)
        self.product_id, self.product_code = p.id, p.code
        self.lookup.ChangeValue("")
        self.found = []
        self.suggestions.Hide()
        self.Layout()
        self.form.fields["serial"].SetFocus()

    def submit(self) -> bool:
        f = self.form
        qty = parse_number(f.get("qty"), _("Količina"))
        if qty is None:
            raise ValidationError(_("Količina: unesite broj."))
        if self.product_id is not None and f.get("code") != self.product_code:
            self.product_id = None  # šifra ručno promenjena – više nije artikal iz šifarnika
        self.item = ItemInput(
            name=f.get("name"), code=f.get("code"), serial_number=f.get("serial"), quantity=qty,
            product_id=self.product_id,
            price=parse_number(f.get("price"), _("Cena"), price=True),
            purchase_price=parse_number(f.get("purchase"), _("Nabavna cena"), price=True) if self.module is Module.B2B else None,
            defect_description=f.get("defect"))
        if not self.item.name:
            raise ValidationError(_("Naziv artikla je obavezan."))
        if qty <= 0:
            raise ValidationError(_("Količina mora biti veća od nule."))
        self.item.serial_number = normalize_serials(self.item.serial_number, qty)  # greška odmah, ne tek pri čuvanju
        return True


class _ItemsAndFiles:
    """Lista artikala i priloga u formi za unos."""

    def __init__(self, dlg: ComplaintFormDialog, parent: wx.Window, module: Module) -> None:
        self.dlg, self.module = dlg, module
        self.items: list[ItemInput] = []
        self.files: list[AttachmentInput | VideoFile] = []
        self.sizer = wx.BoxSizer(wx.VERTICAL)
        self.sizer.Add(theme.heading(parent, _("Artikli"), 13), 0, wx.TOP | wx.BOTTOM, 6)
        self.item_list = SimpleList(parent, [(_("Naziv"), 220), (_("Šifra"), 90), (_("Serijski broj"), 110),
                                             (_("Količina"), 70), (_("Cena"), 110)])
        self.sizer.Add(self.item_list, 0, wx.EXPAND)
        row = wx.BoxSizer(wx.HORIZONTAL)
        row.Add(button(parent, _("Dodaj artikal…"), self._add_item), 0, wx.RIGHT, 6)
        row.Add(button(parent, _("Izmeni izabrani…"), self._edit_item), 0, wx.RIGHT, 6)
        row.Add(button(parent, _("Ukloni izabrani"), self._remove_item))
        self.item_list.Bind(wx.EVT_LIST_ITEM_ACTIVATED, self._edit_item)  # dvoklik = izmena
        self.sizer.Add(row, 0, wx.TOP, 6)
        self.sizer.Add(theme.heading(parent, _("Fotografije i dokumentacija"), 13), 0, wx.TOP | wx.BOTTOM, 6)
        self.file_list = SimpleList(parent, [(_("Fajl"), 260), (_("Vrsta"), 160), (_("Veličina"), 90)])
        self.sizer.Add(self.file_list, 0, wx.EXPAND)
        row = wx.BoxSizer(wx.HORIZONTAL)
        row.Add(button(parent, _("Dodaj fajlove…"), self._add_files), 0, wx.RIGHT, 6)
        row.Add(button(parent, _("Pregledaj"), self._view_file), 0, wx.RIGHT, 6)
        self.file_list.Bind(wx.EVT_LIST_ITEM_ACTIVATED, self._view_file)  # dvoklik = pregled
        row.Add(button(parent, _("Ukloni izabrani"), self._remove_file))
        self.sizer.Add(row, 0, wx.TOP, 6)

    def _refresh(self) -> None:
        self.item_list.set_rows([(it, [it.name, it.code, display_serials(it.serial_number), fmt_quantity(it.quantity),
                                       fmt_money(it.price)]) for it in self.items])
        kinds = dict(ATTACHMENT_KINDS)
        self.file_list.set_rows([(a, [a.filename, kinds.get(a.kind, a.kind), fmt_size(_size(a))])
                                 for a in self.files])
        # liste rastu sa dodavanjem (prazne se ne prikazuju), prozor prati sadržaj
        self.item_list.fit_rows()
        self.file_list.fit_rows()
        self.dlg.refit()

    def _add_item(self, _evt: wx.CommandEvent) -> None:
        dlg = ItemDialog(self.dlg, self.module, state=self.dlg.state, entity_id=self.dlg.entity_id)
        if dlg.ShowModal() == wx.ID_OK and dlg.item is not None:
            self.items.append(dlg.item)
            self._refresh()
        dlg.Destroy()

    def _edit_item(self, _evt: wx.Event) -> None:
        it = self.item_list.selected()
        if it is None:
            show_error(self.dlg, _("Izaberite artikal u listi."))
            return
        dlg = ItemDialog(self.dlg, self.module, it, state=self.dlg.state, entity_id=self.dlg.entity_id)
        if dlg.ShowModal() == wx.ID_OK and dlg.item is not None:
            self.items[self.items.index(it)] = dlg.item
            self._refresh()
        dlg.Destroy()

    def _remove_item(self, _evt: wx.CommandEvent) -> None:
        it = self.item_list.selected()
        if it is not None:
            self.items.remove(it)
            self._refresh()

    def _add_files(self, _evt: wx.CommandEvent) -> None:
        for a in pick_attachments(self.dlg, self.dlg.state):
            self.files.append(a)
        self._refresh()

    def _view_file(self, _evt: wx.Event) -> None:
        from reklamacije.apps.desktop.attachment_view import previewable, show_larger

        a = self.file_list.selected()
        if a is None:
            show_error(self.dlg, _("Izaberite fajl u listi."))
        elif isinstance(a, AttachmentInput) and previewable(a.filename):
            show_larger(self.dlg, a.filename, a.data)
        else:
            show_error(self.dlg, _("U programu mogu da se pregledaju slike, PDF, Word (.docx) i Excel (.xlsx). "
                                 "Ostale fajlove i video snimke otvorite na računaru."),
                       _("Pregled"))

    def _remove_file(self, _evt: wx.CommandEvent) -> None:
        a = self.file_list.selected()
        if a is not None:
            self.files.remove(a)
            self._refresh()


def _size(a: AttachmentInput | VideoFile) -> int:
    return a.size if isinstance(a, VideoFile) else len(a.data)


def pick_attachments(parent: wx.Window, state: AppState) -> list[AttachmentInput | VideoFile]:
    """Izabrani fajlovi; fotografije se smanjuju po podešavanju firme (ADR-033, ADR-056), a snimke smanjuje server."""
    from reklamacije.apps.desktop.photos import prepare_photo
    from reklamacije.core.services.settings import PHOTO_MAX_KEY

    max_px = state.settings.get_int(PHOTO_MAX_KEY)
    out: list[AttachmentInput | VideoFile] = []
    with wx.FileDialog(parent, _("Izaberite fotografije, snimke ili dokumente"),
                       wildcard=_("Slike, snimci i dokumenti") + " (*.jpg;*.png;*.heic;*.mp4;*.mov;*.pdf;*.docx;*.xlsx…)|"
                       "*.jpg;*.jpeg;*.png;*.heic;*.mp4;*.mov;*.m4v;*.3gp;*.webm;*.pdf;*.doc;*.docx;*.xlsx|" + _("Svi fajlovi") + " (*.*)|*.*",
                       style=wx.FD_OPEN | wx.FD_MULTIPLE | wx.FD_FILE_MUST_EXIST) as dlg:
        if dlg.ShowModal() != wx.ID_OK:
            return out
        paths = [Path(p) for p in dlg.GetPaths()]
    for p in paths:
        try:
            size = p.stat().st_size
        except OSError:
            size = 0  # čitanje ispod javlja zašto fajl nije dostupan
        if is_video(p.name) and size and server_takes_videos(state):
            out.append(VideoFile(p, size))
            continue
        if size > MAX_ATTACHMENT:
            wx.MessageBox(_(f"Fajl „{p.name}“ je veći od 50 MB i neće biti dodat.")
                          + (_("\n\nVeće snimke prima server od izmene 23.") if is_video(p.name) else ""), _("Prilog"),
                          wx.OK | wx.ICON_WARNING, parent)
            continue
        mime = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
        kind = "foto" if mime.startswith("image/") else VIDEO if is_video(p.name) else "dokument"
        data = read_file(parent, p)
        if data is None:
            continue
        with wx.BusyCursor():
            name, data, mime = prepare_photo(p.name, data, mime, max_px)
        out.append(AttachmentInput(name, data, kind, mime))
    return out


def _important(warnings: list[str]) -> list[str]:
    return [w for w in warnings if "čeka pravnu proveru" not in w and not w.startswith("N4")]


class ComplaintFormDialog(wx.Dialog):
    """Nova reklamacija. B2C: podaci prodavnice se popunjavaju automatski."""

    def __init__(self, parent: wx.Window, state: AppState, module: Module, *,
                 store_id: uuid.UUID | None, entity_id: uuid.UUID) -> None:
        title = _("Nova B2C reklamacija (maloprodaja)") if module is Module.B2C else _("Nova B2B reklamacija (veleprodaja)")
        super().__init__(parent, title=title, size=wx.Size(1010, 600),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER | wx.MAXIMIZE_BOX)
        self.state, self.module, self.entity_id, self.store_id = state, module, entity_id, store_id
        self.result: SaveResult | None = None
        panel = scrolled.ScrolledPanel(self)
        self.panel = panel
        s = wx.BoxSizer(wx.VERTICAL)
        now_d, now_t = default_received_time(state.clock())

        ent = state.org.get_business_entity(state.user, entity_id)
        if module is Module.B2C:
            assert store_id is not None
            store = state.org.get_store(state.user, store_id)
            place = ", ".join(x for x in (store.address.strip(), f"{store.postal_code} {store.city}".strip()) if x)
            info = (f"{ent.name}{' – PIB ' + ent.pib if ent.pib else ''}\n{store.name}"
                    f"{' (' + store.code + ')' if store.code else ''}{', ' + place if place else ''}")
            s.Add(theme.heading(panel, _("Prodavnica (popunjeno automatski)"), 13), 0, wx.BOTTOM, 4)
            s.Add(theme.muted(panel, info), 0, wx.BOTTOM, 10)
            s.Add(theme.heading(panel, _("Potrošač"), 13), 0, wx.BOTTOM, 6)
            self.consumer = Form(panel)
            c = self.consumer
            c.text("name", _("Ime i prezime"), required=True)
            c.text("phone", _("Telefon (ili e-mail)"), required=True)
            c.text("address", _("Adresa"))
            c.text("email", _("E-mail (ili telefon)"), required=True)
            c.combo("city", _("Mesto (izaberite ili upišite)"), adr.CITIES)
            c.text("postal_code", _("Poštanski broj"))
            s.Add(c.grid, 0, wx.EXPAND | wx.BOTTOM, 6)
            s.Add(theme.muted(panel, _("Unosite samo podatke potrebne za komunikaciju sa potrošačem. Prema mestu se kupcu navodi telo za vansudsko\n"
                                   "rešavanje spora; ako je mesto prazno, uzima se mesto prodavnice.")), 0, wx.BOTTOM, 10)
        else:
            s.Add(theme.heading(panel, _("Poslovni partner"), 13), 0, wx.BOTTOM, 6)
            row = wx.BoxSizer(wx.HORIZONTAL)
            self.partner_choice = wx.Choice(panel, size=wx.Size(380, -1))
            row.Add(self.partner_choice, 0, wx.RIGHT, 8)
            row.Add(button(panel, _("Novi partner…"), self._new_partner))
            s.Add(row, 0, wx.BOTTOM, 4)
            self.partner_info = theme.muted(panel, "")
            s.Add(self.partner_info, 0, wx.BOTTOM, 10)
            self.partner_choice.Bind(wx.EVT_CHOICE, lambda _e: self._partner_changed())
            self._load_partners()

        s.Add(theme.heading(panel, _("Podaci o reklamaciji"), 13), 0, wx.BOTTOM, 6)
        self.form = Form(panel)
        f = self.form
        f.date("date", _("Datum prijema"), now_d, required=True)
        f.time("time", _("Vreme prijema"), now_t, required=True)
        f.choice("category", _("Vrsta robe/usluge"), [(v, _(t)) for v, t in lists.categories_for(unpack(ent.activities))],
                 GoodsCategory.OSTALO.value)
        if module is Module.B2C:
            f.choice("method", _("Način prijema"), [(v, _(t)) for v, t in lists.current().receipts])
            f.text("proof", _("Račun / dokaz kupovine"), hint=_("broj računa ili opis dokaza"), required=True)
            f.date("purchase", _("Datum kupovine"), required=True)
            f.choice("request", _("Zahtev potrošača"), [(None, _("— izaberite —"))] +
                     [(v, _(t)) for v, t in lists.current().requests], required=True)
            f.text("request_note", _("Obrazloženje zahteva"))
            f.text("defect", _("Opis nedostatka"), multiline=True, width=300, required=True)
            f.text("statement", _("Izjava potrošača"), multiline=True, width=300)
            f.text("note", _("Napomena zaposlenog"), multiline=True, width=300)
            f.check("on_receipt", _("Rešeno odmah pri prijemu"))
        else:
            f.text("invoice", _("Broj fakture"))
            f.text("delivery_note", _("Broj otpremnice"))
            f.date("delivery_date", _("Datum isporuke"))
            f.text("resp_days", _("Rok za odgovor (dana)"), hint=_("prazno = iz ugovora sa partnerom"))
            f.text("res_days", _("Rok za rešavanje (dana)"), hint=_("prazno = iz ugovora sa partnerom"))
            f.spacer()
            f.text("defect", _("Opis nedostatka"), multiline=True, width=300, required=True)
            f.text("note", _("Napomena zaposlenog"), multiline=True, width=300)
        s.Add(f.grid, 0, wx.EXPAND | wx.BOTTOM, 10)
        self.lists = _ItemsAndFiles(self, panel, module)
        s.Add(self.lists.sizer, 0, wx.EXPAND)
        outer_panel = wx.BoxSizer(wx.VERTICAL)
        outer_panel.Add(s, 1, wx.EXPAND | wx.ALL, 16)
        panel.SetSizer(outer_panel)
        panel.SetupScrolling(scroll_x=False)

        btns = wx.StdDialogButtonSizer()
        ok = wx.Button(self, wx.ID_OK, _("Sačuvaj reklamaciju"))
        ok.SetDefault()
        btns.AddButton(ok)
        btns.AddButton(wx.Button(self, wx.ID_CANCEL, _("Otkaži")))
        btns.Realize()
        ok.Bind(wx.EVT_BUTTON, self._on_save)
        outer = wx.BoxSizer(wx.VERTICAL)
        outer.Add(panel, 1, wx.EXPAND)
        outer.Add(btns, 0, wx.ALL | wx.ALIGN_RIGHT, 12)
        self.SetSizer(outer)
        self.lists.item_list.fit_rows()
        self.lists.file_list.fit_rows()
        self.refit()
        place_dialog(self)

    def refit(self) -> None:
        """Visina prozora po sadržaju (sve staje bez pomeranja); klizač samo kad je ekran manji."""
        self.panel.Layout()
        need = self.panel.GetSizer().GetMinSize().height
        buttons = self.GetClientSize().height - self.panel.GetSize().height
        frame = self.GetSize().height - self.GetClientSize().height
        idx = wx.Display.GetFromWindow(self)
        area = wx.Display(idx if idx != wx.NOT_FOUND else 0).GetClientArea()
        height = max(420, min(need + buttons + frame, area.height - 20))
        if height != self.GetSize().height:
            self.SetSize(wx.Size(self.GetSize().width, height))
            pos = self.GetPosition()
            if pos.y + height > area.bottom:  # prozor ne izlazi ispod ekrana
                self.Move(wx.Point(pos.x, max(area.top, area.bottom - height)))
        self.Layout()
        self.panel.FitInside()

    # ---- partneri (B2B)
    def _load_partners(self, select: uuid.UUID | None = None) -> None:
        self.partners = self.state.catalog.search_partners(self.state.user, "", limit=100_000, entity_id=self.entity_id)
        self.partner_choice.Set([_("— izaberite —")] * bool(self.partners) + [f"{p.name}{'  (PIB ' + p.pib + ')' if p.pib else ''}" for p in self.partners])
        if self.partners:
            idx = next((i for i, p in enumerate(self.partners, 1) if p.id == select), 0)
            self.partner_choice.SetSelection(idx)
        self._partner_changed()

    def _partner_changed(self) -> None:
        i = self.partner_choice.GetSelection()
        if i == wx.NOT_FOUND or not self.partners:
            self.partner_info.SetLabel(_("Nema partnera – dodajte novog."))
            return
        if i == 0:
            self.partner_info.SetLabel(_("Izaberite partnera sa spiska ili dodajte novog."))
            return
        p = self.partners[i - 1]
        days = (f"ugovoreno: odgovor {p.agreed_response_days or '–'} / rešavanje {p.agreed_resolution_days or '–'} "
                f"{'radnih' if p.agreed_day_type == 'working' else 'kalendarskih'} dana")
        self.partner_info.SetLabel(f"{p.address} {p.city} · {p.contact_person} {p.phone} · {days}".strip(" ·"))

    def _new_partner(self, _evt: wx.CommandEvent) -> None:
        dlg = PartnerDialog(self, self.state, entity_id=self.entity_id)
        if dlg.ShowModal() == wx.ID_OK:
            self._load_partners(dlg.partner_id)
        dlg.Destroy()

    # ---- čuvanje
    def _on_save(self, _evt: wx.CommandEvent) -> None:
        result = run_action(self, self._save)
        if result is None:
            return
        self.result = result
        # snimci idu posle čuvanja: prekid slanja ne dira već sačuvanu reklamaciju (ADR-061)
        videos = [a for a in self.lists.files if isinstance(a, VideoFile)]
        unsent = [v.filename for v in videos if not send_video(self, self.state, result.complaint_id, v)]
        msg = _(f"Reklamacija je sačuvana pod brojem {result.number}.")
        extra = _important(result.warnings)
        if len(videos) > len(unsent):
            extra.append(_(SENT))
        if unsent:
            extra.append(_(f"Snimak nije poslat: {', '.join(unsent)}. Dodajte ga iz otvorene reklamacije, na kartici Prilozi."))
        if extra:
            msg += "\n\n" + _("Napomene:") + "\n• " + "\n• ".join(extra)
        show_info(self, msg, _("Sačuvano"))
        self.EndModal(wx.ID_OK)

    def _save(self) -> SaveResult:
        f = self.form
        received = parse_datetime(f.get("date"), f.get("time"))
        if received > self.state.clock().astimezone().replace(tzinfo=None) + _TOLERANCE:
            raise ValidationError(_("Datum prijema ne može biti u budućnosti."))
        if not self.lists.items:
            raise ValidationError(_("Dodajte najmanje jedan artikal."))
        files = [a for a in self.lists.files if isinstance(a, AttachmentInput)]
        if self.module is Module.B2C:
            assert self.store_id is not None
            c = self.consumer
            data = B2CInput(
                store_id=self.store_id,
                consumer=ConsumerData(name=c.get("name"), address=c.get("address"), city=c.get("city"),
                                      postal_code=c.get("postal_code"), phone=c.get("phone"), email=c.get("email")),
                items=self.lists.items, received_at=received, receipt_method=f.value("method"),
                proof_of_purchase=f.get("proof"), purchase_date=parse_date(f.get("purchase"), _("Datum kupovine"),
                                                                           required=False),
                goods_category=f.value("category"), defect_description=f.get("defect"),
                consumer_statement=f.get("statement"), consumer_request=f.value("request"),
                consumer_request_note=f.get("request_note"), employee_note=f.get("note"),
                resolved_on_receipt=bool(f.value("on_receipt")), attachments=files)
            # i ovde: stariji server ovo ne proverava, a bez veze se unos šalje tek kasnije
            checks.check_entry(data.receipt_method, data.resolved_on_receipt, data.purchase_date, received.date())
            return self.state.complaints.create_b2c(self.state.user, data)
        i = self.partner_choice.GetSelection()
        if i <= 0 or not self.partners:  # 0 je „— izaberite —“
            raise ValidationError(_("Izaberite poslovnog partnera."))
        data2 = B2BInput(
            business_entity_id=self.entity_id, partner_id=self.partners[i - 1].id, items=self.lists.items,
            received_at=received, invoice_number=f.get("invoice"), delivery_note_number=f.get("delivery_note"),
            delivery_date=parse_date(f.get("delivery_date"), _("Datum isporuke"), required=False),
            defect_description=f.get("defect"), employee_note=f.get("note"), goods_category=f.value("category"),
            agreed_response_days=parse_int(f.get("resp_days"), _("Rok za odgovor"), minimum=1, maximum=365),
            agreed_resolution_days=parse_int(f.get("res_days"), _("Rok za rešavanje"), minimum=1, maximum=365),
            attachments=files)
        return self.state.complaints.create_b2b(self.state.user, data2)


from datetime import date, timedelta  # noqa: E402

_TOLERANCE = timedelta(minutes=5)


# ------------------------------------------------------------------ statusi i događaji
def allowed_statuses(state: AppState, c: Complaint) -> list[Status]:
    """Prelazi koje korisnik sme da izvrši (provera i u servisu)."""
    out = []
    if c.status not in TRANSITIONS:  # status iz novije verzije servera – program ga samo prikazuje (ADR-040)
        return out
    for st in sorted(TRANSITIONS[Status(c.status)], key=list(Status).index):
        action = Action.APPROVE if st in DECISIONS else Action.DELETE if st is Status.STORNIRANA else Action.EDIT
        if state.can(action, business_entity_id=c.business_entity_id, store_id=c.store_id, module=c.module):
            out.append(st)
    return out


class StatusDialog(FormDialog):
    def __init__(self, parent: wx.Window, state: AppState, c: Complaint) -> None:
        super().__init__(parent, _(f"Promena statusa – {c.number_display}"), cols=1)
        self.state, self.c = state, c
        options = allowed_statuses(state, c)
        self.form.text("current", _("Trenutni status"), status_label(c.status), readonly=True)
        self.form.choice("new", _("Novi status"), [(st, status_label(st)) for st in options])
        self.form.text("note", _("Napomena"), multiline=True, width=320)
        self.finish(note=_("Storniranje zahteva obrazloženje; broj reklamacije se ne oslobađa."))

    def submit(self) -> bool:
        new = self.form.value("new")
        if new is None:
            raise ValidationError(_("Nema dozvoljenih promena statusa."))
        if new is Status.STORNIRANA and not wx.MessageBox(
                _("Stornirati reklamaciju? Radnja se ne može poništiti."), _("Potvrda"),
                wx.YES_NO | wx.NO_DEFAULT | wx.ICON_WARNING, self) == wx.YES:
            return False
        if new is Status.ZATVORENA:
            checks.check_closing(self.c)
        self.state.complaints.change_status(self.state.user, self.c.id, new, self.form.get("note"),
                                            expected_version=self.c.version)
        return True


def _version(state: AppState, c: Complaint) -> dict[str, int]:
    """Verzija koju korisnik vidi, da ne prepiše tuđu izmenu; stariji server je kod ovih radnji ne prima (ADR-070)."""
    return {"expected_version": c.version} if state.server is None or state.server.info.checks_version else {}


class ResponseDialog(FormDialog):
    def __init__(self, parent: wx.Window, state: AppState, c: Complaint) -> None:
        super().__init__(parent, _("Odgovor na reklamaciju"), cols=1)
        self.state, self.c = state, c
        f = self.form
        f.date("sent", _("Datum slanja odgovora"), _fmt(c.response_sent_at) or _today(state), required=True)
        f.date("delivered", _("Datum kada je kupac primio odgovor"), _fmt(c.response_delivered_at),
               hint=_("prazno = još nije"))
        f.choice("decision", _("Odluka"), [(None, _("— izaberite —"))] + list(DECISION_LABELS.items()),
                 Decision(c.decision) if c.decision else None)
        f.choice("delivery", _("Način dostavljanja"), [(None, _("— izaberite —"))] + list(DELIVERY_LABELS.items()),
                 DeliveryMethod(c.response_delivery_method) if c.response_delivery_method else None)
        pick = (None, _("— izaberite gotov tekst —"))
        f.choice("ready_reason", _("Gotovo obrazloženje"), [pick] + [(x, _(x.title)) for x in replies.reasons(c)])
        f.text("reason", _("Obrazloženje odluke"), c.decision_reason, multiline=True, width=420)
        f.choice("ready_proposal", _("Gotov predlog"), [pick] + [(x, _(x.title)) for x in replies.proposals(c)])
        f.date("until", _("Rešićemo do"), _fmt(_due(state, c, "resavanje")))
        f.text("proposal", _("Predlog: kako i do kada"), c.proposed_resolution, multiline=True, width=420)
        self._put = {"reason": "", "proposal": ""}  # poslednji ubačen gotov tekst
        f.fields["decision"].Bind(wx.EVT_CHOICE, lambda _e: self._decided())
        f.fields["ready_reason"].Bind(wx.EVT_CHOICE, lambda _e: self._ready("reason"))
        f.fields["ready_proposal"].Bind(wx.EVT_CHOICE, lambda _e: self._ready("proposal"))
        f.fields["until"].Bind(wx.EVT_TEXT, lambda _e: self._ready("proposal", only_change=True))
        request = messages.request_text(c)
        burden = replies.burden_note(c)
        old_law = checks.old_law_note(c)
        self.finish(note=(_(f"Zahtev kupca: {request}.") + "\n" if request else "")
                    + (_(burden).replace(", a suprotno", ",\na suprotno", 1) + "\n" if burden else "")
                    + ("\n".join(textwrap.wrap(_(old_law), 88)) + "\n" if old_law else "")
                    + _("Gotov tekst izaberite samo ako odgovara onome što je pregledom utvrđeno. Možete da ga menjate.\n"
                           "Od dana kada kupac primi odgovor do prijema njegovog izjašnjenja rok za rešavanje\n"
                           "miruje (čl. 63 ZZP).\n"
                           "Ako se iz reklamacije vidi da je roba opasna, firma mora hitno i pisano da obavesti\n"
                           "nadležni organ (Zakon o opštoj bezbednosti proizvoda, čl. 12)."))

    def _decided(self) -> None:
        """Prihvaćeno: predlog prema zahtevu kupca upiše se sam. Odbijeno: sam ubačen predlog se skloni."""
        f, decision = self.form, self.form.value("decision")
        choice = f.fields["ready_proposal"]
        assert isinstance(choice, wx.Choice)
        if decision in (Decision.PRIHVACENA, Decision.DELIMICNO):
            wanted = replies.requested_proposal(self.c)
            if wanted is not None and not f.get("proposal"):
                choice.SetSelection(choice.values.index(wanted))  # type: ignore[attr-defined]
                self._ready("proposal")
        elif decision is Decision.ODBIJENA and self._put["proposal"]:
            choice.SetSelection(0)
            self._ready("proposal")

    def _ready(self, key: str, only_change: bool = False) -> None:
        f, chosen = self.form, self.form.value(f"ready_{key}")
        if only_change and (chosen is None or self._put[key] not in f.get(key)):
            return
        try:
            until = parse_date(f.get("until"), required=False)
        except ValidationError:  # datum se još kuca
            return
        new = replies.with_date(chosen.text, until) if chosen else ""
        text = f.fields[key]
        assert isinstance(text, wx.TextCtrl)
        text.ChangeValue(replies.swap(f.get(key), self._put[key], new))
        self._put[key] = new

    def submit(self) -> bool:
        f = self.form
        sent = parse_date(f.get("sent"), _("Datum slanja"))
        assert sent is not None
        # i ovde, jer stariji server ovo još ne proverava
        required_response(self.c.module, f.value("decision"), f.get("reason"), f.get("proposal"))
        self.state.complaints.record_response(
            self.state.user, self.c.id, sent_on=sent,
            delivered_on=parse_date(f.get("delivered"), _("Datum prijema odgovora"), required=False),
            decision_reason=f.get("reason"), proposed_resolution=f.get("proposal"),
            decision=f.value("decision"), delivery_method=f.value("delivery"), **_version(self.state, self.c))
        return True


class ConsumerReplyDialog(FormDialog):
    def __init__(self, parent: wx.Window, state: AppState, c: Complaint) -> None:
        super().__init__(parent, _("Izjašnjenje potrošača"), cols=1)
        self.state, self.c = state, c
        self.form.date("received", _("Datum prijema izjašnjenja"), _today(state), required=True)
        self.form.choice("agreed", _("Potrošač"), [(True, _("je saglasan sa predlogom")),
                                                    (False, _("nije saglasan"))])
        self.finish(note=_("Ako se potrošač ne izjasni u roku od 3 dana, smatra se da nije saglasan."))

    def submit(self) -> bool:
        d = parse_date(self.form.get("received"), _("Datum prijema izjašnjenja"))
        assert d is not None
        self.state.complaints.record_consumer_reply(self.state.user, self.c.id, received_on=d,
                                                    agreed=bool(self.form.value("agreed")), **_version(self.state, self.c))
        return True


class ExtendDialog(FormDialog):
    def __init__(self, parent: wx.Window, state: AppState, c: Complaint) -> None:
        super().__init__(parent, _("Produženje roka za rešavanje"), cols=1)
        self.state, self.c = state, c
        self.form.date("new_due", _("Novi rok"), required=True)
        self.form.date("consent", _("Datum saglasnosti kupca"), _today(state), required=True)
        self.form.text("reason", _("Razlog produženja"), _away(c), multiline=True, width=320, required=True)
        self.finish(note=_("Rok se može produžiti samo jednom, uz saglasnost kupca. Saglasnost tražite pre isteka roka:\n"
                           "„Poruka kupcu…“ → „Produženje roka“."))

    def submit(self) -> bool:
        f = self.form
        new_due = parse_date(f.get("new_due"), _("Novi rok"))
        consent = parse_date(f.get("consent"), _("Datum saglasnosti"))
        assert new_due is not None and consent is not None
        if not confirm(self, _(f"Novi rok za rešavanje je {fmt_date(new_due)}. Posle čuvanja se ne može menjati.\n\nSačuvati?")):
            return False
        self.state.complaints.extend_deadline(self.state.user, self.c.id, new_due=new_due,
                                              reason=f.get("reason"), consent_on=consent, **_version(self.state, self.c))
        return True


class InspectionDialog(FormDialog):
    """Roba na pregledu (ADR-038): slanje u servis/magacin, odnosno povratak sa pregleda."""

    def __init__(self, parent: wx.Window, state: AppState, c: Complaint) -> None:
        self.back = c.inspection_sent_on is not None and c.inspection_returned_on is None
        super().__init__(parent, _("Povratak robe sa pregleda") if self.back else _("Slanje robe na pregled"),
                         cols=1)
        self.state, self.c = state, c
        if self.back:
            self.form.date("on", _("Datum povratka"), _today(state), required=True)
        else:
            self.form.text("place", _("Kuda je poslata"), hint=_("npr. Servis Elektro, Magacin"), width=320,
                           required=True)
            self.form.date("on", _("Datum slanja"), _today(state), required=True)
        self.form.text("note", _("Napomena"), multiline=True, width=320)
        self.finish(note=_(f"Na pregledu od {fmt_date(c.inspection_sent_on)}: {c.inspection_place}.")
                    if self.back else _("Upisuje se u istoriju reklamacije."))

    def submit(self) -> bool:
        f = self.form
        on = parse_date(f.get("on"), _("Datum"))
        assert on is not None
        if self.back:
            self.state.complaints.inspection_returned(self.state.user, self.c.id, on, f.get("note"), **_version(self.state, self.c))
        else:
            self.state.complaints.send_to_inspection(self.state.user, self.c.id, f.get("place"), on, f.get("note"),
                                                     **_version(self.state, self.c))
        return True


class MessageDialog(FormDialog):
    """Poruka za kupca (ADR-059): program je sastavi, zaposleni je kopira i pošalje, pa upiše u istoriju da je poslata."""

    def __init__(self, parent: wx.Window, state: AppState, c: Complaint) -> None:
        super().__init__(parent, _("Poruka kupcu"), cols=1)
        self.state, self.c = state, c
        self.days = messages.reply_days(state.settings.legal_rules(), c)
        self.body_choice: wx.Choice | None = None
        self.due, self.reply_due = _due(state, c, "resavanje"), _due(state, c, "odgovor")
        self.messages = {m.kind: m for m in messages.suggestions(c, self.days, adr.default_body(c), None, self.due, self.reply_due)}
        f = self.form
        kind = f.choice("kind", _("Poruka"), [(m.kind, _(m.title)) for m in self.messages.values()])
        if c.module == "B2C":
            self.body_choice = f.choice("adr", _("Telo za vansudsko rešavanje"),
                                        [(None, _("Samo adresa liste"))] + [(b, f"{b.city}: {b.name}") for b in adr.choices(c)],
                                        adr.default_body(c))
            self.body_choice.Bind(wx.EVT_CHOICE, lambda _e: self._fill())
        f.date("extend", _("Novi rok (za produženje)"))
        f.fields["extend"].Bind(wx.EVT_TEXT, lambda _e: self._fill())
        f.text("phone", _("Telefon kupca"), (c.customer_snapshot or {}).get("phone") or "", readonly=True, width=420)
        self.text = f.text("text", _("Tekst (može da se menja)"), multiline=True, width=420)
        self.text.SetMinSize(wx.Size(420, 190))
        self.plain = f.check("plain", _("Bez kvačica (manje SMS poruka)"), True)
        self.info = wx.StaticText(self.body, label="\n\n")
        self.extra.Add(self.info, 0, wx.EXPAND | wx.BOTTOM, 8)
        row = wx.BoxSizer(wx.HORIZONTAL)
        row.Add(button(self.body, _("Kopiraj tekst"), lambda _e: self._copy(self.text.GetValue(), _("Tekst je kopiran.")), primary=True),
                0, wx.RIGHT, 8)
        row.Add(button(self.body, _("Kopiraj broj telefona"), lambda _e: self._copy(f.get("phone"), _("Broj je kopiran."))))
        self.extra.Add(row)
        kind.Bind(wx.EVT_CHOICE, lambda _e: self._fill())
        self.plain.Bind(wx.EVT_CHECKBOX, lambda _e: self._fill())
        self.text.Bind(wx.EVT_TEXT, lambda _e: self._count())
        can = state.supports("complaints", "record_message") and Status(c.status) not in FINAL and state.can(
            Action.EDIT, business_entity_id=c.business_entity_id, store_id=c.store_id, module=c.module)
        self.finish(_("Upiši da je poslata"), note=_(
            "Program ne šalje poruku sam. Kopirajte tekst i pošaljite ga sa telefona. Ako reklamaciju otvorite u\n"
            "pregledaču na telefonu, dugme otvara poruku sa upisanim brojem i tekstom.\n"
            "Poruka je samo obaveštenje. Odgovor na reklamaciju izdajte i dalje kao dokument."))
        ok = self.FindWindow(wx.ID_OK)
        if ok is not None:
            ok.Enable(can)
            if not state.supports("complaints", "record_message"):  # poruka može da se kopira, samo se ne beleži
                ok.SetLabel(_("Upis traži noviji server"))
                self.Fit()
        self._fill()

    def _fill(self) -> None:
        if self.body_choice is not None:
            self.body_choice.Enable(self.form.value("kind") in messages.DISPUTE_KINDS)
        extending = self.form.value("kind") == messages.EXTENSION and self.c.extension_until is None
        self.form.fields["extend"].Enable(extending)
        try:
            until = parse_date(self.form.get("extend"), required=False)
        except ValidationError:  # datum se još kuca
            until = None
        body = self.form.value("adr") if self.body_choice is not None else None
        self.messages = {m.kind: m for m in messages.suggestions(self.c, self.days, body, until, self.due, self.reply_due)}
        text = self.messages[self.form.value("kind")].text
        self.text.ChangeValue(messages.without_diacritics(text) if self.plain.GetValue() else text)
        self._count()

    def _count(self) -> None:
        text = self.text.GetValue()
        self.info.SetLabel(_(messages.length_note(text)) + "\n" + _(self.messages[self.form.value("kind")].warning) + (
            "" if self.body_choice is None or self.body_choice.IsEnabled() else
            "\n" + _("Telo za vansudsko rešavanje se navodi samo kod odbijanja i delimičnog prihvatanja.")))

    def _copy(self, text: str, done: str) -> None:
        if not text:
            show_error(self, _("Nema šta da se kopira."))
            return
        if replies.BLANK in text:
            show_error(self, _(f"Dopunite tekst na mestu označenom crtama ({replies.BLANK})."))
            return
        if wx.TheClipboard.Open():
            try:
                wx.TheClipboard.SetData(wx.TextDataObject(text))
                wx.TheClipboard.Flush()
            finally:
                wx.TheClipboard.Close()
            self.info.SetLabel(done + "\n")
        else:
            show_error(self, _("Kopiranje nije uspelo. Označite tekst i pritisnite Ctrl+C."))

    def submit(self) -> bool:
        self.state.complaints.record_message(self.state.user, self.c.id, self.text.GetValue())
        return True


class ResolveDialog(FormDialog):
    def __init__(self, parent: wx.Window, state: AppState, c: Complaint) -> None:
        super().__init__(parent, _("Rešavanje reklamacije"), cols=1)
        self.state, self.c = state, c
        self.form.date("on", _("Datum rešavanja"), _today(state), required=True)
        self.form.text("method", _("Način rešavanja"), c.resolution_method, multiline=True, width=320,
                       required=True)
        self.b2c = c.module == "B2C"
        if self.b2c:
            self.form.text("refund", _("Broj računa refundacije"), width=320)
        self.finish(note=_("Ako je kupcu vraćen novac (ceo ili deo) ili je roba vraćena i zamenjena, izdaje se\n"
                           "fiskalni račun „refundacija“. Njegov broj se upisuje uz način rešavanja.") if self.b2c else "")

    def submit(self) -> bool:
        warning = checks.resolve_warning(self.c)
        if warning and not confirm(self, _(warning) + "\n\n" + _("Ipak sačuvati rešenje?")):
            return False
        d = parse_date(self.form.get("on"), _("Datum rešavanja"))
        assert d is not None
        method = self.form.get("method")
        if self.b2c:
            method = with_refund_receipt(method, self.form.get("refund"))
        self.state.complaints.resolve(self.state.user, self.c.id, resolved_on=d, method=method, **_version(self.state, self.c))
        return True


class EditDetailsDialog(FormDialog):
    def __init__(self, parent: wx.Window, state: AppState, c: Complaint) -> None:
        super().__init__(parent, _(f"Izmena reklamacije {c.number_display}"), cols=1)
        self.state, self.c = state, c
        f = self.form
        if c.module == "B2C":
            f.text("proof", _("Račun / dokaz kupovine"), c.proof_of_purchase)
            f.text("statement", _("Izjava potrošača"), c.consumer_statement, multiline=True, width=360)
        else:
            f.text("invoice", _("Broj fakture"), c.invoice_number)
            f.text("delivery_note", _("Broj otpremnice"), c.delivery_note_number)
        f.text("defect", _("Opis nedostatka"), c.defect_description, multiline=True, width=360)
        f.text("note", _("Napomena zaposlenog"), c.employee_note, multiline=True, width=360)
        self.finish(note=_("Broj, datum prijema i podaci prodavnice/kupca se ne menjaju."))

    def submit(self) -> bool:
        f = self.form
        b2c = self.c.module == "B2C"
        self.state.complaints.update_details(
            self.state.user, self.c.id, expected_version=self.c.version, defect_description=f.get("defect"),
            employee_note=f.get("note"), consumer_statement=f.get("statement") if b2c else "",
            proof_of_purchase=f.get("proof") if b2c else None,
            invoice_number=None if b2c else f.get("invoice"),
            delivery_note_number=None if b2c else f.get("delivery_note"))
        return True


class RemoveAttachmentDialog(FormDialog):
    def __init__(self, parent: wx.Window, state: AppState, document_id: uuid.UUID, filename: str) -> None:
        super().__init__(parent, _(f"Uklanjanje priloga „{filename}“"), cols=1)
        self.state, self.document_id = state, document_id
        self.form.text("reason", _("Razlog"), required=True, width=320)
        self.finish(_("Ukloni"), note=_("Prilog se uklanja iz prikaza; zapis o njemu ostaje u istoriji."))

    def submit(self) -> bool:
        self.state.complaints.remove_attachment(self.state.user, self.document_id, self.form.get("reason"))
        return True


class RemoveItemDialog(FormDialog):
    """Brisanje pogrešno unetog artikla – uz razlog; ostaje trajno zapisano u istoriji reklamacije."""

    def __init__(self, parent: wx.Window, state: AppState, complaint: Complaint, item: Any) -> None:
        super().__init__(parent, _(f"Brisanje artikla „{item.name[:60]}“"), cols=1)
        self.state, self.complaint, self.item_id = state, complaint, item.id
        self.form.text("reason", _("Razlog"), required=True, width=320)
        self.finish(_("Obriši"), note=_("Artikal se uklanja iz reklamacije, ali zapis o brisanju (ko, kada, šta i "
                                         "zašto) trajno ostaje u istoriji reklamacije i ne može se ukloniti."))

    def submit(self) -> bool:
        self.state.complaints.remove_item(self.state.user, self.complaint.id, self.item_id, self.form.get("reason"),
                                          expected_version=self.complaint.version)
        return True


class DeletedItemsDialog(wx.Dialog):
    """Obrisani artikli reklamacije: šta, kada, ko i zašto; administrator firme može da vrati artikal."""

    def __init__(self, parent: wx.Window, state: AppState, complaint: Complaint) -> None:
        super().__init__(parent, title=_(f"Obrisani artikli – reklamacija {complaint.number_display}"),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.state, self.complaint, self.changed = state, complaint, False
        s = wx.BoxSizer(wx.VERTICAL)
        s.Add(theme.muted(self, _("Brisanje artikla se ne može ukloniti iz evidencije – svaki zapis ostaje i u "
                                  "istoriji reklamacije.")), 0, wx.ALL, 16)
        self.list = SimpleList(self, [(_("Naziv"), 200), (_("Šifra"), 80), (_("Serijski broj"), 140),
                                      (_("Količina"), 70), (_("Obrisano"), 130), (_("Obrisao"), 130),
                                      (_("Razlog"), 220)])
        self.list.SetMinSize(wx.Size(980, 220))
        s.Add(self.list, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 16)
        row = wx.BoxSizer(wx.HORIZONTAL)
        self.restore_btn = button(self, _("Vrati izabrani artikal"), lambda _e: self._restore())
        row.Add(self.restore_btn, 0, wx.RIGHT, 12)
        self.hint = theme.muted(self, "")
        row.Add(self.hint, 0, wx.ALIGN_CENTER_VERTICAL)
        row.AddStretchSpacer()
        close = wx.Button(self, wx.ID_CLOSE, _("Zatvori"))
        close.Bind(wx.EVT_BUTTON, lambda _e: self.EndModal(wx.ID_OK if self.changed else wx.ID_CANCEL))
        row.Add(close)
        s.Add(row, 0, wx.EXPAND | wx.ALL, 16)
        self.SetSizerAndFit(s)
        self.Bind(wx.EVT_CLOSE, lambda _e: self.EndModal(wx.ID_OK if self.changed else wx.ID_CANCEL))
        final = complaint.status in FINAL
        can = state.can(Action.MANAGE_ORG) and not final
        self.restore_btn.Enable(can)
        self.hint.SetLabel("" if can else _("Zatvorena ili stornirana reklamacija se ne menja.") if final
                           else _("Artikal može da vrati samo administrator firme."))
        self._load()
        place_dialog(self)

    def _load(self) -> None:
        from reklamacije.apps.desktop.presenters import fmt_timestamp

        rows = run_action(self, lambda: self.state.complaints.deleted_items(self.state.user, self.complaint.id)) or []
        self.list.set_rows([(d, [d.item.name, d.item.code, display_serials(d.item.serial_number),
                                 fmt_quantity(d.item.quantity), fmt_timestamp(d.item.deleted_at), d.deleted_by,
                                 d.reason]) for d in rows])

    def _restore(self) -> None:
        d = self.list.selected()
        if d is None:
            show_info(self, _("Izaberite artikal u listi."))
            return
        if not confirm(self, _(f"Vratiti artikal „{d.item.name}“ u reklamaciju?\n\nVraćanje se upisuje u istoriju.")):
            return
        version = self.state.complaints.get(self.state.user, self.complaint.id)["complaint"].version
        if run_action(self, lambda: self.state.complaints.restore_item(self.state.user, self.complaint.id,
                                                                       d.item.id, expected_version=version)):
            self.changed = True
        self._load()


def _fmt(d: object) -> str:
    from reklamacije.apps.desktop.presenters import fmt_date

    return fmt_date(d)  # type: ignore[arg-type]


def _due(state: AppState, c: Complaint, kind: str) -> date | None:
    due = state.complaints.get(state.user, c.id)["deadlines"].get(kind)
    return due.due_date if due else None


def _away(c: Complaint) -> str:
    """Najčešći razlog produženja, ako je upisan: roba je na pregledu."""
    return _(f"Roba je na pregledu: {c.inspection_place}.") if c.inspection_sent_on and not c.inspection_returned_on else ""


def _today(state: AppState) -> str:
    return state.clock().astimezone().strftime("%d.%m.%Y")


__all__ = ["ComplaintFormDialog", "Decimal"]
