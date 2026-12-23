"""Uputstva po radnom mestu i spisak izmena programa – fajlovi za meni „Pomoć“ (ADR-043).

Izvor je ``docs/uputstva``; u paketu su u ``reklamacije/assets/uputstva``.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from html import escape
from pathlib import Path

from reklamacije.core.security.permissions import Role

NEWS = "NOVOSTI.md"


@dataclass(frozen=True)
class Manual:
    file: str
    title: str
    roles: frozenset[Role]


MANUALS = (
    Manual("1-PRODAVAC.md", "Prodavac (maloprodaja)", frozenset({Role.OPERATOR})),
    Manual("2-RUKOVODILAC.md", "Rukovodilac, poslovođa i referent",
           frozenset({Role.MANAGER, Role.STORE_MANAGER, Role.COMPLAINTS_OFFICER})),
    Manual("3-KOMERCIJALISTA.md", "Komercijalista (veleprodaja)", frozenset({Role.SALES_REP})),
    Manual("4-MAGACIN-KNJIGOVODSTVO-PREGLED.md", "Magacin, knjigovodstvo i pregled",
           frozenset({Role.SERVICE, Role.ACCOUNTING, Role.READ_ONLY})),
    Manual("5-ADMINISTRATOR.md", "Administrator firme", frozenset({Role.TENANT_ADMIN})),
)


def folder() -> Path:
    frozen = getattr(sys, "_MEIPASS", None)
    if frozen:
        return Path(frozen) / "reklamacije" / "assets" / "uputstva"
    return Path(__file__).resolve().parents[3] / "docs" / "uputstva"


def for_role(role: Role | None) -> Manual:
    """Uputstvo za radno mesto korisnika (nepoznato radno mesto – prodavac)."""
    return next((m for m in MANUALS if role in m.roles), MANUALS[0])


def visible_for(role: Role | None) -> tuple[Manual, ...]:
    """Administrator firme vidi sva uputstva, ostali samo uputstvo za svoje radno mesto."""
    return MANUALS if role is Role.TENANT_ADMIN else (for_role(role),)


def news_html(md: str) -> str:
    """Spisak izmena kao HTML: naslovi „## “, stavke „- “ (nastavak reda je uvučen), pasusi i **podebljano**."""
    out: list[str] = []
    for block in re.split(r"\n(?=- |#)|\n\s*\n", md.strip()):
        text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", escape(" ".join(block.split()), quote=False))
        if not text or text.startswith("# "):
            continue  # naslov fajla već piše na ekranu
        if text.startswith("## "):
            out.append(f"<h3>{text[3:]}</h3>")
        elif text.startswith("- "):
            out.append(f"<li>{text[2:]}</li>")
        else:
            out.append(f"<p>{text}</p>")
    return re.sub(r"((?:<li>.*?</li>\n?)+)", r"<ul>\1</ul>", "\n".join(out))


def news_since(md: str, seen: int | None) -> str:
    """Odeljci „## Izmena N …“ noviji od izmene ``seen`` (bez nje: samo najnoviji), redom kao u fajlu."""
    sections = re.split(r"\n(?=## )", md.strip())
    out = []
    for sec in sections:
        m = re.match(r"## Izmena (\d+)\b", sec)
        if m and (int(m.group(1)) > seen if seen is not None else not out):
            out.append(sec)
    return "\n\n".join(out)
