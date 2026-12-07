"""Dijalozi administracije: pravna lica, prodavnice, numeracija, korisnici, partneri, praznici."""

from __future__ import annotations

import uuid
from dataclasses import fields

import wx

from reklamacije.apps.desktop import theme
from reklamacije.apps.desktop.i18n import _
from reklamacije.apps.desktop.presenters import CATEGORY_LABELS, ROLE_LABELS, parse_date, parse_int
from reklamacije.apps.desktop.state import AppState
from reklamacije.apps.desktop.widgets import FormDialog
from reklamacije.core.complaints.enums import GoodsCategory, Module
from reklamacije.core.errors import ValidationError
from reklamacije.core.numbering.format import format_number
from reklamacije.core.security.permissions import Role, Scope
from reklamacije.core.services.catalog import PartnerData, ProductRow
from reklamacije.core.services.org import EntityData, NumberingSettings, StoreData
from reklamacije.infrastructure.database.models import BusinessEntity, Customer, NumberingSequence, Product, Store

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
        row.Add(self.logo_label, 1, wx.ALIGN_CENTER_VERTICAL)
        row.Add(pick, 0, wx.LEFT, 8)
        row.Add(clear, 0, wx.LEFT, 8)
        self.extra.Add(row, 0, wx.EXPAND | wx.BOTTOM, 8)
        self.finish(note=_("Izmena podataka ne menja već evidentirane reklamacije (čuvaju snimak podataka)."))

    def _pick_logo(self, _evt: wx.CommandEvent) -> None:
        with wx.FileDialog(self, _("Izaberite logo"), wildcard="Slike (*.png;*.jpg;*.jpeg)|*.png;*.jpg;*.jpeg",
                           style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST) as dlg:
            if dlg.ShowModal() == wx.ID_OK:
                with open(dlg.GetPath(), "rb") as fh:
                    self._logo = fh.read()
                self.logo_label.SetLabel(_("Logo: izabran novi (biće sačuvan)"))

    def _clear_logo(self, _evt: wx.CommandEvent) -> None:
        self._logo = None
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


class UserDialog(FormDialog):
    def __init__(self, parent: wx.Window, state: AppState) -> None:
        super().__init__(parent, _("Novi korisnik"), cols=1)
        self.state = state
        f = self.form
        f.text("display", _("Ime i prezime"), required=True)
        f.text("username", _("Korisničko ime"), required=True)
        f.text("password", _("Početna lozinka"), required=True, password=True)
        f.choice("role", _("Uloga"), [(r, _(ROLE_LABELS[r])) for r in Role], Role.OPERATOR)
        self.finish(note=_("Opseg (pravno lice, prodavnica, B2B/B2C) podešavate posle kreiranja."))

    def submit(self) -> bool:
        f = self.form
        self.state.users.create_user(self.state.user, f.get("username"), f.get("display"), f.get("password"),
                                     f.value("role"))
        return True


class ScopeDialog(FormDialog):
    """Jedan opseg ovlašćenja; više opsega se dodaje ponovljenim izborom."""

    def __init__(self, parent: wx.Window, state: AppState) -> None:
        super().__init__(parent, _("Dodaj opseg ovlašćenja"), cols=1)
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
    def __init__(self, parent: wx.Window, state: AppState, partner: Customer | None = None) -> None:
        super().__init__(parent, _("Poslovni partner") if partner is None else _(f"Partner – {partner.name}"))
        self.state, self.partner = state, partner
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
            self.partner_id = self.state.catalog.create_partner(self.state.user, d)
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


MODULE_LABELS = {Module.B2B: "B2B – veleprodaja", Module.B2C: "B2C – maloprodaja"}


class ProductDialog(FormDialog):
    """Artikal kataloga (šifra, naziv, vrsta robe)."""

    def __init__(self, parent: wx.Window, state: AppState, product: Product | None = None) -> None:
        super().__init__(parent, _("Artikal") if product is None else _(f"Artikal – {product.name}"))
        self.state, self.product_id = state, (product.id if product else None)
        f = self.form
        f.text("code", _("Šifra"), product.code if product else "")
        f.text("name", _("Naziv"), product.name if product else "", required=True, width=300)
        f.choice("category", _("Vrsta robe"), [(k.value, v) for k, v in CATEGORY_LABELS.items()],
                 product.category if product else GoodsCategory.OSTALO.value)
        self.finish()

    def submit(self) -> bool:
        f = self.form
        d = ProductRow(name=f.get("name"), code=f.get("code"), category=f.value("category"))
        if self.product_id is None:
            self.product_id = self.state.catalog.create_product(self.state.user, d.name, d.code, d.category)
        else:
            self.state.catalog.update_product(self.state.user, self.product_id, d)
        return True
