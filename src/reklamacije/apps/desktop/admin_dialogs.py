"""Dijalozi administracije: pravna lica, prodavnice, numeracija, korisnici, partneri, praznici."""

from __future__ import annotations

import io
import uuid
from dataclasses import fields
from pathlib import Path

import wx

from reklamacije.apps.desktop import theme
from reklamacije.apps.desktop.i18n import _
from reklamacije.apps.desktop.presenters import ROLE_LABELS, parse_date, parse_int
from reklamacije.apps.desktop.state import AppState
from reklamacije.apps.desktop.widgets import FormDialog, read_file
from reklamacije.core.complaints import activities, lists
from reklamacije.core.complaints.enums import GoodsCategory
from reklamacije.core.errors import DomainError, ValidationError
from reklamacije.core.numbering.format import format_number
from reklamacije.core.security.permissions import (
    ACTION_LABELS, CUSTOM_ACTIONS, ROLE_ACTIONS, ROLE_HINTS, Action, Role, Scope,
)
from reklamacije.core.services.catalog import PartnerData, ProductRow
from reklamacije.core.services.org import EntityData, NumberingSettings, StoreData
from reklamacije.core.services.users import UserRow
from reklamacije.infrastructure.database.attachments import AttachmentError
from reklamacije.infrastructure.database.models import BusinessEntity, Customer, NumberingSequence, Product, Store
from reklamacije.infrastructure.documents.logo import is_blurry, prepare_logo

ENTITY_LABELS = {"name": "Naziv firme", "full_name": "Puno poslovno ime", "pib": "PIB",
                 "maticni_broj": "Matični broj", "address": "Adresa sedišta", "city": "Mesto",
                 "postal_code": "Poštanski broj", "phone": "Telefon", "email": "E-mail",
                 "website": "Internet prezentacija", "responsible_person": "Odgovorno lice"}
STORE_LABELS = {"name": "Naziv", "code": "Interna oznaka", "address": "Adresa", "city": "Mesto",
                "postal_code": "Poštanski broj", "phone": "Telefon", "email": "E-mail",
                "responsible_person": "Odgovorno lice"}


class EntityDialog(FormDialog):
    def __init__(self, parent: wx.Window, state: AppState, entity: BusinessEntity | None = None) -> None:
        super().__init__(parent, _("Pravno lice") if entity is None else _(f"Pravno lice – {entity.name}"))
        self.state, self.entity = state, entity
        self.entity_id: uuid.UUID | None = entity.id if entity else None
        self._logo: bytes | None | bool = False  # False = bez promene
        for f in fields(EntityData):
            if f.name == "document_script":
                continue
            self.form.text(f.name, _(ENTITY_LABELS[f.name]), getattr(entity, f.name, "") or "",
                           required=f.name == "name")
        self.form.choice("document_script", _("Pismo dokumenata"),
                         [("latinica", _("Latinica")), ("cirilica", _("Ćirilica"))],
                         getattr(entity, "document_script", "latinica"))
        row = wx.BoxSizer(wx.HORIZONTAL)
        self.logo_label = theme.muted(self.body, _("Logo: postavljen") if entity and entity.logo_ref
                                      else _("Logo: nije postavljen"))
        pick = wx.Button(self.body, label=_("Izaberi logo (PNG/JPEG)…"))
        clear = wx.Button(self.body, label=_("Ukloni logo"))
        pick.Bind(wx.EVT_BUTTON, self._pick_logo)
        clear.Bind(wx.EVT_BUTTON, self._clear_logo)
        self.logo_view = wx.StaticBitmap(self.body)
        row.Add(self.logo_view, 0, wx.RIGHT | wx.ALIGN_CENTER_VERTICAL, 10)
        row.Add(self.logo_label, 1, wx.ALIGN_CENTER_VERTICAL)
        row.Add(pick, 0, wx.LEFT | wx.ALIGN_CENTER_VERTICAL, 8)
        row.Add(clear, 0, wx.LEFT | wx.ALIGN_CENTER_VERTICAL, 8)
        self.extra.Add(row, 0, wx.EXPAND | wx.BOTTOM, 8)
        self._show_logo(self._stored_logo())
        self._activity_picker()
        self.finish(note=_("Izmena podataka ne menja već evidentirane reklamacije (čuvaju snimak podataka)."))

    def _activity_picker(self) -> None:
        """Delatnosti (ADR-041); stariji server ih ne zna – tada se ne prikazuju."""
        self.activities: wx.CheckListBox | None = None
        known = lists.current().activities
        if not known or not self.state.supports("org", "set_activities"):
            return
        self.extra.Add(theme.heading(self.body, _("Delatnost"), 13), 0, wx.TOP, 4)
        self.extra.Add(theme.muted(self.body, _("Štiklirajte čime se firma bavi – pri unosu se nude vrste robe za te "
                                                "delatnosti.\nOsnovne vrste (ostala i tehnička roba, nameštaj, usluga) "
                                                "nude se uvek.")), 0, wx.BOTTOM, 6)
        box = wx.CheckListBox(self.body, choices=[_(name) for _v, name, _c in known], size=wx.Size(-1, 150))
        chosen = activities.unpack(self.entity.activities if self.entity else "")
        box.SetCheckedItems([i for i, (v, _name, _c) in enumerate(known) if v in chosen])
        self.extra.Add(box, 1, wx.EXPAND)
        self.activity_info = theme.muted(self.body, "\n\n")  # mesto za tri reda
        self.extra.Add(self.activity_info, 0, wx.EXPAND | wx.TOP, 6)
        box.Bind(wx.EVT_LISTBOX, lambda _e: self._show_activity(box.GetSelection()))
        box.Bind(wx.EVT_CHECKLISTBOX, lambda e: self._show_activity(e.GetInt()))
        self.activities = box

    def _show_activity(self, index: int) -> None:
        known = lists.current().activities
        if 0 <= index < len(known):
            _v, name, cats = known[index]
            names = ", ".join(label for value, label in lists.current().categories if value in cats)
            self.activity_info.SetLabel(_(f"{name}: {names}"))
            self.activity_info.Wrap(self.body.GetClientSize().width - 40)
            lines = self.activity_info.GetLabel().count("\n")
            self.activity_info.SetLabel(self.activity_info.GetLabel() + "\n" * max(0, 2 - lines))
            self.body.Layout()

    def _stored_logo(self) -> bytes | None:
        if self.entity is None or not self.entity.logo_ref or not self.state.supports("org", "get_logo"):
            return None
        try:
            return self.state.org.get_logo(self.state.user, self.entity.id)
        except (DomainError, AttachmentError, OSError):  # bez prikaza; podaci firme se i dalje mogu menjati
            return None

    def _show_logo(self, data: bytes | None) -> bool:
        """Logo kako će izgledati na dokumentu (bez praznih ivica). ``False`` ako slika nije čitljiva."""
        size = self.FromDIP(wx.Size(200, 60))  # odnos kao mesto u zaglavlju (60 × 18 mm)
        bmp = wx.Bitmap(size)
        dc = wx.MemoryDC(bmp)
        dc.SetBackground(wx.WHITE_BRUSH)
        dc.Clear()
        ok = True
        if data:
            try:
                png, w, h = prepare_logo(data)
                scale = min(size.width / w, size.height / h)
                w, h = max(1, round(w * scale)), max(1, round(h * scale))
                img = wx.Image()
                img.LoadFile(io.BytesIO(png), wx.BITMAP_TYPE_PNG)  # pyright: ignore[reportCallIssue,reportArgumentType]
                img = img.Scale(w, h, wx.IMAGE_QUALITY_HIGH)
                dc.DrawBitmap(wx.Bitmap(img), (size.width - w) // 2, (size.height - h) // 2, True)
            except ValueError:
                ok = False
        dc.SelectObject(wx.NullBitmap)
        self.logo_view.SetBitmap(wx.BitmapBundle(bmp))
        self.logo_view.Show(bool(data) and ok)
        self.body.Layout()
        return ok

    def _pick_logo(self, _evt: wx.CommandEvent) -> None:
        with wx.FileDialog(self, _("Izaberite logo"), wildcard="Slike (*.png;*.jpg;*.jpeg)|*.png;*.jpg;*.jpeg",
                           style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST) as dlg:
            if dlg.ShowModal() == wx.ID_OK:
                data = read_file(self, Path(dlg.GetPath()))
                if data is not None:
                    self._use_logo(data)

    def _use_logo(self, data: bytes) -> None:
        if not self._show_logo(data):
            self._show_logo(self._logo if isinstance(self._logo, bytes) else
                            self._stored_logo() if self._logo is False else None)
            wx.MessageBox(_("Slika nije čitljiva. Izaberite drugi PNG ili JPEG fajl."), _("Logo"),
                          wx.OK | wx.ICON_WARNING, self)
            return
        self._logo = data
        _png, w, h = prepare_logo(data)
        self.logo_label.SetLabel(_("Slika je sitna – logo\nna papiru može biti mutan.")
                                 if is_blurry(w, h, 18) else _("Logo: izabran novi (biće sačuvan)"))
        self.body.Layout()
        need = self.GetBestSize().height  # prvi logo: red je viši nego kada je prozor otvoren
        if need > self.GetSize().height:
            self.SetSize(wx.Size(self.GetSize().width, need))

    def _clear_logo(self, _evt: wx.CommandEvent) -> None:
        self._logo = None
        self._show_logo(None)
        self.logo_label.SetLabel(_("Logo: biće uklonjen"))

    def submit(self) -> bool:
        data = EntityData(**{f.name: self.form.get(f.name) for f in fields(EntityData)
                             if f.name != "document_script"},
                          document_script=str(self.form.value("document_script")))
        ctx = self.state.user
        if self.entity_id is None:
            self.entity_id = self.state.org.create_business_entity(ctx, data)
        else:
            self.state.org.update_business_entity(ctx, self.entity_id, data)
        if self._logo is not False:
            self.state.org.set_logo(ctx, self.entity_id, self._logo if isinstance(self._logo, bytes) else None)
        if self.activities is not None:
            known = lists.current().activities
            self.state.org.set_activities(ctx, self.entity_id, [known[i][0] for i in self.activities.GetCheckedItems()])
        return True


class NumberingPanel:
    """Polja numeracije – deo dijaloga prodavnice ili zaseban dijalog za B2B."""

    def __init__(self, dialog: FormDialog, seq: NumberingSequence | None) -> None:
        f = dialog.form
        f.text("n_pattern", _("Format broja"), seq.pattern if seq else "{broj}",
               hint="{prefix}{broj}/{godina}")
        f.text("n_prefix", _("Prefiks"), seq.prefix if seq else "")
        f.text("n_suffix", _("Sufiks"), seq.suffix if seq else "")
        f.text("n_digits", _("Broj cifara (0 = bez vodećih nula)"), str(seq.digits) if seq else "0")
        f.text("n_start", _("Početni broj"), str(seq.start_number) if seq else "1")
        f.text("n_next", _("Sledeći broj"), str(seq.next_number) if seq else "1")
        f.check("n_reset", _("Numeracija počinje od početka svake godine"), seq.yearly_reset if seq else False)
        self.form = f
        self.preview = theme.muted(dialog.body, "")
        dialog.extra.Add(self.preview, 0, wx.BOTTOM, 8)
        for key in ("n_pattern", "n_prefix", "n_suffix", "n_digits", "n_next"):
            f.fields[key].Bind(wx.EVT_TEXT, lambda _e: self.update_preview())
        self.original_next = seq.next_number if seq else None
        self.update_preview()

    def settings(self) -> NumberingSettings:
        f = self.form
        nxt = parse_int(f.get("n_next"), _("Sledeći broj"), required=True, minimum=1, maximum=10**9)
        return NumberingSettings(
            pattern=f.get("n_pattern") or "{broj}", prefix=f.get("n_prefix"), suffix=f.get("n_suffix"),
            digits=parse_int(f.get("n_digits"), _("Broj cifara"), minimum=0, maximum=10) or 0,
            start_number=parse_int(f.get("n_start"), _("Početni broj"), minimum=1, maximum=10**9) or 1,
            next_number=None if nxt == self.original_next else nxt, yearly_reset=bool(f.value("n_reset")))

    def update_preview(self) -> None:
        from datetime import date

        try:
            ns = self.settings()
            n = ns.next_number or self.original_next or 1
            text = format_number(ns.pattern, n, date.today().year, ns.digits, ns.prefix, ns.suffix)
            self.preview.SetLabel(_(f"Primer sledećeg broja: {text}"))
        except Exception:  # noqa: BLE001 – pregled tokom kucanja
            self.preview.SetLabel(_("Primer sledećeg broja: neispravan format"))


class StoreDialog(FormDialog):
    def __init__(self, parent: wx.Window, state: AppState, entity_id: uuid.UUID, store: Store | None = None) -> None:
        super().__init__(parent, _("Prodavnica") if store is None else _(f"Prodavnica – {store.name}"))
        self.state, self.entity_id, self.store = state, entity_id, store
        for f in fields(StoreData):
            self.form.text(f.name, _(STORE_LABELS[f.name]), getattr(store, f.name, "") or "",
                           required=f.name == "name")
        self.form.check("active", _("Aktivna"), store.is_active if store else True)
        self.seq = state.org.sequence_of(state.user, "B2C", entity_id, store.id) if store else None
        self.numbering = NumberingPanel(self, self.seq)
        self.finish(note=_("Numeracija je nezavisna za svaku prodavnicu. Već dodeljeni brojevi se ne\n"
                           "mogu ponovo koristiti."))

    def submit(self) -> bool:
        data = StoreData(**{f.name: self.form.get(f.name) for f in fields(StoreData)})
        ns = self.numbering.settings()
        ctx = self.state.user
        if self.store is None:
            if ns.next_number is None:
                ns.next_number = ns.start_number
            self.state.org.create_store(ctx, self.entity_id, data, ns)
        else:
            self.state.org.update_store(ctx, self.store.id, data, active=bool(self.form.value("active")))
            assert self.seq is not None
            self.state.org.set_numbering(ctx, self.seq.id, ns)
        return True


class B2BNumberingDialog(FormDialog):
    def __init__(self, parent: wx.Window, state: AppState, entity: BusinessEntity) -> None:
        super().__init__(parent, _(f"B2B numeracija – {entity.name}"))
        self.state = state
        self.seq = state.org.sequence_of(state.user, "B2B", entity.id)
        self.numbering = NumberingPanel(self, self.seq)
        self.finish(note=_("B2B reklamacije imaju posebnu numeraciju za svako pravno lice."))

    def submit(self) -> bool:
        self.state.org.set_numbering(self.state.user, self.seq.id, self.numbering.settings())
        return True


class RightsPanel:
    """Šablon prava (radno mesto) sa opisom i pojedinačna prava (ADR-032).

    Promena šablona popunjava štiklirana prava; ručna promena znači „prilagođeno“, a dugme
    „Vrati na šablon“ vraća prava šablona. Administrator firme uvek ima sva prava."""

    def __init__(self, dlg: FormDialog, role: Role, actions: frozenset[Action] | None) -> None:
        self.form = dlg.form
        parent = dlg.body
        self.role_choice = self.form.choice("role", _("Šablon (radno mesto)"),
                                            [(r, _(ROLE_LABELS[r])) for r in Role], role)
        box = wx.StaticBoxSizer(wx.VERTICAL, parent, _("Prava"))
        self.hint = wx.StaticText(box.GetStaticBox(), label="")
        box.Add(self.hint, 0, wx.ALL, 6)
        self.checks: dict[Action, wx.CheckBox] = {}
        for a in CUSTOM_ACTIONS:
            cb = wx.CheckBox(box.GetStaticBox(), label=_(ACTION_LABELS[a]))
            cb.Bind(wx.EVT_CHECKBOX, lambda _e: self._update_state())
            box.Add(cb, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 6)
            self.checks[a] = cb
        row = wx.BoxSizer(wx.HORIZONTAL)
        self.state_label = wx.StaticText(box.GetStaticBox(), label="")
        reset = wx.Button(box.GetStaticBox(), label=_("Vrati na šablon"))
        reset.Bind(wx.EVT_BUTTON, lambda _e: self._apply_template())
        row.Add(self.state_label, 1, wx.ALIGN_CENTER_VERTICAL)
        row.Add(reset, 0)
        box.Add(row, 0, wx.EXPAND | wx.ALL, 6)
        box.Add(wx.StaticText(box.GetStaticBox(), label=_(
            "Pregled imaju svi. Šta korisnik vidi (prodavnica, pravno lice, B2B/B2C) određuje opseg.")),
            0, wx.ALL, 6)
        dlg.extra.Add(box, 0, wx.EXPAND | wx.BOTTOM, 8)
        self.role_choice.Bind(wx.EVT_CHOICE, lambda _e: self._apply_template())
        self._set(role, actions)

    @property
    def role(self) -> Role:
        return self.form.value("role")

    def _set(self, role: Role, actions: frozenset[Action] | None) -> None:
        current = ROLE_ACTIONS[role] if actions is None else actions
        for a, cb in self.checks.items():
            cb.SetValue(a in current)
        self._update_state()

    def _apply_template(self) -> None:
        self._set(self.role, None)

    def _update_state(self) -> None:
        role = self.role
        admin = role is Role.TENANT_ADMIN
        for cb in self.checks.values():
            if admin:
                cb.SetValue(True)
            cb.Enable(not admin)
        self.hint.SetLabel(_(ROLE_HINTS[role]))
        custom = self.actions is not None
        self.state_label.SetLabel(_("Prilagođena prava") if custom else _("Prava šablona"))
        self.hint.GetParent().Layout()

    @property
    def actions(self) -> frozenset[Action] | None:
        """Štiklirana prava; None ako su ista kao šablon (ili je administrator)."""
        role = self.role
        chosen = frozenset(a for a, cb in self.checks.items() if cb.GetValue())
        if role is Role.TENANT_ADMIN or chosen | {Action.VIEW} == ROLE_ACTIONS[role]:
            return None
        return chosen


class UserDialog(FormDialog):
    def __init__(self, parent: wx.Window, state: AppState) -> None:
        super().__init__(parent, _("Novi korisnik"), cols=1)
        self.state = state
        f = self.form
        f.text("display", _("Ime i prezime"), required=True)
        f.text("username", _("Korisničko ime"), required=True)
        f.text("password", _("Početna lozinka"), required=True, password=True)
        f.text("password2", _("Ponovite lozinku"), required=True, password=True)
        self.rights = RightsPanel(self, Role.OPERATOR, None)
        self.finish(note=_("Opseg (pravno lice, prodavnica, B2B/B2C) podešavate posle kreiranja."))

    def submit(self) -> bool:
        f = self.form
        if f.get("password") != f.get("password2"):
            raise ValidationError(_("Lozinke se ne poklapaju."))
        self.state.users.create_user(self.state.user, f.get("username"), f.get("display"), f.get("password"),
                                     self.rights.role, self.rights.actions)
        return True


class EditUserDialog(FormDialog):
    """Ime i prezime i korisničko ime (ADR-038); prava, opseg i lozinka – posebna dugmad."""

    def __init__(self, parent: wx.Window, state: AppState, row: UserRow) -> None:
        super().__init__(parent, _(f"Izmena korisnika – {row.display_name}"), cols=1)
        self.state, self.user_id = state, row.user_id
        self.form.text("display", _("Ime i prezime"), row.display_name, required=True)
        self.form.text("username", _("Korisničko ime"), row.username, required=True)
        self.finish(note=_("Novo korisničko ime važi od sledeće prijave tog korisnika."))

    def submit(self) -> bool:
        self.state.users.update_user(self.state.user, self.user_id, self.form.get("username"),
                                     self.form.get("display"))
        return True


class SellersDialog(FormDialog):
    """Nalog prodavnice (ADR-038): prodavci koji rade pod jednim nalogom i biraju svoje ime."""

    def __init__(self, parent: wx.Window, state: AppState, row: UserRow) -> None:
        super().__init__(parent, _(f"Prodavci – {row.display_name}"), cols=1)
        self.state, self.user_id = state, row.user_id
        self.form.text("names", _("Ime i prezime prodavca (jedno po redu)"), "\n".join(row.sellers),
                       multiline=True, width=320)
        self.finish(note=_("Posle prijave ovim nalogom program pita „Ko radi?“, a ime izabranog prodavca\n"
                           "upisuje se uz reklamaciju i istoriju. Ime bira sam prodavac, bez lozinke.\n"
                           "Jedno ime – bira se samo, bez pitanja. Prazno – lični nalog (bez izbora prodavca)."))

    def submit(self) -> bool:
        self.state.users.set_sellers(self.state.user, self.user_id, self.form.get("names").splitlines())
        return True


class RightsDialog(FormDialog):
    """Izmena šablona i pojedinačnih prava postojećeg korisnika."""

    def __init__(self, parent: wx.Window, state: AppState, user_id: uuid.UUID, name: str, role: Role,
                 actions: frozenset[Action] | None) -> None:
        super().__init__(parent, _(f"Prava – {name}"), cols=1)
        self.state, self.user_id = state, user_id
        self.rights = RightsPanel(self, role, actions)
        self.finish()

    def submit(self) -> bool:
        self.state.users.set_role(self.state.user, self.user_id, self.rights.role, self.rights.actions)
        return True


class ScopeDialog(FormDialog):
    """Jedan opseg ovlašćenja; više opsega se dodaje ponovljenim izborom."""

    def __init__(self, parent: wx.Window, state: AppState) -> None:
        super().__init__(parent, _("Opseg ovlašćenja"), cols=1)
        self.state = state
        ents = state.org.list_business_entities(state.user)
        self.form.choice("entity", _("Pravno lice"), [(None, _("Sva pravna lica"))] + [(e.id, e.name) for e in ents])
        self.form.choice("module", _("Modul"), [(None, _("B2B i B2C")), ("B2B", "B2B"), ("B2C", "B2C")])
        self.store_choice = self.form.choice("store", _("Prodavnica"), [(None, _("Sve prodavnice"))])
        self.form.fields["entity"].Bind(wx.EVT_CHOICE, lambda _e: self._load_stores())
        self.scope: Scope | None = None
        self.finish(_("Dodaj"))

    def _load_stores(self) -> None:
        ent = self.form.value("entity")
        stores = self.state.org.list_stores(self.state.user, ent) if ent else []
        items = [(None, _("Sve prodavnice"))] + [(s.id, s.name) for s in stores]
        self.store_choice.Set([t for _v, t in items])
        self.store_choice.values = [v for v, _t in items]  # type: ignore[attr-defined]
        self.store_choice.SetSelection(0)

    def submit(self) -> bool:
        ent, module, store = self.form.value("entity"), self.form.value("module"), self.form.value("store")
        if store and module == "B2B":
            raise ValidationError(_("Prodavnica se bira samo za B2C."))
        self.scope = Scope(ent, store, "B2C" if store else module)
        return True


class PartnerDialog(FormDialog):
    def __init__(self, parent: wx.Window, state: AppState, partner: Customer | None = None, *,
                 entity_id: uuid.UUID | None = None) -> None:
        super().__init__(parent, _("Poslovni partner") if partner is None else _(f"Partner – {partner.name}"))
        self.state, self.partner, self.entity_id = state, partner, entity_id
        self.partner_id: uuid.UUID | None = partner.id if partner else None
        f = self.form
        g = (lambda k: str(getattr(partner, k) or "")) if partner else (lambda _k: "")
        f.text("name", _("Naziv"), g("name"), required=True)
        f.text("pib", _("PIB"), g("pib"))
        f.text("maticni_broj", _("Matični broj"), g("maticni_broj"))
        f.text("address", _("Adresa"), g("address"))
        f.text("city", _("Mesto"), g("city"))
        f.text("postal_code", _("Poštanski broj"), g("postal_code"))
        f.text("contact_person", _("Kontakt osoba"), g("contact_person"))
        f.text("phone", _("Telefon"), g("phone"))
        f.text("email", _("E-mail"), g("email"))
        f.spacer()  # da „odgovor“ i „rešavanje“ budu u istom redu
        f.text("agreed_response_days", _("Ugovoreni rok za odgovor (dana)"), g("agreed_response_days"))
        f.text("agreed_resolution_days", _("Ugovoreni rok za rešavanje (dana)"), g("agreed_resolution_days"))
        f.choice("agreed_day_type", _("Vrsta dana"), [("calendar", _("Kalendarski")), ("working", _("Radni"))],
                 partner.agreed_day_type if partner else "calendar")
        f.text("contract_terms", _("Ugovorni uslovi"), g("contract_terms"), multiline=True, width=300)
        self.finish(note=_("Za B2B se primenjuju samo ugovoreni rokovi – potrošački rokovi se ne primenjuju."))

    def submit(self) -> bool:
        f = self.form
        d = PartnerData(
            name=f.get("name"), pib=f.get("pib"), maticni_broj=f.get("maticni_broj"), address=f.get("address"),
            city=f.get("city"), postal_code=f.get("postal_code"), contact_person=f.get("contact_person"),
            phone=f.get("phone"), email=f.get("email"), contract_terms=f.get("contract_terms"),
            agreed_response_days=parse_int(f.get("agreed_response_days"), _("Rok za odgovor"), minimum=1, maximum=365),
            agreed_resolution_days=parse_int(f.get("agreed_resolution_days"), _("Rok za rešavanje"),
                                             minimum=1, maximum=365),
            agreed_day_type=f.value("agreed_day_type"))
        if self.partner_id is None:
            self.partner_id = self.state.catalog.create_partner(self.state.user, d, entity_id=self.entity_id)
        else:
            self.state.catalog.update_partner(self.state.user, self.partner_id, d)
        return True


class HolidayDialog(FormDialog):
    def __init__(self, parent: wx.Window, state: AppState) -> None:
        super().__init__(parent, _("Novi praznik / neradni dan"), cols=1)
        self.state = state
        self.form.date("day", _("Datum"), required=True)
        self.form.text("name", _("Naziv"), required=True)
        self.finish(note=_("Praznici utiču na rokove koji se računaju u radnim danima (npr. ugovoreni B2B rokovi)."))

    def submit(self) -> bool:
        day = parse_date(self.form.get("day"), _("Datum"))
        assert day is not None
        self.state.settings.add_holiday(self.state.user, day, self.form.get("name"))
        return True


def catalog_categories(state: AppState, entity_id: uuid.UUID | None, keep: str = "") -> lists.Items:
    """Vrste robe za šifarnik po delatnosti pravnog lica (ADR-041, ADR-042). Uz stariji server šifarnik je
    zajednički, pa važe delatnosti svih. Vrsta koju artikal već ima (``keep``) ostaje na listi."""
    chosen = {a for e in state.org.list_business_entities(state.user)
              if entity_id in (None, e.id) or not state.catalog_by_entity for a in activities.unpack(e.activities)}
    return lists.categories_for(chosen, keep)


class ProductDialog(FormDialog):
    """Artikal kataloga (šifra, naziv, vrsta robe)."""

    def __init__(self, parent: wx.Window, state: AppState, product: Product | None = None, *,
                 entity_id: uuid.UUID | None = None) -> None:
        super().__init__(parent, _("Artikal") if product is None else _(f"Artikal – {product.name}"))
        self.state, self.product_id, self.entity_id = state, (product.id if product else None), entity_id
        f = self.form
        f.text("code", _("Šifra"), product.code if product else "")
        f.text("name", _("Naziv"), product.name if product else "", required=True, width=300)
        f.choice("category", _("Vrsta robe"), catalog_categories(state, entity_id, product.category if product else ""),
                 product.category if product else GoodsCategory.OSTALO.value)
        self.finish()

    def submit(self) -> bool:
        f = self.form
        d = ProductRow(name=f.get("name"), code=f.get("code"), category=f.value("category"))
        if self.product_id is None:
            self.product_id = self.state.catalog.create_product(self.state.user, d.name, d.code, d.category,
                                                                  entity_id=self.entity_id)
        else:
            self.state.catalog.update_product(self.state.user, self.product_id, d)
        return True
