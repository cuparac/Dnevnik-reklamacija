"""Prepoznavanje kolona u Excel tabeli za uvoz (ADR-026).

Primarni je sopstveni format programa (primer fajla): kada su zaglavlja ista, uvoz ide odmah.
Fajl iz drugog programa se pregleda: kolone se prepoznaju po zaglavlju (sinonimi) i po sadržaju
(npr. PIB = 9 cifara, e-mail sadrži „@“), a korisnik predlog potvrđuje ili ispravlja (izbor kolone
za svako polje). Fajl se samo čita – bez makroa i formula; zaštita od prevelikih fajlova.
"""

from __future__ import annotations

import io
import unicodedata
import zipfile
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from openpyxl import load_workbook

from reklamacije.core.errors import ValidationError

MAX_FILE = 30 * 1024 * 1024
MAX_UNPACKED = 300 * 1024 * 1024
HEADER_ROWS = 20
PREVIEW_ROWS = 8
SAMPLE_ROWS = 200


def norm(value: object) -> str:
    """mala slova, bez kvačica i viška razmaka: „Šifra  Artikla“ → „sifra artikla“."""
    text = str(value or "").replace("đ", "dj").replace("Đ", "Dj")
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return " ".join(text.casefold().replace(":", " ").split())


def cell_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():  # šifra 1234 sačuvana kao broj 1234.0
        return str(int(value))
    if isinstance(value, Decimal):
        return format(value.normalize(), "f")
    return str(value).strip()


@dataclass(frozen=True)
class FieldSpec:
    """Polje programa u koje se uvozi kolona."""

    key: str
    label: str
    required: bool = False
    synonyms: frozenset[str] = frozenset()
    looks_like: Callable[[str], bool] | None = None  # prepoznavanje po sadržaju kolone


@dataclass
class TableLayout:
    """Gde je tabela i koja kolona je koje polje (``mapping``: ključ polja → indeks kolone ili None)."""

    sheet: str
    sheets: list[str]
    header_row: int                      # 0 = prvi red lista
    headers: list[str]
    preview: list[list[str]]             # nekoliko redova podataka za prikaz korisniku
    mapping: dict[str, int | None]
    own_format: bool = False             # zaglavlja su tačno kao u primeru fajla programa
    guessed_by_content: list[str] = field(default_factory=list)

    def column_label(self, col: int) -> str:
        letter = _letter(col)
        head = self.headers[col] if col < len(self.headers) else ""
        return f"{letter}: {head}" if head else letter

    def missing(self, fields: tuple[FieldSpec, ...]) -> list[FieldSpec]:
        return [f for f in fields if f.required and self.mapping.get(f.key) is None]


def _letter(col: int) -> str:
    out, n = "", col + 1
    while n:
        n, r = divmod(n - 1, 26)
        out = chr(65 + r) + out
    return out


def check_container(data: bytes) -> None:
    if len(data) > MAX_FILE:
        raise ValidationError("Excel fajl je veći od 30 MB.")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if sum(i.file_size for i in z.infolist()) > MAX_UNPACKED:
                raise ValidationError("Excel fajl je prevelik za uvoz.")
    except zipfile.BadZipFile:
        raise ValidationError("Fajl nije Excel radna sveska (.xlsx). Stari format .xls sačuvajte u Excel-u "
                              "kao .xlsx (Datoteka → Sačuvaj kao).") from None


def _open(data: bytes) -> Any:
    check_container(data)
    try:
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        for ws in wb.worksheets:
            ws.reset_dimensions()  # neki programi upišu pogrešnu veličinu lista, pa bi redovi bili izostavljeni
        return wb
    except Exception as exc:  # noqa: BLE001 – oštećen ili nepodržan fajl
        raise ValidationError(f"Excel fajl ne može da se pročita ({type(exc).__name__}).") from None


def _header_match(row: tuple[object, ...], fields: tuple[FieldSpec, ...]) -> dict[str, int | None]:
    names = [norm(v) for v in row]
    used: set[int] = set()
    mapping: dict[str, int | None] = {}
    for f in fields:
        idx = next((i for i, n in enumerate(names) if n in f.synonyms and i not in used), None)
        mapping[f.key] = idx
        if idx is not None:
            used.add(idx)
    return mapping


def _score(mapping: dict[str, int | None], fields: tuple[FieldSpec, ...]) -> tuple[int, int]:
    req = sum(1 for f in fields if f.required and mapping.get(f.key) is not None)
    return req, sum(1 for v in mapping.values() if v is not None)


def detect(data: bytes, fields: tuple[FieldSpec, ...], own_headers: tuple[str, ...],
           sheet: str | None = None) -> TableLayout:
    """Predlog rasporeda: najbolji red zaglavlja (u prvih 20 redova) na izabranom ili najboljem listu."""
    wb = _open(data)
    try:
        sheets = [ws.title for ws in wb.worksheets]
        cands: list[tuple[tuple[int, int], str, int, list[tuple[object, ...]], dict[str, int | None]]] = []
        for ws in wb.worksheets:
            if sheet is not None and ws.title != sheet:
                continue
            rows: list[tuple[object, ...]] = []
            for row in ws.iter_rows(values_only=True):
                rows.append(tuple(row))
                if len(rows) >= HEADER_ROWS + SAMPLE_ROWS:
                    break
            filled = [i for i, r in enumerate(rows) if any(cell_text(v) for v in r)]
            if not filled:
                continue
            empty: dict[str, int | None] = {f.key: None for f in fields}
            sheet_best: tuple[tuple[int, int], int, dict[str, int | None]] = (
                (0, 0), _plain_header(rows, filled), empty)
            for r in filled:
                if r >= HEADER_ROWS:
                    break
                m = _header_match(rows[r], fields)
                if _score(m, fields) > sheet_best[0]:
                    sheet_best = (_score(m, fields), r, m)
            cands.append((sheet_best[0], ws.title, sheet_best[1], rows, sheet_best[2]))
        if not cands:
            raise ValidationError("U Excel fajlu nema podataka." if sheet is None else f"List „{sheet}“ je prazan.")
        best = max(cands, key=lambda c: c[0])  # pri istom rezultatu – prvi list
        _sc, title, h, rows, mapping = best
        headers = [cell_text(v) for v in rows[h]]
        data_rows = [[cell_text(v) for v in r] for r in rows[h + 1:] if any(cell_text(v) for v in r)]
        width = max([len(headers), *(len(r) for r in data_rows[:SAMPLE_ROWS])], default=0)
        headers += [""] * (width - len(headers))
        guessed = _guess_by_content(mapping, fields, data_rows[:SAMPLE_ROWS], width)
        own = [norm(x) for x in own_headers]
        layout = TableLayout(sheet=title, sheets=sheets, header_row=h, headers=headers,
                             preview=[(r + [""] * width)[:width] for r in data_rows[:PREVIEW_ROWS]],
                             mapping=mapping, guessed_by_content=guessed,
                             own_format=[norm(x) for x in headers[:len(own)]] == own)
        return layout
    finally:
        wb.close()


def _plain_header(rows: list[tuple[object, ...]], filled: list[int]) -> int:
    """Bez prepoznatih zaglavlja: prvi red sa bar dve popunjene ćelije, sve tekst (ne brojevi) – preskače
    naslov iznad tabele („Spisak kupaca“)."""
    for r in filled[:HEADER_ROWS]:
        texts = [cell_text(v) for v in rows[r] if cell_text(v)]
        if len(texts) >= 2 and not any(isinstance(v, int | float | Decimal) for v in rows[r] if v is not None):
            return r
    return filled[0]


def _guess_by_content(mapping: dict[str, int | None], fields: tuple[FieldSpec, ...], rows: list[list[str]],
                      width: int) -> list[str]:
    """Polja koja zaglavlje nije prepoznalo, a sadržaj kolone jasno odgovara (≥ 60 % popunjenih ćelija)."""
    guessed = []
    for f in fields:
        if mapping.get(f.key) is not None or f.looks_like is None:
            continue
        used = {v for v in mapping.values() if v is not None}
        for col in range(width):
            if col in used:
                continue
            values = [r[col] for r in rows if col < len(r) and r[col]]
            if len(values) >= 3 and sum(1 for v in values if f.looks_like(v)) >= 0.6 * len(values):
                mapping[f.key] = col
                guessed.append(f.key)
                break
    return guessed


def iter_records(data: bytes, layout: TableLayout) -> Iterator[tuple[int, dict[str, str]]]:
    """Redovi podataka po rasporedu: (broj reda u Excel-u, {ključ polja: tekst})."""
    wb = _open(data)
    try:
        if layout.sheet not in wb.sheetnames:
            raise ValidationError(f"List „{layout.sheet}“ ne postoji u fajlu.")
        ws = wb[layout.sheet]
        cols = {k: v for k, v in layout.mapping.items() if v is not None}
        for line, row in enumerate(ws.iter_rows(values_only=True), start=1):
            if line <= layout.header_row + 1:
                continue
            yield line, {k: cell_text(row[i]) if i < len(row) else "" for k, i in cols.items()}
    finally:
        wb.close()
