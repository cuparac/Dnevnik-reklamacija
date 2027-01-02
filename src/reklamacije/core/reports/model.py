"""Tabelarni izveštaj: vrednosti ostaju tipizovane (broj, datum) za Excel, a tekst se pravi za PDF."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date, datetime
from decimal import Decimal

from reklamacije.core.documents.model import Document, Heading, Paragraph, Party, Table, in_script
from reklamacije.core.script import Raw, to_cyrillic

KIND_TEXT, KIND_INT, KIND_DEC, KIND_DATE, KIND_PCT = "text", "int", "dec", "date", "pct"
# Kolone koje se ne preslovljavaju. Po nazivu, jer se ``Raw`` gubi kada izveštaj putuje između programa i servera (ADR-088)
AS_TYPED = {"Broj", "Šifra", "Artikal", "Roba"}
Cell = str | int | float | Decimal | date | None


@dataclass(frozen=True)
class Column:
    title: str
    kind: str = KIND_TEXT  # text | int | dec (jedna decimala) | date | pct (udeo 0–100)
    width: float = 1.0


@dataclass(frozen=True)
class Report:
    kind: str
    title: str
    subtitle: str                      # period i opseg
    columns: tuple[Column, ...]
    rows: tuple[tuple[Cell, ...], ...]
    totals: tuple[Cell, ...] | None = None
    notes: tuple[str, ...] = ()
    landscape: bool = False
    filename: str = "izvestaj"
    summary: tuple[tuple[str, str], ...] = field(default=())  # kratki pregled iznad tabele


PDF_CELL_MAX = 200  # duži opis se u PDF tabeli skraćuje (red mora stati na stranu); Excel sadrži ceo tekst


def short_text(text: str, limit: int = PDF_CELL_MAX) -> str:
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def cell_text(value: Cell, kind: str) -> str:
    if value is None or value == "":
        return ""
    if kind == KIND_DATE and isinstance(value, (date, datetime)):
        return value.strftime("%d.%m.%Y")
    if kind == KIND_DEC and isinstance(value, (int, float, Decimal)):
        return f"{float(value):.1f}".replace(".", ",")
    if kind == KIND_PCT and isinstance(value, (int, float, Decimal)):
        return f"{float(value):.1f} %".replace(".", ",")
    return str(value)


def to_document(report: Report, issuer: Party | None, *, logo: bytes | None, script: str,
                place_date: str) -> Document:
    cols = report.columns
    right = tuple(i for i, c in enumerate(cols) if c.kind in (KIND_INT, KIND_DEC, KIND_PCT))
    table = Table(
        columns=tuple(c.title for c in cols),
        rows=tuple(tuple((Raw if c.title in AS_TYPED else str)(short_text(cell_text(v, c.kind)))
                         for v, c in zip(row, cols, strict=True)) for row in report.rows),
        widths=tuple(c.width for c in cols), right=right,
        totals=(tuple(cell_text(v, c.kind) for v, c in zip(report.totals, cols, strict=True))
                if report.totals else None))
    blocks: list[Heading | Paragraph | Table] = []
    if report.summary:
        blocks.append(Paragraph(" · ".join(f"{k}: {v}" for k, v in report.summary)))
    blocks.append(table)
    blocks += [Paragraph(n) for n in report.notes]
    doc = Document(kind="izvestaj", title=report.title, subtitle=report.subtitle, issuer=issuer,
                   place_date=place_date, blocks=tuple(blocks), logo=logo, landscape=report.landscape,
                   filename=report.filename + ".pdf")
    return in_script(doc, script)


def in_script_report(report: Report, script: str) -> Report:
    """Izveštaj u pismu pravnog lica (za Excel; PDF prevodi ``to_document``)."""
    if script != "cirilica":
        return report

    def tr(v: Cell) -> Cell:
        return to_cyrillic(v) if isinstance(v, str) else v

    return replace(
        report, title=to_cyrillic(report.title), subtitle=to_cyrillic(report.subtitle),
        columns=tuple(replace(c, title=to_cyrillic(c.title)) for c in report.columns),
        rows=tuple(tuple(v if c.title in AS_TYPED else tr(v) for v, c in zip(row, report.columns, strict=True))
                   for row in report.rows),
        totals=tuple(tr(v) for v in report.totals) if report.totals else None,
        notes=tuple(to_cyrillic(n) for n in report.notes),
        summary=tuple((to_cyrillic(k), to_cyrillic(v)) for k, v in report.summary))
