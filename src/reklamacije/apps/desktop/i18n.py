"""Priprema za lokalizaciju: svi tekstovi interfejsa prolaze kroz ``_()``.

Sada je jezik srpski (latinica). Kasnije se ``_`` zamenjuje gettext prevodom, a za ćirilicu
postoji pouzdana preslovljavanja latinice (srpska latinica i ćirilica su jedan-na-jedan).
"""

from __future__ import annotations

_PAIRS = [("Lj", "Љ"), ("LJ", "Љ"), ("lj", "љ"), ("Nj", "Њ"), ("NJ", "Њ"), ("nj", "њ"),
          ("Dž", "Џ"), ("DŽ", "Џ"), ("dž", "џ")]
_SINGLE = dict(zip("ABVGDĐEŽZIJKLMNOPRSTĆUFHCČŠabvgdđežzijklmnoprstćufhcčš",
                   "АБВГДЂЕЖЗИЈКЛМНОПРСТЋУФХЦЧШабвгдђежзијклмнопрстћуфхцчш", strict=True))

USE_CYRILLIC = False


def to_cyrillic(text: str) -> str:
    for lat, cyr in _PAIRS:
        text = text.replace(lat, cyr)
    return "".join(_SINGLE.get(ch, ch) for ch in text)


def _(text: str) -> str:
    return to_cyrillic(text) if USE_CYRILLIC else text
