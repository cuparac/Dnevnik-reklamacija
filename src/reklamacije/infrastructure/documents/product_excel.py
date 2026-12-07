"""Uvoz šifara i naziva artikala iz Excel-a (.xlsx) i primer fajla za uvoz (ADR-025).

Kolone se prepoznaju po zaglavlju (u prvih 20 redova, bilo koji redosled):
  Šifra (sifra, šifra artikla, kod, code, ident…), Naziv (naziv artikla, artikal, opis, name…),
  opciono Vrsta robe / Kategorija (ostalo, tehnička roba, nameštaj, usluga).
Fajl se samo čita (bez makroa i formula – uzimaju se sačuvane vrednosti). Zaštita od „XML bombi“:
ograničenje veličine fajla i raspakovanog sadržaja; Python-ov expat ima i ugrađenu zaštitu.
"""

from __future__ import annotations

import io
import unicodedata
import zipfile
from dataclasses import dataclass, field
from decimal import Decimal

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill

from reklamacije.core.complaints.enums import GoodsCategory
from reklamacije.core.complaints.labels import CATEGORY_LABELS
from reklamacije.core.errors import ValidationError
from reklamacije.core.services.catalog import MAX_IMPORT_PRODUCTS, ProductRow

MAX_FILE = 30 * 1024 * 1024
MAX_UNPACKED = 300 * 1024 * 1024
HEADER_ROWS = 20

CODE_NAMES = {"sifra", "sifra artikla", "sifra robe", "sifra proizvoda", "kod", "kod artikla", "code", "ident",
              "id artikla", "kataloski broj", "kat. broj", "barkod", "bar kod", "ean", "sku"}
NAME_NAMES = {"naziv", "naziv artikla", "naziv robe", "naziv proizvoda", "artikal", "proizvod", "roba", "opis",
              "name", "naziv/opis"}
CATEGORY_NAMES = {"vrsta robe", "vrsta", "kategorija", "grupa", "category"}


def _norm(value: object) -> str:
    """mala slova, bez kvačica i viška razmaka: „Šifra  Artikla“ → „sifra artikla“."""
    text = str(value or "").replace("đ", "dj").replace("Đ", "Dj")
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return " ".join(text.casefold().replace(":", " ").split())


CATEGORY_WORDS: dict[str, str] = {_norm(v): k.value for k, v in CATEGORY_LABELS.items()}
CATEGORY_WORDS |= {_norm(k.value.replace("_", " ")): k.value for k in GoodsCategory}
CATEGORY_WORDS |= {"tehnicka": GoodsCategory.TEHNICKA_ROBA.value, "namestaj": GoodsCategory.NAMESTAJ.value,
                   "ostala": GoodsCategory.OSTALO.value}


@dataclass
class ExcelProducts:
    rows: list[ProductRow]
    sheet: str
    warnings: list[str] = field(default_factory=list)


def _cell_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():  # šifra 1234 sačuvana kao broj 1234.0
        return str(int(value))
    if isinstance(value, Decimal):
        return format(value.normalize(), "f")
    return str(value).strip()


def _check_container(data: bytes) -> None:
    if len(data) > MAX_FILE:
        raise ValidationError("Excel fajl je veći od 30 MB.")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if sum(i.file_size for i in z.infolist()) > MAX_UNPACKED:
                raise ValidationError("Excel fajl je prevelik za uvoz.")
    except zipfile.BadZipFile:
        raise ValidationError("Fajl nije Excel radna sveska (.xlsx). Stari format .xls sačuvajte u Excel-u "
                              "kao .xlsx (Datoteka → Sačuvaj kao).") from None


def _find_header(ws_rows: list[tuple[object, ...]]) -> tuple[int, int | None, int, int | None] | None:
    for r, row in enumerate(ws_rows):
        names = [_norm(v) for v in row]
        name_col = next((i for i, n in enumerate(names) if n in NAME_NAMES), None)
        if name_col is None:
            continue
        code_col = next((i for i, n in enumerate(names) if n in CODE_NAMES), None)
        cat_col = next((i for i, n in enumerate(names) if n in CATEGORY_NAMES), None)
        return r, code_col, name_col, cat_col
    return None


def read_products(data: bytes) -> ExcelProducts:
    """Čita artikle iz prvog lista koji ima kolonu „Naziv“. Prazni redovi se preskaču."""
    _check_container(data)
    try:
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as exc:  # noqa: BLE001 – oštećen ili nepodržan fajl
        raise ValidationError(f"Excel fajl ne može da se pročita ({type(exc).__name__}).") from None
    try:
        for ws in wb.worksheets:
            it = ws.iter_rows(values_only=True)
            head: list[tuple[object, ...]] = []
            for row in it:
                head.append(tuple(row))
                if len(head) >= HEADER_ROWS:
                    break
            found = _find_header(head)
            if found is None:
                continue
            h, code_col, name_col, cat_col = found
            out = ExcelProducts([], ws.title)
            unknown_cat = 0

            def take(row: tuple[object, ...], line: int) -> None:
                nonlocal unknown_cat
                cell = lambda col: _cell_text(row[col]) if col is not None and col < len(row) else ""  # noqa: E731
                name, code = cell(name_col), cell(code_col)
                if not name and not code:
                    return
                if not name:
                    out.warnings.append(f"Red {line}: šifra „{code[:30]}“ nema naziv – preskočeno.")
                    return
                category = GoodsCategory.OSTALO.value
                raw_cat = cell(cat_col)
                if raw_cat:
                    known = CATEGORY_WORDS.get(_norm(raw_cat))
                    if known is None:
                        unknown_cat += 1
                    else:
                        category = known
                if len(out.rows) >= MAX_IMPORT_PRODUCTS:
                    raise ValidationError(f"U fajlu je više od {MAX_IMPORT_PRODUCTS} artikala.")
                out.rows.append(ProductRow(name=name[:200], code=code[:60], category=category))

            for i, row in enumerate(head[h + 1:], start=h + 2):
                take(row, i)
            for i, row in enumerate(it, start=len(head) + 1):
                take(tuple(row), i)
            if code_col is None:
                out.warnings.insert(0, "Kolona „Šifra“ nije pronađena – artikli se uvoze samo sa nazivom.")
            if unknown_cat:
                out.warnings.append(f"Nepoznata vrsta robe u {unknown_cat} red(ova) – upisano „Ostala roba“.")
            return out
    finally:
        wb.close()
    raise ValidationError("U fajlu nije pronađena kolona „Naziv“. Prvi red tabele treba da ima zaglavlja "
                          "„Šifra“ i „Naziv“ (pogledajte primer fajla).")


def example_xlsx() -> bytes:
    """Primer fajla za uvoz – firma ga popuni ili po njemu izveze podatke iz svog programa."""
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "Artikli"
    ws.append(["Šifra", "Naziv", "Vrsta robe"])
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
        "• Vrsta robe: Ostala roba, Tehnička roba, Nameštaj ili Usluga (prazno = Ostala roba).",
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
