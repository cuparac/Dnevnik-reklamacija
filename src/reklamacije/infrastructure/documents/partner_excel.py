"""Uvoz poslovnih partnera (B2B kupaca) iz Excel-a (.xlsx) i primer fajla (ADR-026).

Primarni format je primer fajla programa: Naziv, PIB, Matični broj, Adresa, Mesto, Poštanski broj,
Telefon, E-mail. Fajl iz drugog programa (npr. „komitenti“ iz knjigovodstva) se pregleda: kolone se
prepoznaju po zaglavlju i sadržaju, a korisnik predlog potvrđuje ili ispravlja. Pravila uvoza:
* uvoze se samo firme – red mora imati PIB od 9 cifara; red sa 13 cifara (JMBG fizičkog lica) i red
  bez PIB-a se preskaču (podaci o ličnosti se ne prenose bez potrebe);
* „Mesto“ koje je petocifren broj je poštanski broj (16000 → poštanski broj, mesto prazno);
* telefon sačuvan kao broj izgubio je nulu na početku (16215862 → 016215862);
* matični broj sa 7 cifara na isti način dobija nulu na početku (7123456 → 07123456).
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, field

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

from reklamacije.core.errors import ValidationError
from reklamacije.core.services.catalog import MAX_IMPORT_PRODUCTS, PartnerData

from .excel_table import FieldSpec, TableLayout, detect, iter_records

OWN_HEADERS = ("Naziv", "PIB", "Matični broj", "Adresa", "Mesto", "Poštanski broj", "Telefon", "E-mail")


def _digits(text: str) -> str:
    return re.sub(r"\D", "", text)


FIELDS = (
    FieldSpec("name", "Naziv", required=True, synonyms=frozenset({
        "naziv", "naziv firme", "naziv partnera", "partner", "komitent", "naziv komitenta", "kupac", "firma",
        "name"})),
    FieldSpec("pib", "PIB", required=True, synonyms=frozenset({
        "pib", "poreski broj", "poreski identifikacioni broj", "tax id"}),
        looks_like=lambda v: len(_digits(v)) == 9 and len(v) <= 12),
    FieldSpec("maticni_broj", "Matični broj", synonyms=frozenset({"maticni broj", "mb", "mat. broj", "mat broj"})),
    FieldSpec("address", "Adresa", synonyms=frozenset({"adresa", "ulica", "ulica i broj", "address"})),
    FieldSpec("city", "Mesto", synonyms=frozenset({"mesto", "grad", "opstina", "city"})),
    FieldSpec("postal_code", "Poštanski broj", synonyms=frozenset({"postanski broj", "ptt", "posta",
                                                                   "postal code"})),
    FieldSpec("phone", "Telefon", synonyms=frozenset({"telefon", "tel", "tel.", "telefoni", "phone"})),
    FieldSpec("mobile", "Mobilni telefon", synonyms=frozenset({"mob", "mobilni", "mob.", "mobilni telefon"})),
    FieldSpec("email", "E-mail", synonyms=frozenset({"e-mail", "email", "e mail", "mail", "elektronska posta"}),
              looks_like=lambda v: "@" in v and " " not in v.strip()),
)


@dataclass
class ExcelPartners:
    rows: list[PartnerData]
    sheet: str
    warnings: list[str] = field(default_factory=list)
    skipped_jmbg: int = 0
    skipped_no_pib: int = 0
    skipped_bad_pib: int = 0


def _phone(text: str) -> str:
    t = text.strip()
    if t.isdigit() and len(t) in (7, 8, 9) and not t.startswith("0"):
        return "0" + t  # Excel je broj 016… sačuvao kao 16…
    return t


def detect_partners(data: bytes, sheet: str | None = None) -> TableLayout:
    return detect(data, FIELDS, OWN_HEADERS, sheet)


def read_partners(data: bytes, layout: TableLayout | None = None) -> ExcelPartners:
    layout = layout or detect_partners(data)
    missing = [f.label for f in layout.missing(FIELDS)]
    if missing:
        raise ValidationError(f"Nije izabrana kolona: {', '.join(missing)}. Izaberite koja kolona sadrži taj "
                              "podatak ili koristite primer fajla.")
    out = ExcelPartners([], layout.sheet)
    for _line, rec in iter_records(data, layout):
        name = rec.get("name", "")
        if not name:
            continue
        pib = _digits(rec.get("pib", ""))
        if not pib:
            out.skipped_no_pib += 1
            continue
        if len(pib) == 13:
            out.skipped_jmbg += 1
            continue
        if len(pib) != 9:
            out.skipped_bad_pib += 1
            continue
        city, postal = rec.get("city", ""), _digits(rec.get("postal_code", ""))
        if city.isdigit() and len(city) == 5:  # „Mesto“ je zapravo poštanski broj
            postal, city = postal or city, ""
        mb = _digits(rec.get("maticni_broj", ""))
        if len(mb) == 7:
            mb = "0" + mb  # Excel je broj 07123456 sačuvao kao 7123456
        phones = [p for p in (_phone(rec.get("phone", "")), _phone(rec.get("mobile", ""))) if p]
        if len(out.rows) >= MAX_IMPORT_PRODUCTS:
            raise ValidationError(f"U fajlu je više od {MAX_IMPORT_PRODUCTS} partnera.")
        out.rows.append(PartnerData(
            name=name[:200], pib=pib, maticni_broj=mb if len(mb) == 8 else "",
            address=rec.get("address", "")[:200], city=city[:100], postal_code=postal[:10],
            phone=", ".join(phones)[:50], email=rec.get("email", "")[:200]))
    if out.skipped_no_pib:
        out.warnings.append(f"{out.skipped_no_pib} red(ova) bez PIB-a (verovatno fizička lica) – preskočeno.")
    if out.skipped_jmbg:
        out.warnings.append(f"{out.skipped_jmbg} red(ova) sa JMBG-om umesto PIB-a (fizička lica) – "
                            "preskočeno; podaci o ličnosti se ne uvoze.")
    if out.skipped_bad_pib:
        out.warnings.append(f"{out.skipped_bad_pib} red(ova) sa neispravnim PIB-om (nije 9 cifara) – preskočeno.")
    return out


def example_xlsx() -> bytes:
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "Partneri"
    ws.append(list(OWN_HEADERS))
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="1F3A5F")
    ws.append(["Primer prevoz d.o.o.", "100000001", "20000001", "Primer ulica 1", "Beograd", "11000",
               "011/123-456", "kontakt@primer.rs"])
    ws.append(["Primer servis", "100000002", "", "Druga ulica 5", "Niš", "18000", "018/555-111", ""])
    for col, width in zip("ABCDEFGH", (34, 12, 13, 28, 16, 15, 16, 26), strict=True):
        ws.column_dimensions[col].width = width
    info = wb.create_sheet("Uputstvo")
    for line in (
        "Uvoz poslovnih partnera (B2B) u Dnevnik reklamacija",
        "",
        "• Obavezne kolone: Naziv i PIB (9 cifara). Ostale kolone su po želji, redosled nije bitan.",
        "• Prepoznaju se i nazivi kao „Komitent“, „Tel“, „Mob“, „PTT“; „Mesto“ sa petocifrenim brojem je "
        "poštanski broj.",
        "• Redovi bez PIB-a ili sa JMBG-om (fizička lica) se ne uvoze.",
        "• Partner sa istim PIB-om kao postojeći dobija nove podatke za kontakt; prazna ćelija ne briše postojeći "
        "podatak. Ugovoreni rokovi se ne menjaju. Ništa se ne briše.",
    ):
        info.append([line])
    info["A1"].font = Font(bold=True, size=13)
    info.column_dimensions["A"].width = 110
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
