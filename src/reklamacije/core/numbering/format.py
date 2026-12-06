"""Formatiranje broja reklamacije.

Šablon podržava: {prefix} {suffix} {broj} {godina}. Primeri:
"{broj}" -> 11, "{broj}/{godina}" -> 11/2026, "{godina}/{broj}" -> 2026/0011,
"{prefix}-{godina}-{broj}" -> LES-2026-0011.
"""

from __future__ import annotations

from reklamacije.core.errors import ValidationError

ALLOWED = ("{prefix}", "{suffix}", "{broj}", "{godina}")


def validate_pattern(pattern: str) -> None:
    if "{broj}" not in pattern:
        raise ValidationError("Format broja mora da sadrži oznaku {broj}.")
    rest = pattern
    for token in ALLOWED:
        rest = rest.replace(token, "")
    if "{" in rest or "}" in rest:
        raise ValidationError("Format broja sadrži nepoznatu oznaku. Dozvoljeno: " + ", ".join(ALLOWED))


def format_number(pattern: str, number: int, year: int, digits: int = 0,
                  prefix: str = "", suffix: str = "") -> str:
    validate_pattern(pattern)
    num = str(number).zfill(digits) if digits > 0 else str(number)
    return (pattern.replace("{prefix}", prefix).replace("{suffix}", suffix)
            .replace("{godina}", str(year)).replace("{broj}", num))
