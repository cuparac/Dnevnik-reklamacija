"""Provere i upozorenja po Zakonu o zaštiti potrošača (ADR-067), iste u programu, na serveru i u pregledaču.

Ono što zakon izričito traži program ne dozvoljava drugačije, a gde zavisi od okolnosti samo upozorava.
"""

from __future__ import annotations

import calendar
from datetime import date, datetime, timedelta
from typing import Any

from reklamacije.core.complaints.enums import Decision, ReceiptMethod
from reklamacije.core.errors import ValidationError

NEW_LAW_FROM = date(2026, 8, 2)  # početak primene zakona 35/2026 (docs/legal/ZAKONSKI-ROKOVI.md, N7)
DISPROPORTIONATE = "nesrazmerno opterećenje"


def latest_day(now: datetime) -> date:
    """Najkasniji današnji datum u Srbiji (UTC+1, leti UTC+2): server radi po UTC, a unos posle ponoći ne sme da se odbije."""
    return (now + timedelta(hours=2)).date()


def not_future(day: date | None, now: datetime, name: str) -> None:
    if day is not None and day > latest_day(now):
        raise ValidationError(f"{name} ne može biti u budućnosti.")


def not_before_receipt(day: date | None, c: Any, name: str) -> None:
    if day is not None and day < c.received_at.date():
        raise ValidationError(f"{name} ne može biti pre prijema reklamacije ({c.received_at:%d.%m.%Y}).")


def check_entry(method: str | None, resolved_on_receipt: bool, purchase: date | None, received: date) -> None:
    """Nova reklamacija potrošača. Ne proverava se za unos bez veze koji kupac već ima na papiru."""
    if purchase is not None and purchase > received:
        raise ValidationError("Datum kupovine ne može biti posle prijema reklamacije.")
    if resolved_on_receipt and method != ReceiptMethod.LICNO:
        raise ValidationError("„Rešeno odmah pri prijemu“ važi samo kada kupac lično, usmeno izjavi reklamaciju i ona se odmah reši "
                              "kako je tražio (čl. 63). Za ostale načine prijema skinite kvačicu: kupcu se izdaju potvrda i odgovor.")


def check_closing(c: Any) -> None:
    """Čl. 63: na svaku reklamaciju potrošača odgovara se, osim na usmenu koja je rešena odmah pri prijemu, a evidencija
    sadrži datum i način rešavanja (posle zatvaranja se više ne mogu upisati)."""
    if c.module == "B2C" and not c.resolved_on_receipt and c.response_sent_at is None:
        raise ValidationError("Reklamacija ne može da se zatvori dok nije upisan odgovor kupcu (dugme „Odgovor…“). "
                              "Zakon ga traži i kada je reklamacija odbijena.")
    if c.module == "B2C" and c.decision != Decision.ODBIJENA and c.resolved_at is None:
        raise ValidationError("Reklamacija ne može da se zatvori dok nije upisano kako je i kada rešena (dugme „Rešeno…“). "
                              "Zakon traži da evidencija sadrži datum i način rešavanja.")


def check_decision(c: Any, new: Decision) -> None:
    """Odluka iz odgovora koji je kupac dobio ne menja se kroz status (ADR-077)."""
    if c.response_sent_at is not None and c.decision and c.decision != new:
        raise ValidationError("U odgovoru kupcu je upisana drugačija odluka. Ako je odluka promenjena, prvo izmenite odgovor "
                              "(dugme „Odgovor…“), pa promenite status.")


def check_rejection(module: str, decision: Decision | None, reason: str) -> None:
    """Čl. 56 i 57: kada popravka ili zamena nije moguća, kupac ima pravo na umanjenje cene ili raskid."""
    if module == "B2C" and decision is Decision.ODBIJENA and DISPROPORTIONATE in reason:
        raise ValidationError("Ako popravka ili zamena nije moguća ili je nesrazmerna, kupac ima pravo na umanjenje cene ili raskid "
                              "ugovora. Izaberite „Delimično prihvaćena“ i predložite jedno od toga.")


def check_extension(c: Any, due: date | None, consent: date, now: datetime) -> None:
    not_future(consent, now, "Datum saglasnosti")
    not_before_receipt(consent, c, "Datum saglasnosti")
    if c.module == "B2C" and due is not None and consent > due:
        raise ValidationError(f"Rok za rešavanje je istekao {due:%d.%m.%Y}, a saglasnost kupca mora da bude data pre isteka. "
                              "Produženje više nije moguće, pa reklamaciju rešite što pre.")


def resolve_warning(c: Any) -> str:
    """Čl. 63: po predlogu se postupa kada se kupac saglasi. Samo upozorenje, jer se dogovor nekad upiše naknadno."""
    if c.module != "B2C" or c.resolved_on_receipt:
        return ""
    if c.response_sent_at is None:
        return "Nije upisan odgovor kupcu, a zakon ga traži. Prvo ga upišite (dugme „Odgovor…“)."
    if c.decision == Decision.ODBIJENA:
        return ""
    if c.consumer_agreed is False:
        return "Upisano je da kupac nije saglasan sa predlogom. Bez njegove saglasnosti se po predlogu ne postupa. Ako se predomislio, prvo to upišite."
    if c.consumer_agreed is None:
        return "Nije upisano da je kupac saglasan sa predlogom. Saglasnost je potrebna pre popravke, zamene ili povraćaja novca."
    return ""


def six_months_old_law(purchase: date | None, received: date) -> bool:
    """Kupljeno pre novog zakona i mlađe od šest meseci: i dalje važi širi izbor iz ranijeg zakona (88/2021, čl. 51; ADR-076)."""
    if purchase is None or purchase >= NEW_LAW_FROM:
        return False
    year, month = purchase.year + (purchase.month + 5) // 12, (purchase.month + 5) % 12 + 1
    return received <= date(year, month, min(purchase.day, calendar.monthrange(year, month)[1]))


def old_law_note(c: Any) -> str:
    if c.module != "B2C" or not six_months_old_law(c.purchase_date, c.received_at.date()):
        return ""
    return (f"Roba je kupljena pre {NEW_LAW_FROM:%d.%m.%Y}. i nije prošlo šest meseci. Zato važe prava iz ranijeg zakona: kupac može "
            "odmah da bira zamenu, umanjenje cene ili raskid, a za popravku je potrebna njegova izričita saglasnost. Ne odbijajte "
            "zahtev zato što je prošlo 30 dana.")
