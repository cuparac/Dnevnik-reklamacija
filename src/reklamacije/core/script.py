"""Preslovljavanje srpske latinice u ćirilicu (za interfejs i dokumente).

Srpska latinica i ćirilica su jedan-na-jedan, osim što se ne preslovljava ono što nije srpski
tekst: e-mail adrese, internet adrese, reči sa slovima q, w, x, y (strana imena) i oznake od slova
i cifara (P01, X200).
Vrednosti koje se nikad ne preslovljavaju (broj reklamacije, šifra, serijski broj, PIB…)
označavaju se klasom ``Raw``.
"""

from __future__ import annotations

import re

_PAIRS = [("Lj", "Љ"), ("LJ", "Љ"), ("lj", "љ"), ("Nj", "Њ"), ("NJ", "Њ"), ("nj", "њ"),
          ("Dž", "Џ"), ("DŽ", "Џ"), ("dž", "џ")]
_SINGLE = dict(zip("ABVGDĐEŽZIJKLMNOPRSTĆUFHCČŠabvgdđežzijklmnoprstćufhcčš",
                   "АБВГДЂЕЖЗИЈКЛМНОПРСТЋУФХЦЧШабвгдђежзијклмнопрстћуфхцчш", strict=True))
# delovi koji ostaju latinicom: e-mail, URL, reči sa q/w/x/y, oznake od slova i cifara (P01, X200)
_KEEP = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+|(?:https?://|www\.)\S+|\b\w*[qwxyQWXY]\w*\b"
                   r"|\b(?=[A-Za-z0-9-]*\d)(?=[A-Za-z0-9-]*[A-Za-z])[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*\b")


class Raw(str):
    """Tekst koji se nikad ne preslovljava (brojevi dokumenata, šifre, serijski brojevi)."""


def _plain(text: str) -> str:
    for lat, cyr in _PAIRS:
        text = text.replace(lat, cyr)
    return "".join(_SINGLE.get(ch, ch) for ch in text)


def to_cyrillic(text: str, keep: str = "") -> str:
    """``keep`` – tekst koji i unutar rečenice ostaje kakav jeste (broj reklamacije)."""
    if isinstance(text, Raw) or not text:
        return text
    out, pos = [], 0
    pattern = re.compile(rf"(?<!\w){re.escape(keep)}(?!\w)|{_KEEP.pattern}") if keep else _KEEP
    for m in pattern.finditer(text):
        out.append(_plain(text[pos:m.start()]))
        out.append(m.group(0))
        pos = m.end()
    out.append(_plain(text[pos:]))
    return "".join(out)
