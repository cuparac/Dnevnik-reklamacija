"""Uvoz šifara i naziva artikala iz Excel-a (.xlsx) i primer fajla za uvoz (ADR-025, ADR-026).

Primarni format je primer fajla programa (Šifra, Naziv, Vrsta robe). Fajl iz drugog programa se
pregleda (``excel_table.detect``): kolone se prepoznaju po zaglavlju u prvih 20 redova (sinonimi,
bilo koji redosled), a korisnik predlog potvrđuje ili ispravlja pre uvoza.
"""

from __future__ import annotations

import io
from dataclasses import dataclass, field

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

from reklamacije.core.complaints import lists
from reklamacije.core.complaints.enums import GoodsCategory
from reklamacije.core.complaints.labels import CATEGORY_LABELS
from reklamacije.core.errors import ValidationError
from reklamacije.core.services.catalog import MAX_IMPORT_PRODUCTS, ProductRow

from .excel_table import FieldSpec, TableLayout, detect, iter_records, norm

OWN_HEADERS = ("Šifra", "Naziv", "Vrsta robe")
KEPT = "Nov artikal dobija „Ostala roba“, a postojećem se vrsta ne menja."
FIELDS = (
    FieldSpec("code", "Šifra", synonyms=frozenset({
        "sifra", "sifra artikla", "sifra robe", "sifra proizvoda", "kod", "kod artikla", "code", "ident",
        "id artikla", "kataloski broj", "kat. broj", "barkod", "bar kod", "ean", "sku"})),
    FieldSpec("name", "Naziv", required=True, synonyms=frozenset({
        "naziv", "naziv artikla", "naziv robe", "naziv proizvoda", "artikal", "proizvod", "roba", "opis", "name",
        "naziv/opis"})),
    FieldSpec("category", "Vrsta robe", synonyms=frozenset({"vrsta robe", "vrsta", "kategorija", "grupa", "category"})),
)

CATEGORY_WORDS: dict[str, str] = {norm(v): k.value for k, v in CATEGORY_LABELS.items()}
CATEGORY_WORDS |= {norm(k.value.replace("_", " ")): k.value for k in GoodsCategory}
CATEGORY_WORDS |= {"tehnicka": GoodsCategory.TEHNICKA_ROBA.value, "namestaj": GoodsCategory.NAMESTAJ.value,
                   "ostala": GoodsCategory.OSTALO.value, "akumulatori": GoodsCategory.AKUMULATOR.value,
                   "moto guma": GoodsCategory.GUMA_MOTO.value, "moto gume": GoodsCategory.GUMA_MOTO.value,
                   "guma za bicikl": GoodsCategory.GUMA_BICIKL.value,
                   "gume za bicikl": GoodsCategory.GUMA_BICIKL.value,
                   "guma za viljuskar": GoodsCategory.GUMA_VILJUSKAR.value,
                   "gume za viljuskar": GoodsCategory.GUMA_VILJUSKAR.value}
for _word, _cat in (("putnick", GoodsCategory.GUMA_PUTNICKA), ("poluteretn", GoodsCategory.GUMA_POLUTERETNA),
                    ("teretn", GoodsCategory.GUMA_TERETNA), ("traktorsk", GoodsCategory.GUMA_TRAKTORSKA),
                    ("unutrasnj", GoodsCategory.GUMA_UNUTRASNJA),
                    ("viljuskarsk", GoodsCategory.GUMA_VILJUSKAR)):
    CATEGORY_WORDS |= {f"{_word}a guma": _cat.value, f"{_word}e gume": _cat.value}


@dataclass
class ExcelProducts:
    rows: list[ProductRow]
    sheet: str
    warnings: list[str] = field(default_factory=list)


def detect_products(data: bytes, sheet: str | None = None) -> TableLayout:
    return detect(data, FIELDS, OWN_HEADERS, sheet)


def read_products(data: bytes, layout: TableLayout | None = None,
                  categories: lists.Items | None = None) -> ExcelProducts:
    """Čita artikle po rasporedu kolona (bez rasporeda – po predlogu programa). Prazni redovi se preskaču.
    ``categories``: vrste robe po delatnostima firme (ADR-041); bez njih – sve koje program poznaje."""
    layout = layout or detect_products(data)
    if layout.mapping.get("name") is None:
        raise ValidationError("U fajlu nije pronađena kolona „Naziv“. Izaberite koja kolona sadrži naziv "
                              "artikla ili koristite primer fajla.")
    out = ExcelProducts([], layout.sheet)
    unknown_cat = numeric_cat = 0
    every = dict(lists.current().categories)  # ono što (i server) prihvata – ADR-040
    allowed = every if categories is None else dict(categories)
    names = {norm(label): value for value, label in every.items()}
    off: dict[str, int] = {}  # delatnost koja nije uključena → broj redova
    for line, rec in iter_records(data, layout):
        name, code, raw_cat = rec.get("name", ""), rec.get("code", ""), rec.get("category", "")
        if not name and not code:
            continue
        if not name:
            out.warnings.append(f"Red {line}: šifra „{code[:30]}“ nema naziv – preskočeno.")
            continue
        category = ""  # nije poznata – postojećem artiklu ostaje njegova, nov dobija „Ostala roba“
        if raw_cat.isdigit():  # šifra grupe iz knjigovodstvenog programa (855, 999…), ne vrsta robe
            numeric_cat += 1
        elif raw_cat:
            known = names.get(norm(raw_cat)) or CATEGORY_WORDS.get(norm(raw_cat))
            if known in every and known not in allowed:
                activity = lists.activity_of(known)
                off[activity] = off.get(activity, 0) + 1
            elif known not in allowed:
                unknown_cat += 1
            else:
                category = known
        if len(out.rows) >= MAX_IMPORT_PRODUCTS:
            raise ValidationError(f"U fajlu je više od {MAX_IMPORT_PRODUCTS} artikala.")
        out.rows.append(ProductRow(name=name[:200], code=code[:60], category=category))
    if layout.mapping.get("code") is None:
        out.warnings.insert(0, "Kolona „Šifra“ nije izabrana – artikli se uvoze samo sa nazivom.")
    if numeric_cat:
        out.warnings.append(f"Kolona vrste robe sadrži brojeve (šifre grupa) u {numeric_cat} red(ova) – "
                            f"zanemareno. {KEPT}")
    for activity, n in off.items():
        out.warnings.append(f"Vrsta robe iz delatnosti „{activity}“ u {n} red(ova) – zanemareno. {KEPT} Ako želite "
                            "te vrste, prvo uključite delatnost: Organizacija → Izmeni…")
    if unknown_cat:
        out.warnings.append(f"Nepoznata vrsta robe u {unknown_cat} red(ova) – zanemareno. {KEPT}")
    return out


def example_xlsx(categories: lists.Items | None = None) -> bytes:
    """Primer fajla za uvoz – firma ga popuni ili po njemu izveze podatke iz svog programa."""
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "Artikli"
    ws.append(list(OWN_HEADERS))
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="1F3A5F")
    ws.append(["10025", "Frižider kombinovani 300 l", "Tehnička roba"])
    ws.append(["20311", "Ugaona garnitura Sofija", "Nameštaj"])
    ws.append(["30007", "Tiganj 28 cm", "Ostala roba"])
    ws.append(["", "Montaža klima uređaja", "Usluga"])
    ws.column_dimensions["A"].width = 14
    ws.column_dimensions["B"].width = 42
    ws.column_dimensions["C"].width = 16
    info = wb.create_sheet("Uputstvo")
    for line in (
        "Uvoz artikala u Dnevnik reklamacija",
        "",
        "• Prvi red lista „Artikli“ su zaglavlja: Šifra, Naziv i (po želji) Vrsta robe.",
        "• Redosled kolona nije bitan; prepoznaju se i nazivi kao „Šifra artikla“, „Kod“, „Naziv artikla“.",
        "• Vrsta robe (prazno: nov artikal je Ostala roba, a postojećem se ne menja): "
        + ", ".join(label for _, label in categories or lists.current().categories) + ".",
        "• Artikal koji već postoji (ista šifra) dobija novi naziv; ništa se ne briše.",
        "• Artikal bez šifre prepoznaje se po nazivu.",
        "• Fajl mora biti .xlsx (stari .xls sačuvajte kao .xlsx).",
    ):
        info.append([line])
    info["A1"].font = Font(bold=True, size=13)
    info.column_dimensions["A"].width = 100
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
