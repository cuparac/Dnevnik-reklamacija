"""Šabloni dokumenata reklamacije (spec §13).

Zakonski rokovi i osnov se ne pišu u šablon: datumi dolaze iz izračunatih rokova reklamacije,
a osnov i broj dana iz tabele ``legal_rules`` (ADR-019). Za B2B se pominju samo ugovoreni rokovi.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from reklamacije.core.complaints.enums import (
    ConsumerRequest, Decision, DeliveryMethod, GoodsCategory, ReceiptMethod,
)
from reklamacije.core.complaints.labels import (
    CATEGORY_LABELS, DEADLINE_LABELS, DECISION_LABELS, DELIVERY_LABELS, RECEIPT_LABELS, REQUEST_LABELS, label,
)
from reklamacije.core.complaints.status import LABELS as STATUS_LABELS
from reklamacije.core.complaints.status import Status
from reklamacije.core.documents.model import (
    Document, Fields, Heading, Paragraph, Party, Signatures, Table,
)
from reklamacije.core.errors import ValidationError
from reklamacije.core.script import Raw

KINDS: dict[str, str] = {
    "potvrda_prijema": "Potvrda o prijemu reklamacije",
    "odgovor": "Odgovor na reklamaciju",
    "produzenje": "Obaveštenje o produženju roka",
    "dodatna_dokumentacija": "Zahtev za dodatnu dokumentaciju",
    "realizacija": "Dokument o realizaciji reklamacije",
    "interni": "Interni list reklamacije",
}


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


def _issuer(c: Any) -> Party:
    return issuer_party(c.entity_snapshot or {})


def issuer_party(e: dict[str, Any]) -> Party:
    """Zaglavlje pravnog lica (iz snimka u reklamaciji ili trenutnih podataka – izveštaji)."""
    lines = [e.get("full_name") or "", _place(e),
             _join(f"PIB: {e['pib']}" if e.get("pib") else "", f"MB: {e['maticni_broj']}" if e.get("maticni_broj") else "",
                   sep=" · "),
             _join(f"Tel: {e['phone']}" if e.get("phone") else "", Raw(e.get("email") or ""),
                   Raw(e.get("website") or ""), sep=" · ")]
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
        row = [str(i), it.name, Raw(it.code or ""), Raw(it.serial_number or ""), Raw(_qty(it.quantity))]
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


def _base(inp: DocInput, kind: str, recipient: bool = True) -> dict[str, Any]:
    c = inp.complaint
    return {
        "kind": kind, "title": KINDS[kind].upper(), "subtitle": f"Broj reklamacije: {c.number_display}",
        "issuer": _issuer(c), "store": _store(c), "recipient": _customer(c) if recipient else None,
        "place_date": _join((c.store_snapshot or c.entity_snapshot or {}).get("city", ""), _d(inp.today)),
        "logo": inp.logo, "footer": KINDS[kind],
        "filename": f"{kind}-{c.number_display}.pdf".replace("/", "-").replace(" ", "_"),
    }


def _received_fields(c: Any) -> list[tuple[str, str]]:
    return [("Broj reklamacije", _number(c)), ("Datum i vreme prijema", _dt(c.received_at)),
            ("Način prijema", label(RECEIPT_LABELS, ReceiptMethod, c.receipt_method))]


# ------------------------------------------------------------------------------- šabloni
def receipt_confirmation(inp: DocInput) -> Document:
    c = inp.complaint
    rows = _received_fields(c)
    if c.module == "B2C":
        req = _join(label(REQUEST_LABELS, ConsumerRequest, c.consumer_request), c.consumer_request_note, sep=" – ")
        rows += [("Dokaz o kupovini", c.proof_of_purchase), ("Datum kupovine", _d(c.purchase_date)),
                 ("Vrsta robe", label(CATEGORY_LABELS, GoodsCategory, c.goods_category)),
                 ("Zahtev potrošača", req)]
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
    return Document(**_base(inp, "potvrda_prijema"), blocks=tuple(blocks))


def response(inp: DocInput) -> Document:
    c = inp.complaint
    if not c.decision:
        raise ValidationError("Za odgovor prvo evidentirajte odluku (dugme „Odgovor…“ u reklamaciji).")
    rows = _received_fields(c) + [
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
    if c.module == "B2C" and inp.reply_rule:
        blocks.append(Paragraph(
            f"Molimo vas da se o predlogu izjasnite najkasnije u roku od {inp.reply_rule.days} dana od dana "
            "prijema ovog odgovora. Ako se ne izjasnite u tom roku, smatraće se da niste saglasni sa predlogom. "
            "Rok za rešavanje reklamacije miruje od dana prijema ovog odgovora do dana prijema vašeg izjašnjenja."))
        blocks.append(Paragraph(f"Osnov: {inp.reply_rule.basis}."))
        blocks.append(Heading("Izjašnjenje potrošača"))
        box = "[\u00a0\u00a0\u00a0\u00a0]"  # ReportLab sažima obične razmake
        blocks.append(Paragraph(f"{box} Saglasan/na sam sa predlogom" + "\u00a0" * 12 + f"{box} Nisam saglasan/na sa predlogom"))
        blocks.append(Signatures(("Za trgovca", "Potrošač (datum i potpis)")))
    else:
        blocks.append(Signatures(("Za trgovca", "Primio")))
    return Document(**_base(inp, "odgovor"), blocks=tuple(blocks))


def extension_notice(inp: DocInput) -> Document:
    c = inp.complaint
    if not c.extension_until:
        raise ValidationError("Rok nije produžen. Prvo evidentirajte produženje (dugme „Produži rok…“).")
    rows = _received_fields(c) + [("Novi rok za rešavanje", _d(c.extension_until)),
                                  ("Saglasnost potrošača data", _d(c.extension_consent_at))]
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
        ("Vrsta robe", label(CATEGORY_LABELS, GoodsCategory, c.goods_category)),
        ("Zahtev potrošača", _join(label(REQUEST_LABELS, ConsumerRequest, c.consumer_request), c.consumer_request_note, sep=" – ")),
        ("Dokaz o kupovini", c.proof_of_purchase), ("Datum kupovine", _d(c.purchase_date)),
        ("Broj fakture", Raw(c.invoice_number or "")), ("Broj otpremnice", Raw(c.delivery_note_number or "")),
        ("Potvrda o prijemu izdata", _dt(c.receipt_confirmation_at)),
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
    base["footer"] = "Interni dokument – nije za potrošača"
    return Document(**base, blocks=tuple(blocks))


BUILDERS = {
    "potvrda_prijema": receipt_confirmation, "odgovor": response, "produzenje": extension_notice,
    "dodatna_dokumentacija": documentation_request, "realizacija": resolution_record, "interni": internal_sheet,
}
