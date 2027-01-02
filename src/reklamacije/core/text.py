"""Tekst kako ga čovek čita i piše: ređanje naziva („Prodavnica 2“ pre „Prodavnica 10“) i upisani brojevi."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation

from reklamacije.core.errors import ValidationError

_PARTS = re.compile(r"(\d+)")
_THOUSANDS = re.compile(r"[1-9]\d{0,2}(\.\d{3})+")


def like_escape(text: str) -> str:
    """Znakovi % i _ u unetom tekstu se traže doslovno (uz ``escape="\\\\"``)."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def contains(text: str) -> str:
    return f"%{like_escape(text.strip())}%"


def local_time(d: datetime) -> datetime:
    """Sistemsko vreme (istorija, potvrda o prijemu) čuva se u UTC, a SQLite ga vraća bez zone."""
    return (d.replace(tzinfo=UTC) if d.tzinfo is None else d).astimezone()


def natural_key(text: str) -> tuple[tuple[int, int, str], ...]:
    """Ključ za ``sorted``: brojevi u nazivu se porede kao brojevi, ostalo bez obzira na velika i mala slova."""
    return tuple((0, int(p), p) if p.isdigit() else (1, 0, p)
                 for p in _PARTS.split(text.casefold().strip()) if p)


def parse_number(text: str, field: str, *, price: bool = False) -> Decimal | None:
    """1.234,50 ili 1234,5 ili 1234.5; prazno – ``None``. ``price``: i 12.500 je dvanaest hiljada i petsto (cena ima
    najviše dve decimale), a količina 1.500 ostaje jedan i po."""
    t = text.strip().replace(" ", "").replace("RSD", "")
    if not t:
        return None
    if "," in t or (price and _THOUSANDS.fullmatch(t)):
        t = t.replace(".", "").replace(",", ".")
    try:
        value = Decimal(t)
    except InvalidOperation:
        raise ValidationError(f"{field}: neispravan broj.") from None
    if not value.is_finite():
        raise ValidationError(f"{field}: neispravan broj.")
    return value
