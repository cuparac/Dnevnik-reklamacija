"""Priprema za lokalizaciju: svi tekstovi interfejsa prolaze kroz ``_()``.

Sada je jezik srpski (latinica). Kasnije se ``_`` zamenjuje gettext prevodom, a za ćirilicu
postoji pouzdana preslovljavanja latinice (srpska latinica i ćirilica su jedan-na-jedan).
"""

from __future__ import annotations

from reklamacije.core.script import to_cyrillic  # noqa: F401 – deo javnog interfejsa modula

USE_CYRILLIC = False


def _(text: str) -> str:
    return to_cyrillic(text) if USE_CYRILLIC else text
