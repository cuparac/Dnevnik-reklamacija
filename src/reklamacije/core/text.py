"""Ređanje naziva kako ih čovek čita: „Prodavnica 2“ pre „Prodavnica 10“."""

from __future__ import annotations

import re

_PARTS = re.compile(r"(\d+)")


def natural_key(text: str) -> tuple[tuple[int, int, str], ...]:
    """Ključ za ``sorted``: brojevi u nazivu se porede kao brojevi, ostalo bez obzira na velika i mala slova."""
    return tuple((0, int(p), p) if p.isdigit() else (1, 0, p)
                 for p in _PARTS.split(text.casefold().strip()) if p)
