"""Detalji reklamacije: podaci, artikli, rokovi, istorija statusa, prilozi i radnje."""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any

import wx

from reklamacije.apps.desktop import complaint_dialogs as cd
from reklamacije.apps.desktop import theme
from reklamacije.apps.desktop.attachment_view import NOT_SHOWN, VIDEO_NOTE, AttachmentView, previewable, show_larger
from reklamacije.apps.desktop.i18n import _
from reklamacije.apps.desktop.presenters import (
    DEADLINE_LABELS, fmt_date, fmt_datetime, fmt_timestamp, fmt_deadline,
    fmt_money, fmt_quantity, fmt_size, status_label,
)
from reklamacije.apps.desktop.state import AppState
from reklamacije.apps.desktop.widgets import SimpleList, button, place_dialog, run_action, show_info
from reklamacije.core.complaints import lists
from reklamacije.core.complaints.enums import Decision, DeliveryMethod, Module
from reklamacije.core.complaints.labels import DECISION_LABELS, DELIVERY_LABELS, label
from reklamacije.core.complaints.serials import display_serials
from reklamacije.core.complaints.status import FINAL
from reklamacije.apps.desktop.video_ui import SENT, VideoFile, fetch_video, send_video, server_takes_videos
from reklamacije.core.complaints.video import is_video
from reklamacije.core.errors import DomainError
from reklamacije.core.security.permissions import Action
from reklamacije.core.services.complaints import ItemInput
from reklamacije.infrastructure.database.models import Complaint
from reklamacije.infrastructure.remote.http import ConnectionLost

log = logging.getLogger(__name__)


def open_with_system(path: Path) -> None:
    if sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    elif sys.platform == "win32":
        os.startfile(path)  # type: ignore[attr-defined]


def _goods(value: str) -> str:
    """Izabrana vrsta robe, a ako je zakon vodi pod drugim nazivom – i on: „Guma – putnička (po zakonu: ostala roba)“."""
    legal = lists.legal_of(value)
    name = lists.category_name(value)
    return name if legal == value else f"{name} (po zakonu: {lists.category_name(legal).lower()})"


def _label(mapping: dict, enum: type, value: str | None) -> str:
    if not value:
        return ""
    try:
        return mapping[enum(value)]
    except ValueError:
        return value


class ComplaintDetailDialog(wx.Dialog):
    def __init__(self, parent: wx.Window, state: AppState, complaint_id: uuid.UUID, temp_dir: Path) -> None:
        super().__init__(parent, title=_("Reklamacija"), size=wx.Size(980, 720),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER | wx.MAXIMIZE_BOX)
        self.state, self.complaint_id, self.temp_dir = state, complaint_id, temp_dir
        self.changed = False
        self.data: dict[str, Any] = {}
        root = wx.Panel(self)
        root.SetBackgroundColour(theme.colour(theme.PAGE_BG))
        s = wx.BoxSizer(wx.VERTICAL)
        head = wx.BoxSizer(wx.HORIZONTAL)
        self.title = theme.heading(root, "")
        self.badge = wx.StaticText(root, label="")
        self.badge.SetFont(theme.font(12, bold=True))
        head.Add(self.title, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 14)
        head.Add(self.badge, 0, wx.ALIGN_CENTER_VERTICAL)
        s.Add(head, 0, wx.ALL, 16)
        self.subtitle = theme.muted(root, "")
        s.Add(self.subtitle, 0, wx.LEFT | wx.BOTTOM, 16)

        self.actions = wx.WrapSizer(wx.HORIZONTAL, wx.REMOVE_LEADING_SPACES)  # dugme u novom redu se ne razvlači
        self.btn = {
            "status": button(root, _("Promeni status…"), lambda _e: self._dialog(cd.StatusDialog)),
            "response": button(root, _("Odgovor…"), lambda _e: self._dialog(cd.ResponseDialog)),
            "reply": button(root, _("Izjašnjenje potrošača…"), lambda _e: self._dialog(cd.ConsumerReplyDialog)),
            "extend": button(root, _("Produži rok…"), lambda _e: self._dialog(cd.ExtendDialog)),
            "resolve": button(root, _("Rešeno…"), lambda _e: self._dialog(cd.ResolveDialog)),
            "inspection": button(root, _("Pregled robe…"), lambda _e: self._dialog(cd.InspectionDialog)),
            "edit": button(root, _("Izmeni…"), lambda _e: self._dialog(cd.EditDetailsDialog)),
            "attach": button(root, _("Dodaj prilog…"), self._add_attachment),
            "message": button(root, _("Poruka kupcu…"), lambda _e: self._dialog(cd.MessageDialog)),
            "documents": button(root, _("Dokumenti / štampa…"), lambda _e: self._documents()),
        }
        for b in self.btn.values():
            self.actions.Add(b, 0, wx.RIGHT | wx.BOTTOM, 6)
        s.Add(self.actions, 0, wx.LEFT | wx.RIGHT, 16)

        nb = wx.Notebook(root)
        self.info = wx.TextCtrl(nb, style=wx.TE_MULTILINE | wx.TE_READONLY | wx.BORDER_NONE)
        items_panel = wx.Panel(nb)
        self.items = SimpleList(items_panel, [(_("Naziv"), 220), (_("Šifra"), 90), (_("Serijski broj"), 120),
                                     (_("Količina"), 70), (_("Cena"), 110), (_("Nabavna cena"), 110),
                                     (_("Opis nedostatka"), 220)])
        self.deadlines = SimpleList(nb, [(_("Rok"), 200), (_("Datum"), 220), (_("Osnov"), 220),
                                         (_("Napomena"), 260)])
        self.history = SimpleList(nb, [(_("Vreme"), 130), (_("Prethodni status"), 180), (_("Novi status"), 180),
                                       (_("Korisnik"), 150), (_("Napomena"), 260)])
        i_s = wx.BoxSizer(wx.VERTICAL)
        i_s.Add(self.items, 1, wx.EXPAND)
        i_row = wx.WrapSizer(wx.HORIZONTAL)  # na užem prozoru dugmad prelaze u novi red
        self.add_item_btn = button(items_panel, _("Dodaj artikal…"), lambda _e: self._item_dialog(None))
        self.edit_item_btn = button(items_panel, _("Izmeni izabrani…"), lambda _e: self._edit_item())
        self.remove_item_btn = button(items_panel, _("Obriši izabrani…"), lambda _e: self._remove_item())
        self.deleted_btn = button(items_panel, _("Obrisani artikli…"), lambda _e: self._deleted_items())
        for b, gap in ((self.add_item_btn, 6), (self.edit_item_btn, 6), (self.remove_item_btn, 18),
                       (self.deleted_btn, 0)):
            i_row.Add(b, 0, wx.RIGHT | wx.BOTTOM, gap)
        i_s.Add(i_row, 0, wx.ALL, 6)
        items_panel.SetSizer(i_s)
        self.items.Bind(wx.EVT_LIST_ITEM_ACTIVATED, lambda _e: self._edit_item())  # dvoklik = izmena
        att = wx.Panel(nb)
        self.docs = SimpleList(att, [(_("Fajl"), 200), (_("Vrsta"), 100), (_("Veličina"), 70), (_("Dodato"), 120)])
        self.preview = AttachmentView(att)  # izabrani prilog se vidi odmah, pored liste (ADR-055)
        self.shown: uuid.UUID | None = None
        self._opened: tuple[uuid.UUID, str, bytes] | None = None  # poslednji učitan – ne čita se ponovo sa servera
        a_s = wx.BoxSizer(wx.VERTICAL)
        both = wx.BoxSizer(wx.HORIZONTAL)
        both.Add(self.docs, 5, wx.EXPAND | wx.RIGHT, 8)
        both.Add(self.preview, 5, wx.EXPAND)
        a_s.Add(both, 1, wx.EXPAND)
        self.pending = theme.muted(att, "")
        self.pending.Hide()
        a_s.Add(self.pending, 0, wx.EXPAND | wx.TOP, 6)
        row = wx.WrapSizer(wx.HORIZONTAL, wx.REMOVE_LEADING_SPACES)
        row.Add(button(att, _("Prikaži veće"), lambda _e: self._larger()), 0, wx.RIGHT, 6)
        row.Add(button(att, _("Otvori u drugom programu"), self._open_doc), 0, wx.RIGHT, 6)
        row.Add(button(att, _("Sačuvaj kao…"), self._save_doc), 0, wx.RIGHT, 6)
        self.remove_doc_btn = button(att, _("Ukloni…"), self._remove_doc)
        row.Add(self.remove_doc_btn, 0)
        self.docs.Bind(wx.EVT_LIST_ITEM_SELECTED, lambda _e: wx.CallAfter(self._show_doc))
        self.docs.Bind(wx.EVT_LIST_ITEM_ACTIVATED, lambda _e: self._larger())  # dvoklik
        a_s.Add(row, 0, wx.ALL, 6)
        att.SetSizer(a_s)
        nb.AddPage(self.info, _("Podaci"))
        nb.AddPage(items_panel, _("Artikli"))
        nb.AddPage(self.deadlines, _("Rokovi"))
        nb.AddPage(self.history, _("Istorija"))
        nb.AddPage(att, _("Prilozi"))
        self.nb, self.att = nb, att
        nb.Bind(wx.EVT_NOTEBOOK_PAGE_CHANGED, self._tab_changed)
        s.Add(nb, 1, wx.EXPAND | wx.ALL, 16)
        close = wx.Button(root, wx.ID_CLOSE, _("Zatvori"))
        close.Bind(wx.EVT_BUTTON, lambda _e: self.EndModal(wx.ID_OK if self.changed else wx.ID_CANCEL))
        s.Add(close, 0, wx.ALIGN_RIGHT | wx.RIGHT | wx.BOTTOM, 16)
        root.SetSizer(s)
        self.Bind(wx.EVT_CLOSE, lambda _e: self.EndModal(wx.ID_OK if self.changed else wx.ID_CANCEL))
        self.reload()
        place_dialog(self)

    @property
    def c(self) -> Complaint:
        return self.data["complaint"]

    def reload(self) -> None:
        data = run_action(self, lambda: self.state.complaints.get(self.state.user, self.complaint_id))
        if data is None:
            return
        self.data = data
        c = self.c
        self.SetTitle(_(f"Reklamacija {c.number_display}"))
        self.title.SetLabel(_(f"Reklamacija {c.number_display}"))
        bg, fg = theme.status_colours(c.status)
        self.badge.SetLabel(f"  {status_label(c.status)}  ")
        self.badge.SetBackgroundColour(bg)
        self.badge.SetForegroundColour(fg)
        where = c.store_snapshot.get("name", "") if c.store_snapshot else c.entity_snapshot.get("name", "")
        self.subtitle.SetLabel(f"{c.module} · {where} · {_('primljena')} {fmt_datetime(c.received_at)} · "
                               f"{c.customer_snapshot.get('name', '')}")
        self._fill_info(c)
        self._fill_lists()
        self._update_buttons()
        self.Layout()

    def _fill_info(self, c: Complaint) -> None:
        self.info.SetValue("\n".join(info_lines(c)))

    def _fill_lists(self) -> None:
        d, today = self.data, self.state.clock().astimezone().date()
        self.items.set_rows([(it, [it.name, it.code, display_serials(it.serial_number), fmt_quantity(it.quantity), fmt_money(it.price),
                                   fmt_money(it.purchase_price), it.defect_description]) for it in d["items"]])
        rows = []
        for kind in ("odgovor", "izjasnjenje", "resavanje"):
            dl = d["deadlines"].get(kind)
            if dl is None:
                continue
            basis = dl.rule_code or ""
            note = _("čeka pravnu proveru") if dl.requires_legal_review else ""
            rows.append((dl, [DEADLINE_LABELS[kind], fmt_deadline(dl.due_date, bool(dl.fulfilled_at), today),
                              basis, note]))
        self.deadlines.set_rows(rows)
        users = d.get("users", {})
        def statuses(h: Any) -> list[str]:
            if h.from_status == h.to_status:  # zapis bez promene statusa (npr. obrisan artikal)
                return ["", _("(bez promene)")]
            return [status_label(h.from_status) if h.from_status else "", status_label(h.to_status)]
        def who(h: Any) -> str:  # nalog prodavnice: i izabrani prodavac (ADR-038)
            name = users.get(h.user_id, "")
            seller = getattr(h, "seller_name", None)
            return f"{name} ({seller})" if seller else name
        self.history.set_rows([(h, [fmt_timestamp(h.changed_at), *statuses(h), who(h),
                                    h.note or ""]) for h in d["history"]])
        kinds = dict(cd.ATTACHMENT_KINDS)
        self.shown = None
        self.docs.set_rows([(doc, [doc.filename, str(kinds.get(doc.kind, doc.kind)), fmt_size(doc.size),
                                   fmt_timestamp(doc.created_at)]) for doc in d["documents"]])
        self._select_doc()

    def _update_buttons(self) -> None:
        c = self.c
        final = c.status in FINAL
        kw = {"business_entity_id": c.business_entity_id, "store_id": c.store_id, "module": c.module}
        can_edit = self.state.can(Action.EDIT, **kw) and not final
        self.btn["status"].Enable(bool(cd.allowed_statuses(self.state, c)))
        for key in ("response", "extend", "resolve", "edit", "attach", "inspection"):
            self.btn[key].Enable(can_edit)
        out = c.inspection_sent_on is not None and c.inspection_returned_on is None
        self.btn["inspection"].SetLabel(_("Vraćeno sa pregleda…") if out else _("Poslato na pregled…"))
        self.btn["inspection"].InvalidateBestSize()
        self.btn["inspection"].Show(self.state.supports("complaints", "send_to_inspection"))
        self.btn["reply"].Show(c.module == "B2C")
        self.btn["reply"].Enable(can_edit and c.response_delivered_at is not None)
        self.btn["extend"].Enable(can_edit and c.extension_until is None)
        self.remove_doc_btn.Enable(can_edit)
        self.add_item_btn.Enable(can_edit)
        self.edit_item_btn.Enable(can_edit)
        self.remove_item_btn.Enable(can_edit and len(self.data["items"]) > 1)
        deleted = run_action(self, lambda: self.state.complaints.deleted_items(self.state.user, c.id)) or []
        # Uvek vidljivo i dostupno (i kad nema obrisanih) – da se zna gde se brisanja vide
        self.deleted_btn.SetLabel(_(f"Obrisani artikli ({len(deleted)})…"))
        self.deleted_btn.InvalidateBestSize()
        self.deleted_btn.GetParent().Layout()
        self.can_edit_items = can_edit

    # ---------------------------------------------------------------- radnje
    def _dialog(self, cls: type) -> None:
        dlg = cls(self, self.state, self.c)
        if dlg.ShowModal() == wx.ID_OK:
            self.changed = True
        dlg.Destroy()
        self.reload()

    def _documents(self) -> None:
        from reklamacije.apps.desktop.document_dialogs import DocumentChooserDialog

        dlg = DocumentChooserDialog(self, self.state, self.c)
        if dlg.ShowModal() == wx.ID_OK:
            self.changed = True
        dlg.Destroy()
        self.reload()

    def _edit_item(self) -> None:
        it = self.items.selected()
        if it is None:
            show_info(self, _("Izaberite artikal u listi."))
            return
        if self.can_edit_items:
            self._item_dialog(it)

    def _deleted_items(self) -> None:
        dlg = cd.DeletedItemsDialog(self, self.state, self.c)
        if dlg.ShowModal() == wx.ID_OK:
            self.changed = True
        dlg.Destroy()
        self.reload()

    def _remove_item(self) -> None:
        it = self.items.selected()
        if it is None:
            show_info(self, _("Izaberite artikal u listi."))
            return
        dlg = cd.RemoveItemDialog(self, self.state, self.c, it)
        if dlg.ShowModal() == wx.ID_OK:
            self.changed = True
        dlg.Destroy()
        self.reload()

    def _item_dialog(self, it: Any | None) -> None:
        current = None if it is None else ItemInput(
            name=it.name, code=it.code, serial_number=it.serial_number, quantity=it.quantity,
            price=it.price, purchase_price=it.purchase_price, defect_description=it.defect_description,
            product_id=it.product_id)
        dlg = cd.ItemDialog(self, Module(self.c.module), current, state=self.state,
                            entity_id=self.c.business_entity_id)
        if dlg.ShowModal() == wx.ID_OK and dlg.item is not None:
            item, item_id, version = dlg.item, None if it is None else it.id, self.c.version
            if run_action(self, lambda: self.state.complaints.save_item(
                    self.state.user, self.complaint_id, item, item_id, expected_version=version)):
                self.changed = True
        dlg.Destroy()
        self.reload()

    def _add_attachment(self, _evt: wx.CommandEvent) -> None:
        files = cd.pick_attachments(self, self.state)
        for a in files:
            if isinstance(a, VideoFile):
                if send_video(self, self.state, self.c.id, a):
                    show_info(self, _(SENT))
            elif run_action(self, lambda a=a: self.state.complaints.add_attachment(self.state.user, self.c.id, a)):
                self.changed = True
        if files:
            self.reload()

    def _selected_doc(self) -> Any | None:
        doc = self.docs.selected()
        if doc is None:
            show_info(self, _("Izaberite prilog."))
        return doc

    def _load_doc(self, doc: Any) -> tuple[str, bytes]:
        if self._opened is None or self._opened[0] != doc.id:
            self._opened = (doc.id, *self.state.complaints.open_attachment(self.state.user, doc.id))
        return self._opened[1], self._opened[2]

    def _read_doc(self) -> tuple[str, bytes] | None:
        doc = self._selected_doc()
        if doc is None:
            return None
        return run_action(self, lambda: self._load_doc(doc))

    # ---------------------------------------------------------------- pregled priloga (ADR-055)
    def _tab_changed(self, evt: wx.BookCtrlEvent) -> None:
        evt.Skip()
        wx.CallAfter(self._select_doc)

    def _select_doc(self) -> None:
        """Na kartici Prilozi uvek je izabran i prikazan jedan prilog: poslednji gledan ili prvi."""
        if not self or self.nb.GetCurrentPage() is not self.att:  # drugde se prilozi ne učitavaju
            return
        self._show_pending()
        if not self.docs.data:
            self._opened = None
            self.preview.clear(_("Nema priloga."))
        elif self.docs.selected() is None:
            seen = self._opened[0] if self._opened else None
            i = next((n for n, doc in enumerate(self.docs.data) if doc.id == seen), 0)
            self.docs.Select(i)
            self._show_doc()

    def _show_pending(self) -> None:
        """Snimci koje server još smanjuje ili nije uspeo da sačuva (ADR-061)."""
        text = ""
        if server_takes_videos(self.state) and self.state.server is not None and self.state.server.online:
            try:
                jobs = self.state.server.connection.pending_videos(self.c.id)
                text = "\n".join(f"{j['naziv']}: " + (str(j["greska"]) or _("server smanjuje snimak, pojaviće se u listi kada bude gotov."))
                                 for j in jobs)
            except (DomainError, ConnectionLost, RuntimeError) as exc:
                log.info("Snimci u obradi nisu pročitani: %s", type(exc).__name__)
        if text != self.pending.GetLabel():
            self.pending.SetLabel(text)
            self.pending.Show(bool(text))
            self.att.Layout()

    def _show_doc(self) -> None:
        doc = self.docs.selected() if self else None
        if doc is None or self.shown == doc.id:
            return
        self.shown = doc.id
        if not previewable(doc.filename):
            self.preview.clear(_(VIDEO_NOTE if is_video(doc.filename) else NOT_SHOWN))
            return
        try:
            with wx.BusyCursor():
                self.preview.show(self._load_doc(doc)[1])
        except (DomainError, ConnectionLost) as exc:  # poruka umesto slike, bez prozora pri svakom izboru
            self.preview.clear(str(exc))
        except Exception as exc:  # noqa: BLE001
            log.exception("Prilog nije učitan")
            self.preview.clear(_(f"Prilog nije učitan zbog neočekivane greške ({type(exc).__name__})."))

    def _larger(self) -> None:
        doc = self._selected_doc()
        if doc is None:
            return
        if not previewable(doc.filename):
            show_info(self, _(VIDEO_NOTE if is_video(doc.filename) else NOT_SHOWN))
            return
        got = self._read_doc()
        if got is not None:
            show_larger(self, *got)

    def _open_doc(self, _evt: wx.CommandEvent) -> None:
        doc = self._selected_doc()
        if doc is None:
            return
        # Privremena kopija u folderu podataka programa (ne u javnom folderu); briše se pri izlasku.
        self.temp_dir.mkdir(parents=True, exist_ok=True)
        safe = "".join(ch for ch in Path(doc.filename).name if ch.isalnum() or ch in "._- ") or "prilog"
        target = self.temp_dir / f"{uuid.uuid4().hex[:8]}-{safe}"
        if self._write_doc(doc, target):
            open_with_system(target)

    def _write_doc(self, doc: Any, target: Path) -> bool:
        """Snimak sa servera ide pravo na disk, u delovima (ADR-061); ostalo kao i do sada."""
        if is_video(doc.filename) and server_takes_videos(self.state):
            return fetch_video(self, self.state, doc, target)
        got = run_action(self, lambda: self._load_doc(doc))
        return got is not None and run_action(self, lambda: target.write_bytes(got[1])) is not None

    def _save_doc(self, _evt: wx.CommandEvent) -> None:
        doc = self._selected_doc()
        if doc is None:
            return
        with wx.FileDialog(self, _("Sačuvaj prilog"), defaultFile=Path(doc.filename).name,
                           style=wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT) as dlg:
            if dlg.ShowModal() != wx.ID_OK:
                return
            target = Path(dlg.GetPath())
        self._write_doc(doc, target)

    def _remove_doc(self, _evt: wx.CommandEvent) -> None:
        doc = self._selected_doc()
        if doc is None:
            return
        dlg = cd.RemoveAttachmentDialog(self, self.state, doc.id, doc.filename)
        if dlg.ShowModal() == wx.ID_OK:
            self.changed = True
        dlg.Destroy()
        self.reload()


def _join(*parts: tuple[str, object]) -> str:
    """Spaja samo popunjena polja: ``("PIB", "123")`` → "PIB: 123"; prazna se izostavljaju."""
    out = []
    for label, value in parts:
        text = str(value).strip() if value not in (None, "") else ""
        if text and text != "–":
            out.append(f"{label}: {text}" if label else text)
    return "   ".join(out)


def _address(d: dict) -> str:  # type: ignore[type-arg]
    place = f"{d.get('postal_code', '') or ''} {d.get('city', '') or ''}".strip()
    return ", ".join(x for x in ((d.get("address") or "").strip(), place) if x)


def info_lines(c: Complaint) -> list[str]:
    """Tekst kartice „Podaci“ – prazna polja se ne prikazuju."""
    e, st, cu = c.entity_snapshot or {}, c.store_snapshot or {}, c.customer_snapshot or {}
    lines: list[str] = []

    def block(title: str, rows: list[str]) -> None:
        rows = [r for r in rows if r.strip()]
        if lines:
            lines.append("")
        lines.append(title)
        lines.extend("  " + r for r in rows)

    block(f"PRAVNO LICE: {e.get('name', '')}",
          [_join(("PIB", e.get("pib")), ("MB", e.get("maticni_broj"))), _address(e)])
    if st:
        code = f" ({st['code']})" if st.get("code") else ""
        block(f"PRODAVNICA: {st.get('name', '')}{code}", [_address(st), _join(("Tel", st.get("phone")))])
    who = "POTROŠAČ" if c.module == "B2C" else "PARTNER"
    rows = [_address(cu), _join(("Tel", cu.get("phone")), ("E-mail", cu.get("email")))]
    if c.module == "B2B":
        rows.append(_join(("PIB", cu.get("pib")), ("Kontakt", cu.get("contact_person"))))
    block(f"{who}: {cu.get('name', '')}", rows)

    if c.module == "B2B":
        block("PODACI O ISPORUCI", [
            _join(("Faktura", c.invoice_number), ("Otpremnica", c.delivery_note_number),
                  ("Isporuka", fmt_date(c.delivery_date))),
            f"Ugovoreni rokovi: odgovor {c.agreed_response_days or '–'}, rešavanje "
            f"{c.agreed_resolution_days or '–'} dana",
            _join(("Ugovorni uslovi", c.contract_terms)), _join(("Primio (prodavac)", c.seller_name))])
    else:
        req = f"{lists.request_name(c.consumer_request)} {c.consumer_request_note or ''}"
        block("PRIJEM", [
            _join(("Način prijema", lists.receipt_name(c.receipt_method))),
            _join(("Dokaz kupovine", c.proof_of_purchase), ("Datum kupovine", fmt_date(c.purchase_date))),
            _join(("Zahtev potrošača", req)), _join(("Izjava potrošača", c.consumer_statement)),
            _join(("Primio (prodavac)", c.seller_name))])
    block("NEDOSTATAK", [
        _join(("Vrsta robe", _goods(c.goods_category))),
        _join(("Opis", c.defect_description)), _join(("Napomena zaposlenog", c.employee_note))])
    if c.inspection_sent_on:
        back = (f"vraćena {fmt_date(c.inspection_returned_on)}" if c.inspection_returned_on
                else "još nije vraćena")
        block("PREGLED ROBE", [f"Poslata: {c.inspection_place}, {fmt_date(c.inspection_sent_on)} – {back}"])

    tok = [_join(("Odluka", label(DECISION_LABELS, Decision, c.decision))),
           _join(("Odgovor poslat", fmt_date(c.response_sent_at)),
                 ("primljen", fmt_date(c.response_delivered_at)),
                 ("način dostave", label(DELIVERY_LABELS, DeliveryMethod, c.response_delivery_method))),
           _join(("Obrazloženje odluke", c.decision_reason)),
           _join(("Predlog rešavanja", c.proposed_resolution))]
    if c.consumer_reply_received_at:
        tok.append(f"Izjašnjenje potrošača: {fmt_date(c.consumer_reply_received_at)} – "
                   f"{'saglasan' if c.consumer_agreed else 'nije saglasan'}")
    if c.extension_until:
        tok.append(f"Rok produžen do {fmt_date(c.extension_until)} (saglasnost "
                   f"{fmt_date(c.extension_consent_at)}): {c.extension_reason}")
    if c.resolved_at:
        tok.append(_join(("Rešeno", fmt_date(c.resolved_at)), ("", c.resolution_method)))
    if any(r.strip() for r in tok):
        block("TOK REKLAMACIJE", tok)
    return lines
