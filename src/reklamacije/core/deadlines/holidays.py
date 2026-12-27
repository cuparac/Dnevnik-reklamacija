"""Neradni praznici u Republici Srbiji (ADR-058).

Izvor: Zakon o državnim i drugim praznicima u Republici Srbiji („Sl. glasnik RS“, br. 43/2001, 101/2007 i 92/2011),
čl. 1–3a. Dan pobede (9. maj) praznuje se radno (čl. 3), kao i praznici iz čl. 5; praznici iz čl. 4 važe samo za pripadnike
pojedinih veroispovesti. Zato ih ovde nema.
"""

from __future__ import annotations

from datetime import date, timedelta


def orthodox_easter(year: int) -> date:
    """Vaskrs po julijanskom kalendaru, preveden u gregorijanski (razlika od 13 dana važi od 1900. do 2099)."""
    if not 1900 <= year <= 2099:
        raise ValueError("Vaskrs se računa samo za godine od 1900. do 2099.")
    a, b, c = year % 4, year % 7, year % 19
    d = (19 * c + 15) % 30
    e = (2 * a + 4 * b - d + 34) % 7
    month, day = divmod(d + e + 114, 31)
    return date(year, month, day + 1) + timedelta(days=13)


def state_holidays(year: int) -> dict[date, str]:
    """Dani u kojima se po zakonu ne radi → naziv, po datumu."""
    easter = orthodox_easter(year)
    state = [(date(year, 1, 1), "Nova godina"), (date(year, 1, 2), "Nova godina"),
             (date(year, 2, 15), "Sretenje – Dan državnosti"), (date(year, 2, 16), "Sretenje – Dan državnosti"),
             (date(year, 5, 1), "Praznik rada"), (date(year, 5, 2), "Praznik rada"),
             (date(year, 11, 11), "Dan primirja u Prvom svetskom ratu")]
    religious = [(date(year, 1, 7), "Božić"), (easter - timedelta(days=2), "Veliki petak"),
                 (easter - timedelta(days=1), "Velika subota"), (easter, "Vaskrs"),
                 (easter + timedelta(days=1), "Vaskršnji ponedeljak")]
    out: dict[date, str] = {}
    for day, name in state + religious:
        out[day] = f"{out[day]} / {name}" if day in out else name
    for day, name in state:  # čl. 3a: državni praznik u nedelju – ne radi se ni prvog narednog radnog dana
        if day.weekday() == 6:
            free = day + timedelta(days=1)
            while free in out or free.weekday() >= 5:
                free += timedelta(days=1)
            out[free] = f"{name} – slobodan dan jer praznik pada u nedelju"
    return dict(sorted(out.items()))
