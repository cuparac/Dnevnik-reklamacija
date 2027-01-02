"""Šabloni dokumenata reklamacije (spec §13).

Zakonski rokovi i osnov se ne pišu u šablon: datumi dolaze iz izračunatih rokova reklamacije,
a osnov i broj dana iz tabele ``legal_rules`` (ADR-019). Za B2B se pominju samo ugovoreni rokovi.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from reklamacije.core.complaints.adr import LIST_URL as ADR_LIST_URL
from reklamacije.core.complaints.adr import bodies_for
from reklamacije.core.complaints.enums import (
    ConsumerRequest, Decision, DeliveryMethod, GoodsCategory, ReceiptMethod,
)
from reklamacije.core.complaints.labels import (
    CATEGORY_LABELS, DEADLINE_LABELS, DECISION_LABELS, DELIVERY_LABELS, RECEIPT_LABELS, REQUEST_LABELS, label,
    legal_category,
)
from reklamacije.core.complaints.serials import display_serials
from reklamacije.core.complaints.status import LABELS as STATUS_LABELS
from reklamacije.core.complaints.status import Status
from reklamacije.core.documents.model import (
    Document, Fields, Heading, Paragraph, Party, Signatures, Table,
)
from reklamacije.core.documents.style import DEFAULT_STYLE, DocumentStyle, fill
from reklamacije.core.errors import ValidationError
from reklamacije.core.script import Raw
from reklamacije.core.text import local_time

KINDS: dict[str, str] = {
    "potvrda_prijema": "Potvrda o prijemu reklamacije",
    "odgovor": "Odgovor na reklamaciju",
    "produzenje": "Obaveštenje o produženju roka",
    "dodatna_dokumentacija": "Zahtev za dodatnu dokumentaciju",
    "realizacija": "Dokument o realizaciji reklamacije",
    "interni": "Interni list reklamacije",
}


# Zvanična lista tela (čl. 172 ZZP 35/2026), vodi je ministarstvo; provereno 20.12.2026.


NOTICE_FONT = 12.5  # obaveštenje se čita sa zida


@dataclass(frozen=True)
class RuleInfo:
    days: int
    basis: str      # npr. „Zakon o zaštiti potrošača („Sl. glasnik RS“ 35/2026), čl. 63“


@dataclass
class DocInput:
    """Sve što šablon treba – priprema ga DocumentService (sa proverom prava)."""

    complaint: Any                      # models.Complaint
    items: list[Any]                    # models.ComplaintItem
    deadlines: dict[str, Any]           # kind → models.ComplaintDeadline
    rules: dict[str, RuleInfo]          # rule_code → osnov
    reply_rule: RuleInfo | None         # rok za izjašnjenje potrošača (B2C)
    today: date
    logo: bytes | None = None
    issued_by: str = ""                 # ime korisnika koji izdaje dokument
    history: list[tuple[datetime, str, str, str]] = field(default_factory=list)  # vreme, od, do, korisnik
    attachments: list[str] = field(default_factory=list)
    extra_text: str = ""                # zahtev za dokumentaciju: šta se traži
    extra_due: date | None = None       # zahtev za dokumentaciju: do kada
    style: DocumentStyle = DEFAULT_STYLE  # šablon izgleda pravnog lica (ADR-025)


def _d(v: date | datetime | None) -> str:
    return v.strftime("%d.%m.%Y") if v else ""


def _dt(v: datetime | None) -> str:
    return v.strftime("%d.%m.%Y u %H:%M") if v else ""


def _money(v: Decimal | None) -> str:
    if v is None:
        return ""
    return f"{v:,.2f}".replace(",", " ").replace(".", ",").replace(" ", ".") + " RSD"


def _qty(v: Decimal) -> str:
    return format(v.normalize(), "f").replace(".", ",")


def _join(*parts: str, sep: str = ", ") -> str:
    return sep.join(p.strip() for p in parts if p and p.strip())


def _place(d: dict[str, Any]) -> str:
    return _join(d.get("address", ""), _join(d.get("postal_code", ""), d.get("city", ""), sep=" "))


def _issuer(c: Any, style: DocumentStyle = DEFAULT_STYLE) -> Party:
    return issuer_party(c.entity_snapshot or {}, style)


def issuer_party(e: dict[str, Any], style: DocumentStyle = DEFAULT_STYLE) -> Party:
    """Zaglavlje pravnog lica (iz snimka u reklamaciji ili trenutnih podataka – izveštaji)."""
    lines = [e.get("full_name") or "", _place(e),
             _join(f"PIB: {e['pib']}" if e.get("pib") else "", f"MB: {e['maticni_broj']}" if e.get("maticni_broj") else "",
                   sep=" · ") if style.show_ids else "",
             _join(f"Tel: {e['phone']}" if e.get("phone") else "", Raw(e.get("email") or ""),
                   Raw(e.get("website") or ""), sep=" · ") if style.show_contact else ""]
    return Party(e.get("name", ""), tuple(x for x in lines if x))


def _store(c: Any) -> Party | None:
    st = c.store_snapshot
    if not st:
        return None
    name = st.get("name", "") + (f" ({st['code']})" if st.get("code") else "")
    lines = [_place(st), _join(f"Tel: {st['phone']}" if st.get("phone") else "", Raw(st.get("email") or ""), sep=" · ")]
    return Party(f"Prodavnica: {name}", tuple(x for x in lines if x))


def _customer(c: Any) -> Party:
    cu = c.customer_snapshot or {}
    title = "Potrošač" if c.module == "B2C" else "Poslovni partner"
    lines = [cu.get("name", ""), _place(cu),
             _join(f"PIB: {cu['pib']}" if cu.get("pib") else "", f"Kontakt: {cu['contact_person']}" if cu.get("contact_person") else "", sep=" · "),
             _join(f"Tel: {cu['phone']}" if cu.get("phone") else "", Raw(cu.get("email") or ""), sep=" · ")]
    return Party(title, tuple(x for x in lines if x))


def _number(c: Any) -> Raw:
    return Raw(c.number_display)


def _items_table(items: list[Any], with_price: bool = True) -> Table:
    cols = ["R. br.", "Naziv", "Šifra", "Serijski broj", "Kol."] + (["Cena"] if with_price else [])
    rows = []
    for i, it in enumerate(items, 1):
        row = [str(i), Raw(it.name), Raw(it.code or ""), Raw(display_serials(it.serial_number)), Raw(_qty(it.quantity))]
        if with_price:
            row.append(Raw(_money(it.price)))
        rows.append(tuple(row))
    widths = (0.8, 4.0, 1.6, 2.0, 0.8) + ((1.6,) if with_price else ())
    right = (0, 4, 5) if with_price else (0, 4)
    return Table(tuple(cols), tuple(rows), widths, right)


def _due(inp: DocInput, kind: str) -> date | None:
    d = inp.deadlines.get(kind)
    return d.due_date if d is not None else None


def _basis(inp: DocInput, kind: str) -> str:
    d = inp.deadlines.get(kind)
    if d is None or not d.rule_code or d.rule_code == "UGOVOR":
        return ""
    r = inp.rules.get(d.rule_code)
    return r.basis if r else ""


def style_fields(style: DocumentStyle) -> dict[str, Any]:
    """Vizuelni deo šablona za ``Document`` (isto i za izveštaje)."""
    return {"accent": style.color, "font_size": style.font_size, "logo_position": style.logo_position,
            "logo_height_mm": style.logo_height_mm, "header_note": style.header_note}


def _base(inp: DocInput, kind: str, recipient: bool = True) -> dict[str, Any]:
    c, st = inp.complaint, inp.style
    title = st.for_kind(kind).title or KINDS[kind]
    return {
        "kind": kind, "title": title.upper(), "subtitle": f"Broj reklamacije: {c.number_display}",
        "issuer": _issuer(c, st), "store": _store(c), "recipient": _customer(c) if recipient else None,
        "place_date": _join((c.store_snapshot or c.entity_snapshot or {}).get("city", ""), _d(inp.today)),
        "logo": inp.logo if st.logo_position != "bez" else None,
        "footer": _join(KINDS[kind], st.footer_text, sep=" · "),
        "filename": f"{kind}-{c.number_display}.pdf".replace("/", "-").replace(" ", "_"),
        **style_fields(st),
    }


def _request(c: Any) -> str:
    return _join(label(REQUEST_LABELS, ConsumerRequest, c.consumer_request), c.consumer_request_note, sep=" – ")


def _received_fields(c: Any) -> list[tuple[str, str]]:
    return [("Broj reklamacije", _number(c)), ("Datum i vreme prijema", _dt(c.received_at)),
            ("Način prijema", label(RECEIPT_LABELS, ReceiptMethod, c.receipt_method))]


def privacy_notice(entity: dict[str, Any]) -> list[Any]:
    """Šta se potrošaču kaže kada se uzimaju njegovi podaci (čl. 23 ZZPL, „Sl. glasnik RS“ 87/2018).

    Stoji ispod potpisa: potpis potvrđuje prijem reklamacije, nije pristanak na obradu.
    """
    who = _join(entity.get("name", ""), _place(entity), entity.get("phone") or "", entity.get("email") or "")
    return [Paragraph("Obaveštenje o obradi podataka o ličnosti", small=True), Paragraph(
        f"Rukovalac podacima je {who}. Podatke sa ove potvrde i priloge uz reklamaciju koristimo da bismo primili i "
        "rešili reklamaciju, dostavili vam odgovor i vodili evidenciju. Osnov je zakonska obaveza trgovca (čl. 63 "
        "Zakona o zaštiti potrošača). Ime i prezime su obavezni deo evidencije, a bez kontakta ne možemo da vam "
        "dostavimo odgovor. Podatke mogu da dobiju samo oni kojima su potrebni za rešavanje reklamacije (na primer "
        "servis ili proizvođač), telo za vansudsko rešavanje sporova i nadležni organi. Evidencija se čuva najmanje "
        "dve godine od podnošenja reklamacije. Odluke se ne donose automatski. Imate pravo da tražite pristup "
        "podacima, njihovu ispravku, brisanje ili ograničenje obrade, pravo na prigovor, kao i pravo na pritužbu "
        "Povereniku za informacije od javnog značaja i zaštitu podataka o ličnosti, u skladu sa Zakonom o zaštiti "
        "podataka o ličnosti.", small=True)]


# ------------------------------------------------------------------------------- šabloni
def receipt_confirmation(inp: DocInput) -> Document:
    c = inp.complaint
    rows = _received_fields(c)
    if c.module == "B2C":
        rows += [("Dokaz o kupovini", c.proof_of_purchase), ("Datum kupovine", _d(c.purchase_date)),
                 ("Vrsta robe", label(CATEGORY_LABELS, GoodsCategory, legal_category(c.goods_category))),
                 ("Zahtev potrošača", _request(c))]
    else:
        rows += [("Broj fakture", Raw(c.invoice_number or "")), ("Broj otpremnice", Raw(c.delivery_note_number or "")),
                 ("Datum isporuke", _d(c.delivery_date))]
    blocks: list[Any] = [Fields(tuple(rows)), Heading("Reklamirana roba"), _items_table(inp.items)]
    if c.defect_description.strip():
        blocks += [Heading("Opis nedostatka"), Paragraph(c.defect_description)]
    if c.module == "B2C" and c.consumer_statement.strip():
        blocks += [Heading("Izjava potrošača"), Paragraph(c.consumer_statement)]
    blocks.append(Heading("Rokovi"))
    resp, res = _due(inp, "odgovor"), _due(inp, "resavanje")
    if c.module == "B2C":
        if c.resolved_on_receipt:
            blocks.append(Paragraph("Reklamacija je rešena prilikom prijema, u skladu sa zahtevom potrošača."))
        else:
            text = f"Reklamacija je zavedena pod brojem {c.number_display}."
            if resp:
                text += f" Odgovor na reklamaciju dostavićemo vam najkasnije do {_d(resp)}."
            if res:
                text += (f" Rok za rešavanje reklamacije, prema trenutnim podacima, ističe {_d(res)}; "
                         "rok miruje od dana kada primite naš odgovor do dana kada nam dostavite izjašnjenje.")
            blocks.append(Paragraph(text))
            basis = _basis(inp, "odgovor")
            if basis:
                blocks.append(Paragraph(f"Osnov: {basis}."))
    else:
        text = f"Reklamacija je zavedena pod brojem {c.number_display}."
        if resp or res:
            text += " Ugovoreni rokovi: " + _join(f"odgovor do {_d(resp)}" if resp else "",
                                                 f"rešavanje do {_d(res)}" if res else "") + "."
        blocks.append(Paragraph(text))
    blocks.append(Signatures(("Reklamaciju primio (ime, prezime i potpis)",
                              "Podnosilac reklamacije" if c.module == "B2C" else "Za partnera")))
    if c.module == "B2C":
        blocks += privacy_notice(c.entity_snapshot or {})
    return Document(**_base(inp, "potvrda_prijema"), blocks=tuple(blocks))


def response(inp: DocInput) -> Document:
    c = inp.complaint
    if not c.decision or c.response_sent_at is None:  # odluka upisana samo kroz status nema obrazloženje ni predlog
        raise ValidationError("Za odgovor prvo upišite odluku i odgovor (dugme „Odgovor…“ u reklamaciji).")
    b2c = c.module == "B2C"
    rows = [  # broj i datum prijema su u uvodnoj rečenici
        ("Vaš zahtev", _request(c) if b2c else ""),
        ("Odluka", label(DECISION_LABELS, Decision, c.decision)),
        ("Način dostavljanja", label(DELIVERY_LABELS, DeliveryMethod, c.response_delivery_method)),
    ]
    blocks: list[Any] = [Paragraph("Poštovani," if c.module == "B2C" else "Poštovani partneru,"),
                         Paragraph(f"povodom vaše reklamacije broj {c.number_display} od {_d(c.received_at)} "
                                   "obaveštavamo vas o sledećem:"),
                         Fields(tuple(rows)), Heading("Reklamirana roba"), _items_table(inp.items, with_price=False)]
    if c.decision_reason.strip():
        blocks += [Heading("Obrazloženje"), Paragraph(c.decision_reason)]
    if c.proposed_resolution.strip():
        blocks += [Heading("Predlog rešavanja reklamacije"), Paragraph(c.proposed_resolution)]
    if b2c and c.decision in (Decision.ODBIJENA.value, Decision.DELIMICNO.value):
        blocks += [Heading("Vansudsko rešavanje spora"), Paragraph(
            "Ako niste saglasni sa ovom odlukom, spor možete rešiti vansudskim putem, pred telom za vansudsko "
            "rešavanje potrošačkih sporova. Trgovac je po zakonu obavezan da učestvuje u tom postupku. Predlog se "
            "podnosi nekom od nadležnih tela sa liste koju objavljuje ministarstvo nadležno za zaštitu potrošača."),
            Fields((("Lista nadležnih tela", Raw(ADR_LIST_URL)),))]
        near = bodies_for(c)
        if near:
            blocks += [Paragraph(f"Tela sa te liste u mestu {near[0].city} (možete izabrati i bilo koje drugo):"),
                       Fields(tuple((b.name, f"{b.address}, tel. {b.phone}") for b in near))]
    if b2c and inp.reply_rule:
        what = "ovim odgovorom" if c.decision == Decision.ODBIJENA.value else "predlogom"
        blocks.append(Heading("Vaša obaveza da se izjasnite"))
        blocks.append(Paragraph(
            f"Dužni ste da se o ovom odgovoru izjasnite najkasnije u roku od {inp.reply_rule.days} dana od dana kada "
            f"ste ga primili. Ako se ne izjasnite u tom roku, smatraće se da niste saglasni sa {what}. "
            "Rok za rešavanje reklamacije zastaje kada primite ovaj odgovor i nastavlja da teče kada primimo vaše "
            "izjašnjenje."))
        blocks.append(Paragraph(f"Osnov: {inp.reply_rule.basis}."))
        blocks.append(Heading("Izjašnjenje potrošača"))
        box = "[\u00a0\u00a0\u00a0\u00a0]"  # ReportLab sažima obične razmake
        blocks.append(Paragraph(f"{box} Saglasan/na sam sa {what}" + "\u00a0" * 12 + f"{box} Nisam saglasan/na sa {what}"))
        blocks.append(Signatures(("Za trgovca", "Potrošač (datum i potpis)")))
    else:
        blocks.append(Signatures(("Za trgovca", "Primio")))
    return Document(**_base(inp, "odgovor"), blocks=tuple(blocks))


def extension_notice(inp: DocInput) -> Document:
    c = inp.complaint
    if not c.extension_until:
        raise ValidationError("Rok nije produžen. Prvo evidentirajte produženje (dugme „Produži rok…“).")
    rows = _received_fields(c) + [("Novi rok za rešavanje", _d(c.extension_until)),
                                  ("Saglasnost potrošača data" if c.module == "B2C" else "Saglasnost kupca data", _d(c.extension_consent_at))]
    blocks: list[Any] = [
        Paragraph(f"Obaveštavamo vas da je rok za rešavanje reklamacije broj {c.number_display} produžen do "
                  f"{_d(c.extension_until)}."),
        Fields(tuple(rows)), Heading("Razlog produženja"), Paragraph(c.extension_reason),
    ]
    if c.module == "B2C":
        blocks.append(Paragraph("Rok se produžava jednom, uz vašu saglasnost, kako je evidentirano iznad."))
    blocks.append(Signatures(("Za trgovca", "Primio")))
    return Document(**_base(inp, "produzenje"), blocks=tuple(blocks))


def documentation_request(inp: DocInput) -> Document:
    c = inp.complaint
    if not inp.extra_text.strip():
        raise ValidationError("Navedite koja dokumentacija je potrebna.")
    blocks: list[Any] = [
        Paragraph(f"Radi rešavanja reklamacije broj {c.number_display} od {_d(c.received_at)} molimo vas da "
                  "nam dostavite sledeću dokumentaciju:"),
        Paragraph(inp.extra_text),
    ]
    if inp.extra_due:
        blocks.append(Paragraph(f"Dokumentaciju dostavite najkasnije do {_d(inp.extra_due)}.", bold=True))
    blocks += [Fields(tuple(_received_fields(c))), Heading("Reklamirana roba"),
               _items_table(inp.items, with_price=False), Signatures(("Za trgovca", "Primio"))]
    return Document(**_base(inp, "dodatna_dokumentacija"), blocks=tuple(blocks))


def resolution_record(inp: DocInput) -> Document:
    c = inp.complaint
    if not c.resolved_at:
        raise ValidationError("Reklamacija nije rešena. Prvo evidentirajte rešavanje (dugme „Rešeno…“).")
    rows = _received_fields(c) + [("Odluka", label(DECISION_LABELS, Decision, c.decision)),
                                  ("Datum rešavanja", _d(c.resolved_at))]
    blocks: list[Any] = [Fields(tuple(rows)), Heading("Reklamirana roba"), _items_table(inp.items),
                         Heading("Način rešavanja"), Paragraph(c.resolution_method),
                         Paragraph("Potpisom potvrđujem da je reklamacija rešena na navedeni način."),
                         Signatures(("Za trgovca", "Potrošač" if c.module == "B2C" else "Za partnera"))]
    return Document(**_base(inp, "realizacija"), blocks=tuple(blocks))


def internal_sheet(inp: DocInput) -> Document:
    c = inp.complaint
    rows = _received_fields(c) + [
        ("Modul", c.module), ("Status", STATUS_LABELS.get(Status(c.status), str(c.status))),
        ("Vrsta robe", label(CATEGORY_LABELS, GoodsCategory, legal_category(c.goods_category))),
        ("Zahtev potrošača", _request(c)),
        ("Dokaz o kupovini", c.proof_of_purchase), ("Datum kupovine", _d(c.purchase_date)),
        ("Broj fakture", Raw(c.invoice_number or "")), ("Broj otpremnice", Raw(c.delivery_note_number or "")),
        ("Potvrda o prijemu izdata", _dt(c.receipt_confirmation_at and local_time(c.receipt_confirmation_at))),
        ("Odluka", label(DECISION_LABELS, Decision, c.decision)),
        ("Odgovor poslat / primljen", _join(_d(c.response_sent_at), _d(c.response_delivered_at), sep=" / ")),
        ("Način dostavljanja odgovora", label(DELIVERY_LABELS, DeliveryMethod, c.response_delivery_method)),
        ("Izjašnjenje potrošača", _join(_d(c.consumer_reply_received_at),
                                         {True: "saglasan", False: "nije saglasan", None: ""}[c.consumer_agreed])),
        ("Produženje roka", _join(_d(c.extension_until), c.extension_reason)),
        ("Rešeno", _join(_d(c.resolved_at), c.resolution_method)),
        ("Napomena zaposlenog", c.employee_note),
    ]
    dl = [(DEADLINE_LABELS.get(k, k), _d(d.due_date), "ispunjen " + _d(d.fulfilled_at) if d.fulfilled_at else "",
           Raw(d.rule_code or "")) for k, d in sorted(inp.deadlines.items())]
    blocks: list[Any] = [Fields(tuple(rows)), Heading("Artikli"), _items_table(inp.items)]
    if c.defect_description.strip():
        blocks += [Heading("Opis nedostatka"), Paragraph(c.defect_description)]
    if dl:
        blocks += [Heading("Rokovi"), Table(("Rok", "Datum", "Ispunjenje", "Pravilo"), tuple(dl), (2.5, 1.2, 1.8, 2.5))]
    if inp.history:
        blocks += [Heading("Istorija statusa"),
                   Table(("Vreme", "Prethodni status", "Novi status", "Korisnik"),
                         tuple((_dt(t), a, b, u) for t, a, b, u in inp.history), (1.8, 2, 2, 2))]
    if inp.attachments:
        blocks += [Heading("Prilozi"), Paragraph(", ".join(inp.attachments))]
    base = _base(inp, "interni", recipient=False)
    base["footer"] = _join("Interni dokument – nije za potrošača", inp.style.footer_text, sep=" · ")
    return Document(**base, blocks=tuple(blocks))


def store_notice(entity: dict[str, Any], store: dict[str, Any], rules: dict[str, RuleInfo],
                 style: DocumentStyle, logo: bytes | None, today: date) -> Document:
    """Obaveštenje koje se ističe na prodajnom mestu (čl. 63 st. 4 i čl. 173 st. 3 ZZP 35/2026).

    ``rules``: rok → pravilo (``odgovor``, ``resavanje``, ``resavanje_duze``); bez pravila se rok ne navodi.
    """
    name = store["name"]
    place = _place(store)
    phone = store.get("phone") or entity.get("phone") or ""
    email = store.get("email") or entity.get("email") or ""
    blocks: list[Any] = [
        Heading("Gde se primaju reklamacije"),
        Fields((("Prodavnica", name), ("Adresa", place), ("Telefon", Raw(phone)), ("E-mail", Raw(email)))),
        Paragraph("Reklamacije prima ovlašćeno lice tokom celog radnog vremena."),
        Heading("Kako se izjavljuje reklamacija"),
        Paragraph("Usmeno u prodavnici, telefonom, pisanim putem, elektronskim putem ili na trajnom nosaču podataka, "
                  "uz račun na uvid ili drugi dokaz o kupovini (kopija računa, slip i slično)."),
        Paragraph("Reklamacija se prima i bez originalne ambalaže. Utvrđivanje nesaobraznosti se ne "
                  "naplaćuje."),
    ]
    text = "O prijemu reklamacije izdajemo potvrdu sa brojem pod kojim je zavedena."
    resp, reso, longer = (rules.get(k) for k in ("odgovor", "resavanje", "resavanje_duze"))
    if resp:
        text += f" Na reklamaciju odgovaramo najkasnije u roku od {resp.days} dana od dana prijema."
    if reso:
        text += f" Rok za rešavanje reklamacije je najduže {reso.days} dana"
        text += f", a za tehničku robu i nameštaj {longer.days} dana" if longer else ""
        text += ", od dana podnošenja reklamacije."
    blocks += [Heading("Šta sledi posle prijema"), Paragraph(text)]
    if resp:
        blocks.append(Paragraph(f"Osnov za rokove: {resp.basis}."))
    blocks += [Heading("Vansudsko rešavanje sporova"),
               Paragraph("Trgovac je po zakonu obavezan da učestvuje u postupku vansudskog rešavanja potrošačkih "
                         "sporova.", bold=True),
               Paragraph("Postupak može da pokrene potrošač koji je prethodno izjavio reklamaciju trgovcu."),
               Fields((("Lista nadležnih tela", Raw(ADR_LIST_URL)),))]
    fields: dict[str, Any] = {**style_fields(style), "font_size": NOTICE_FONT}
    return Document(kind="obavestenje", title="OBAVEŠTENJE O REKLAMACIJAMA", subtitle=name,
                    issuer=issuer_party(entity, style), place_date=_join(store.get("city", ""), _d(today)),
                    logo=logo if style.logo_position != "bez" else None, footer="Obaveštenje o reklamacijama",
                    blocks=tuple(blocks), filename="obavestenje-o-reklamacijama.pdf", **fields)


def with_texts(doc: Document, inp: DocInput) -> Document:
    """Dodatni tekstovi iz šablona: uvod na početku, zaključak pre potpisa. Ništa se ne uklanja."""
    kt = inp.style.for_kind(doc.kind)
    if not (kt.intro or kt.closing):
        return doc
    c = inp.complaint
    values = {"{broj}": c.number_display, "{datum_prijema}": _d(c.received_at),
              "{kupac}": (c.customer_snapshot or {}).get("name", ""), "{datum}": _d(inp.today)}
    blocks = list(doc.blocks)
    if kt.closing:
        at = next((i for i, b in enumerate(blocks) if isinstance(b, Signatures)), len(blocks))
        blocks.insert(at, Paragraph(fill(kt.closing, values)))
    if kt.intro:
        blocks.insert(0, Paragraph(fill(kt.intro, values)))
    return replace(doc, blocks=tuple(blocks))


def style_preview(style: DocumentStyle, entity: dict[str, Any], logo: bytes | None, today: date) -> Document:
    """Primer dokumenta (izmišljeni kupac i artikal) za pregled šablona pre uvoza."""
    kt = style.for_kind("potvrda_prijema")
    values = {"{broj}": "P1-123", "{datum_prijema}": _d(today), "{kupac}": "Petar Petrović", "{datum}": _d(today)}
    blocks: list[Any] = [Paragraph(fill(kt.intro, values))] if kt.intro else []
    blocks += [Fields((("Broj reklamacije", Raw("P1-123")), ("Datum i vreme prijema", _d(today)),
                       ("Zahtev potrošača", "Opravka"))),
               Heading("Reklamirana roba"),
               Table(("R. br.", "Naziv", "Šifra", "Kol.", "Cena"),
                     (("1", "Primer artikla", Raw("10025"), Raw("1"), Raw(_money(Decimal("12990")))),),
                     (0.8, 4.0, 1.6, 0.8, 1.6), (0, 3, 4)),
               Heading("Opis nedostatka"), Paragraph("Primer teksta – ovako izgleda običan pasus u dokumentu.")]
    if kt.closing:
        blocks.append(Paragraph(fill(kt.closing, values)))
    blocks.append(Signatures(("Reklamaciju primio", "Podnosilac reklamacije")))
    return Document(kind="potvrda_prijema", title=(kt.title or KINDS["potvrda_prijema"]).upper(),
                    subtitle="PRIMER – pregled šablona", issuer=issuer_party(entity, style),
                    recipient=Party("Potrošač", ("Petar Petrović", "Primer ulica 1, 11000 Beograd")),
                    place_date=_join(entity.get("city", ""), _d(today)),
                    logo=logo if style.logo_position != "bez" else None,
                    footer=_join("Pregled šablona", style.footer_text, sep=" · "),
                    blocks=tuple(blocks), filename="primer-sablona.pdf", **style_fields(style))


def build(kind: str, inp: DocInput) -> Document:
    return with_texts(BUILDERS[kind](inp), inp)


BUILDERS = {
    "potvrda_prijema": receipt_confirmation, "odgovor": response, "produzenje": extension_notice,
    "dodatna_dokumentacija": documentation_request, "realizacija": resolution_record, "interni": internal_sheet,
}
