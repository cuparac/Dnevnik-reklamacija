"""Serijski brojevi artikla: više komada istog artikla, svaki sa svojim brojem (jedan po redu).

Čuvaju se u jednom polju artikla, odvojeni novim redom; prikazuju se odvojeni zarezom.
"""

from __future__ import annotations

import re
from decimal import Decimal

from reklamacije.core.errors import ValidationError

MAX_ONE = 100
MAX_TOTAL = 2000
_SPLIT = re.compile(r"[\n\r,;]+")


def split_serials(text: str | None) -> list[str]:
    """„A1, A2\\nA3“ → [A1, A2, A3]. Razmak NE razdvaja (npr. „DOT 2322“ je jedan broj)."""
    return [s.strip() for s in _SPLIT.split(text or "") if s.strip()]


def normalize_serials(text: str | None, quantity: Decimal) -> str:
    """Provera i oblik za čuvanje; serijskih brojeva ne sme biti više nego komada.

    Isti broj sme da se ponovi (npr. ista DOT oznaka na više guma iz iste serije).
    """
    serials = split_serials(text)
    for s in serials:
        if len(s) > MAX_ONE:
            raise ValidationError(f"Serijski broj „{s[:30]}…“ je duži od {MAX_ONE} znakova.")
    if quantity == quantity.to_integral_value() and len(serials) > quantity:
        raise ValidationError(f"Uneto je {len(serials)} serijskih brojeva, a količina je {quantity.normalize():f} – "
                              "povećajte količinu ili uklonite višak.")
    out = "\n".join(serials)
    if len(out) > MAX_TOTAL:
        raise ValidationError(f"Serijski brojevi jednog artikla mogu imati ukupno najviše {MAX_TOTAL} znakova.")
    return out


def display_serials(stored: str | None) -> str:
    return ", ".join(split_serials(stored))
