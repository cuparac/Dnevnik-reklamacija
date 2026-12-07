"""Šablon izgleda dokumenata po pravnom licu (ADR-025) – uvoz/izvoz kao JSON fajl.

Šablon je samo podatak: boje, veličina slova, položaj logotipa, šta se prikazuje u zaglavlju i
dodatni tekstovi po vrsti dokumenta. Nema izvršavanja koda ni formula; zamene u tekstu su samo
fiksne oznake (``{broj}``, ``{datum_prijema}``, ``{kupac}``, ``{datum}``). Zakonski sadržaj (rokovi,
osnov, izjašnjenje potrošača) šablon NE može da ukloni – može samo da doda tekst i promeni naslov.
Format je opisan u ``docs/documents/SABLON-DOKUMENATA.md``.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from reklamacije.core.errors import ValidationError

FORMAT = "dnevnik-reklamacija-sablon"
VERSION = 1
MAX_BYTES = 64 * 1024
MAX_TEXT = 1500
LOGO_POSITIONS = ("levo", "desno", "bez")
DOC_KINDS = ("potvrda_prijema", "odgovor", "produzenje", "dodatna_dokumentacija", "realizacija", "interni")
PLACEHOLDERS = ("{broj}", "{datum_prijema}", "{kupac}", "{datum}")
_HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")


@dataclass(frozen=True)
class KindTexts:
    title: str = ""     # zamenjuje naslov dokumenta (prazno = podrazumevani)
    intro: str = ""     # pasus na početku sadržaja
    closing: str = ""   # pasus pre potpisa


@dataclass(frozen=True)
class DocumentStyle:
    name: str = ""
    color: str = "#1F3A5F"
    font_size: float = 9.5
    logo_position: str = "levo"
    logo_height_mm: int = 18
    show_ids: bool = True        # PIB i matični broj u zaglavlju
    show_contact: bool = True    # telefon, e-mail, sajt u zaglavlju
    header_note: str = ""
    footer_text: str = ""
    texts: dict[str, KindTexts] = field(default_factory=dict)

    def for_kind(self, kind: str) -> KindTexts:
        return self.texts.get(kind, KindTexts())

    @property
    def is_default(self) -> bool:
        return self == DocumentStyle()


DEFAULT_STYLE = DocumentStyle()


def fill(text: str, values: dict[str, str]) -> str:
    """Zamena fiksnih oznaka; sve ostalo ostaje doslovno (nema ``str.format`` – bez izvršavanja)."""
    for key in PLACEHOLDERS:
        text = text.replace(key, values.get(key, ""))
    return text


# --------------------------------------------------------------------------- JSON
def _err(msg: str) -> ValidationError:
    return ValidationError(f"Šablon nije ispravan: {msg}")


def _obj(value: Any, where: str, allowed: set[str]) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise _err(f"„{where}“ mora biti objekat {{…}}.")
    unknown = sorted(set(value) - allowed)
    if unknown:
        raise _err(f"nepoznato polje „{unknown[0]}“ u „{where}“ (dozvoljeno: {', '.join(sorted(allowed))}).")
    return value


def _str(d: dict[str, Any], key: str, where: str, limit: int = MAX_TEXT) -> str:
    v = d.get(key, "")
    if not isinstance(v, str):
        raise _err(f"„{where}.{key}“ mora biti tekst.")
    if len(v) > limit:
        raise _err(f"„{where}.{key}“ može imati najviše {limit} znakova.")
    if any(ord(ch) < 32 and ch not in "\n\t" for ch in v):
        raise _err(f"„{where}.{key}“ sadrži nedozvoljene kontrolne znakove.")
    return v.strip()


def _bool(d: dict[str, Any], key: str, where: str, default: bool) -> bool:
    v = d.get(key, default)
    if not isinstance(v, bool):
        raise _err(f"„{where}.{key}“ mora biti true ili false.")
    return v


def _num(d: dict[str, Any], key: str, where: str, default: float, lo: float, hi: float) -> float:
    v = d.get(key, default)
    if isinstance(v, bool) or not isinstance(v, int | float) or not lo <= v <= hi:
        raise _err(f"„{where}.{key}“ mora biti broj od {lo:g} do {hi:g}.")
    return float(v)


def parse_style(text: str | bytes) -> DocumentStyle:
    """Strogo čitanje šablona – svaka greška daje poruku sa nazivom polja."""
    raw = text.encode() if isinstance(text, str) else text
    if len(raw) > MAX_BYTES:
        raise _err("fajl je veći od 64 KB.")
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise _err(f"fajl nije ispravan JSON ({exc.__class__.__name__}).") from None
    top = _obj(data, "šablon", {"format", "verzija", "naziv", "opis", "boja", "velicina_slova", "logo",
                                "zaglavlje", "podnozje", "dokumenti"})
    if top.get("format") != FORMAT:
        raise _err(f"polje „format“ mora biti „{FORMAT}“.")
    if top.get("verzija") != VERSION:
        raise _err(f"podržana je verzija {VERSION} (u fajlu: {top.get('verzija')!r}).")
    _str(top, "opis", "šablon", 2000)  # samo za ljude – ne koristi se
    color = top.get("boja", DEFAULT_STYLE.color)
    if not isinstance(color, str) or not _HEX.match(color):
        raise _err("„boja“ mora biti u obliku #RRGGBB (npr. #1F3A5F).")
    logo = _obj(top.get("logo", {}), "logo", {"polozaj", "visina_mm"})
    pos = logo.get("polozaj", "levo")
    if pos not in LOGO_POSITIONS:
        raise _err(f"„logo.polozaj“ mora biti jedno od: {', '.join(LOGO_POSITIONS)}.")
    head = _obj(top.get("zaglavlje", {}), "zaglavlje", {"prikazi_pib_mb", "prikazi_kontakt", "napomena"})
    docs = _obj(top.get("dokumenti", {}), "dokumenti", set(DOC_KINDS))
    texts: dict[str, KindTexts] = {}
    for kind, value in docs.items():
        d = _obj(value, f"dokumenti.{kind}", {"naslov", "uvod", "zakljucak"})
        kt = KindTexts(_str(d, "naslov", f"dokumenti.{kind}", 120), _str(d, "uvod", f"dokumenti.{kind}"),
                       _str(d, "zakljucak", f"dokumenti.{kind}"))
        if kt != KindTexts():
            texts[kind] = kt
    footer = top.get("podnozje", "")
    if not isinstance(footer, str) or len(footer) > 200:
        raise _err("„podnozje“ mora biti tekst do 200 znakova.")
    return DocumentStyle(
        name=_str(top, "naziv", "šablon", 120), color=color.upper(),
        font_size=_num(top, "velicina_slova", "šablon", DEFAULT_STYLE.font_size, 8, 12),
        logo_position=pos, logo_height_mm=int(_num(logo, "visina_mm", "logo", 18, 10, 35)),
        show_ids=_bool(head, "prikazi_pib_mb", "zaglavlje", True),
        show_contact=_bool(head, "prikazi_kontakt", "zaglavlje", True),
        header_note=_str(head, "napomena", "zaglavlje", 300), footer_text=footer.strip(), texts=texts)


def style_to_json(style: DocumentStyle, *, all_kinds: bool = False) -> str:
    """JSON šablona; ``all_kinds`` = i prazni tekstovi za sve vrste (za primer koji se popunjava)."""
    kinds = DOC_KINDS if all_kinds else tuple(k for k in DOC_KINDS if k in style.texts)
    data = {
        "format": FORMAT, "verzija": VERSION, "naziv": style.name, "boja": style.color,
        "velicina_slova": style.font_size,
        "logo": {"polozaj": style.logo_position, "visina_mm": style.logo_height_mm},
        "zaglavlje": {"prikazi_pib_mb": style.show_ids, "prikazi_kontakt": style.show_contact,
                      "napomena": style.header_note},
        "podnozje": style.footer_text,
        "dokumenti": {k: {"naslov": style.for_kind(k).title, "uvod": style.for_kind(k).intro,
                          "zakljucak": style.for_kind(k).closing} for k in kinds},
    }
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def stored_style(value: str | None) -> DocumentStyle:
    """Šablon sačuvan uz pravno lice (prazno = podrazumevani). Sačuvan je proveren pri uvozu."""
    if not value:
        return DEFAULT_STYLE
    try:
        return parse_style(value)
    except ValidationError:
        return DEFAULT_STYLE


EXAMPLE = DocumentStyle(
    name="Primer – zeleni šablon", color="#14532D", font_size=10, logo_position="desno", logo_height_mm=20,
    header_note="Radno vreme službe za reklamacije: radnim danima 8–16 h",
    footer_text="Hvala što kupujete kod nas",
    texts={"potvrda_prijema": KindTexts(
        intro="Poštovani {kupac}, potvrđujemo da smo {datum_prijema} primili vašu reklamaciju broj {broj}.",
        closing="Za sva pitanja pozovite nas ili pišite na adresu iz zaglavlja."),
        "odgovor": KindTexts(closing="Srdačan pozdrav,")},
)
