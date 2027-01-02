"""Sadržaj dokumenta nezavisan od formata (PDF, Excel, štampa).

Šabloni (``templates.py``) od podataka reklamacije prave ``Document``; prikaz ga samo crta.
Tako se sadržaj testira bez ReportLab-a, a pismo (latinica/ćirilica) menja na jednom mestu.
"""

from __future__ import annotations

from dataclasses import dataclass, field, fields, is_dataclass, replace

from reklamacije.core.script import Raw, to_cyrillic
from reklamacije.core.wire import ADDED


@dataclass(frozen=True)
class Party:
    """Blok sa podacima strane (izdavalac, prodavnica, primalac)."""

    title: str
    lines: tuple[str, ...]


@dataclass(frozen=True)
class Heading:
    text: str


@dataclass(frozen=True)
class Paragraph:
    text: str
    bold: bool = False
    small: bool = field(default=False, metadata=ADDED)   # sitniji slog (npr. obaveštenje o podacima o ličnosti)


@dataclass(frozen=True)
class Fields:
    """Parovi naziv–vrednost; prazne vrednosti se ne prikazuju."""

    rows: tuple[tuple[str, str], ...]

    def visible(self) -> tuple[tuple[str, str], ...]:
        return tuple((k, v) for k, v in self.rows if str(v).strip())


@dataclass(frozen=True)
class Table:
    columns: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]
    widths: tuple[float, ...] = ()        # relativne širine kolona
    right: tuple[int, ...] = ()           # kolone poravnate udesno (brojevi, iznosi)
    totals: tuple[str, ...] | None = None  # red zbira


@dataclass(frozen=True)
class Signatures:
    labels: tuple[str, ...]


Block = Heading | Paragraph | Fields | Table | Signatures


@dataclass(frozen=True)
class Document:
    kind: str                   # potvrda_prijema, odgovor, … , izvestaj, evidencija
    title: str
    subtitle: str = ""
    issuer: Party | None = None  # pravno lice
    store: Party | None = None   # prodavnica (B2C)
    recipient: Party | None = None
    place_date: str = ""
    blocks: tuple[Block, ...] = ()
    footer: str = ""
    logo: bytes | None = field(default=None, repr=False)
    landscape: bool = False
    filename: str = "dokument.pdf"
    page_labels: tuple[str, str, str] = ("Strana", "od", "Izrađeno")  # podnožje, prevodi se sa pismom
    header_note: str = ""                 # napomena ispod zaglavlja (šablon, ADR-025)
    # izgled iz šablona pravnog lica (ADR-025) – podrazumevano = dosadašnji izgled
    accent: str = "#1F3A5F"
    font_size: float = 9.5
    logo_position: str = "levo"           # levo | desno | bez
    logo_height_mm: int = 18


NOT_CONVERTED = ("logo", "kind", "filename", "accent", "logo_position")


def _convert(value: object, keep: str) -> object:
    if isinstance(value, Raw):
        return value
    if isinstance(value, str):
        return to_cyrillic(value, keep)
    if isinstance(value, tuple):
        return tuple(_convert(v, keep) for v in value)
    if is_dataclass(value) and not isinstance(value, type):
        return replace(value, **{f.name: _convert(getattr(value, f.name), keep) for f in fields(value)
                                 if f.name not in NOT_CONVERTED})
    return value


def in_script(doc: Document, script: str, keep: str = "") -> Document:
    """Dokument u izabranom pismu (``latinica`` | ``cirilica``); ``keep`` – broj reklamacije, svuda kako je upisan."""
    if script != "cirilica":
        return doc
    out = _convert(doc, keep)
    assert isinstance(out, Document)
    return out
