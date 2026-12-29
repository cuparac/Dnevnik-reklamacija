"""Predlozi kratkih poruka za kupca – SMS i slično (ADR-059). Program poruku samo sastavlja; šalje je zaposleni."""

from __future__ import annotations

import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from typing import Any

from reklamacije.core.complaints.adr import LIST_URL, AdrBody
from reklamacije.core.complaints.enums import ConsumerRequest, Decision
from reklamacije.core.complaints.labels import REQUEST_LABELS
from reklamacije.core.complaints.replies import BLANK
from reklamacije.core.complaints.status import Status
from reklamacije.core.deadlines.calculator import DeadlineKind

ACCEPTED, PARTIAL, REJECTED, REJECTED_SERVICE, SERVICE, EXTENSION = "prihvacena", "delimicno", "odbijena", "odbijena_servis", "servis", "produzenje"
DISPUTE_KINDS = frozenset({PARTIAL, REJECTED, REJECTED_SERVICE})  # samo tu zakon traži vansudsko rešavanje
GOOD_PARTS = 3  # toliko SMS-ova obično stane sve što zakon traži; telefon ih kupcu prikaže kao jednu poruku
MAX_TEXT = 1500  # staje u zapis istorije zajedno sa uvodom
_GSM = set("@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞÆæßÉ !\"#¤%&'()*+,-./0123456789:;<=>?¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§"
           "¿abcdefghijklmnopqrstuvwxyzäöñüà")
_GSM_DOUBLE = set("^{}\\[~]|€")


@dataclass(frozen=True)
class CustomerMessage:
    kind: str
    title: str
    text: str
    warning: str = ""  # poruka se ne slaže sa onim što je upisano u reklamaciju


def without_diacritics(text: str) -> str:
    """„č“ → „c“, „đ“ → „dj“: poruka sa kvačicama staje u 70 umesto u 160 znakova, pa se naplaćuje kao više SMS-ova."""
    for a, b in (("đ", "dj"), ("Đ", "Dj"), ("„", '"'), ("“", '"'), ("”", '"'), ("–", "-"), ("—", "-"), ("…", "...")):
        text = text.replace(a, b)
    return "".join(ch for ch in unicodedata.normalize("NFD", text) if not unicodedata.combining(ch))


def sms_parts(text: str) -> int:
    """Koliko SMS poruka operater šalje (i naplaćuje) za ovaj tekst."""
    if not text:
        return 0
    if all(ch in _GSM or ch in _GSM_DOUBLE for ch in text):
        n, one, more = sum(2 if ch in _GSM_DOUBLE else 1 for ch in text), 160, 153
    else:
        n, one, more = len(text.encode("utf-16-le")) // 2, 70, 67
    return 1 if n <= one else -(-n // more)


def length_note(text: str) -> str:
    n = sms_parts(text)
    note = f"Znakova: {len(text)}   SMS: {n}"
    if n > GOOD_PARTS:
        return note + f" – duže od {GOOD_PARTS}, skratite obrazloženje ili predlog"
    return note + (" (kupcu stiže kao jedna poruka)" if n > 1 else "")


def _sentence(text: str) -> str:
    text = " ".join((text or "").split())
    return text if not text or text[-1] in ".!?" else text + "."


def reply_days(rules: Iterable[Any], c: Any) -> int | None:
    """Rok za izjašnjenje potrošača (čl. 63) iz `legal_rules`, po propisu koji važi za ovu reklamaciju."""
    rows = [r for r in rules if r.kind == DeadlineKind.IZJASNJENJE and r.module == "B2C" and r.valid_from <= c.received_at.date()]
    return max(rows, key=lambda r: r.valid_from).days if rows else None


def request_text(c: Any) -> str:
    if c.consumer_request == ConsumerRequest.DRUGO:
        return " ".join((c.consumer_request_note or "").split()).rstrip(".")
    label = REQUEST_LABELS.get(ConsumerRequest(c.consumer_request)) if c.consumer_request else None
    return label[0].lower() + label[1:] if label else ""


def suggestions(c: Any, days: int | None = None, body: AdrBody | None = None, extend_to: date | None = None,
                due: date | None = None, reply_due: date | None = None, today: date | None = None) -> list[CustomerMessage]:
    """Sve poruke, redom; prva je ona koja odgovara stanju reklamacije.

    Za potrošača (B2C) poruka o odluci ima delove odgovora iz čl. 63: odluku o zahtevu, obrazloženje, predlog, obavezu
    izjašnjenja (`days` iz `reply_days`) sa posledicama i zastojem roka, a kod odbijanja i vansudsko rešavanje spora (`body`: telo u
    mestu kupca) sa adresom zvanične liste.
    Produženje roka (čl. 63) traži razlog, novi rok (`extend_to`) posle sadašnjeg (`due`) i saglasnost kupca.
    Poruka o pregledu navodi do kada kupac dobija odgovor (`reply_due`), a posle prihvatanja do kada se reklamacija rešava (`due`).
    """
    today = today or date.today()
    firm = " ".join(((c.entity_snapshot or {}).get("name") or "").split())  # samo firma, bez prodavnice i telefona (vlasnik)
    away = c.inspection_sent_on is not None and c.inspection_returned_on is None
    reason, proposal = _sentence(c.decision_reason), _sentence(c.proposed_resolution)
    b2c = c.module == "B2C"
    request = request_text(c) if b2c else ""
    start = f"Poštovani, reklamacija {c.number_display}"
    about = f"{start} (zahtev: {request})" if request else start
    because, offer = reason and f"Obrazloženje: {reason}", proposal and f"Predlog: {proposal}"
    service = f"Roba je poslata na pregled: {_sentence(c.inspection_place)}" if away else "Roba se šalje na pregled."
    link = LIST_URL.removeprefix("https://")
    where = f"Telo za vansudsko rešavanje: {body.text}, ili drugo sa liste: {link}" if body else f"Tela za vansudsko rešavanje: {link}"
    dispute = f"Spor možete rešiti vansudski. {where}" if b2c else ""
    reply = (f"Dužni ste da se izjasnite u roku od {days} dana od prijema odgovora, inače se smatra da niste saglasni. "
             "Rok za rešavanje zastaje do vašeg izjašnjenja.") if b2c and days else ""
    decision = Decision.DELIMICNO.value if c.decision == Status.DELIMICNO_PRIHVACENA else c.decision  # upisana kroz status
    decided = {ACCEPTED: Decision.PRIHVACENA, PARTIAL: Decision.DELIMICNO,
               REJECTED: Decision.ODBIJENA, REJECTED_SERVICE: Decision.ODBIJENA}

    def message(kind: str, title: str, *parts: str) -> CustomerMessage:
        want, warning = decided.get(kind), ""
        if want is not None and decision != want.value:
            warning = "U reklamaciji nije upisana ova odluka. Prvo upišite odgovor i odluku."
        elif b2c and kind in (ACCEPTED, PARTIAL) and not proposal:
            warning = "Nije upisan predlog: kako i do kada se reklamacija rešava. Zakon ga traži u odgovoru."
        elif b2c and kind in (PARTIAL, REJECTED, REJECTED_SERVICE) and not reason:
            warning = "Nije upisano obrazloženje. Zakon ga traži kada se reklamacija ne prihvata."
        elif kind in (SERVICE, REJECTED_SERVICE) and not away:
            warning = "U reklamaciji nije upisano da je roba poslata na pregled."
        if kind == REJECTED_SERVICE:
            warning = f"{warning} Ne odbijajte reklamaciju dok pregled ne pokaže uzrok.".strip()
        elif kind == SERVICE and b2c and not decision and reply_due is not None and reply_due < today:
            warning = f"Rok za odgovor je istekao {reply_due:%d.%m.%Y}. Odgovorite kupcu odmah. {warning}".strip()
        elif kind == SERVICE and b2c:  # slanje robe u servis nije produženje roka (čl. 63)
            warning = f"{warning} Ova poruka ne produžava rok. Ako rok ne možete da ispunite, izaberite „Produženje roka“.".strip()
        elif kind == EXTENSION and c.extension_until is None:
            if extend_to is None:
                warning = "Izaberite novi rok."
            elif due is not None and extend_to <= due:
                warning = f"Novi rok mora biti posle sadašnjeg ({due:%d.%m.%Y})."
            else:
                warning = "Rok je produžen tek kada se kupac saglasi i kada to upišete u „Produži rok…“."
        return CustomerMessage(kind, title, " ".join(p for p in (*parts, firm) if p), warning)

    pending = "Javićemo vam ishod."
    if b2c and not decision:  # istekao rok se ne obećava
        pending = (f"Odgovor ćete dobiti najkasnije do {reply_due:%d.%m.%Y}." if reply_due is not None and reply_due >= today
                   else "Odgovor na reklamaciju dobićete posebno.")
    elif b2c and decision != Decision.ODBIJENA.value and due is not None and due >= today:
        pending = f"Reklamaciju ćemo rešiti najkasnije do {due:%d.%m.%Y}."
    if c.extension_until is not None:
        agreed = f", uz vašu saglasnost od {c.extension_consent_at:%d.%m.%Y}," if c.extension_consent_at else ""
        extension = [f"{start}: rok za rešavanje je{agreed} produžen do {c.extension_until:%d.%m.%Y}.",
                     c.extension_reason and f"Razlog: {_sentence(c.extension_reason)}"]
    else:
        why = f"roba je na pregledu: {_sentence(c.inspection_place)}" if away else f"{BLANK}."
        extension = [f"{start}: iz objektivnih razloga ne možemo da je rešimo u roku. Razlog: {why}",
                     f"Predlažemo novi rok: {f'{extend_to:%d.%m.%Y}' if extend_to else BLANK}.",
                     "Molimo vas da odgovorite da li ste saglasni." + (" Rok može da se produži samo jednom." if b2c else "")]
    out = [
        message(ACCEPTED, "Reklamacija je prihvaćena", f"{about} je prihvaćena.", offer, reply),
        message(PARTIAL, "Reklamacija je delimično prihvaćena", f"{about} je delimično prihvaćena.", because, offer, reply, dispute),
        message(REJECTED, "Reklamacija nije prihvaćena", f"{about} nije prihvaćena.", because, reply, dispute),
        message(REJECTED_SERVICE, "Nije prihvaćena, roba ide u servis", f"{about} nije prihvaćena.", because, service, reply, dispute),
        message(SERVICE, "Roba je u servisu / na pregledu", f"{start}: {service[0].lower()}{service[1:]}", pending),
        message(EXTENSION, "Produženje roka", *extension),
    ]
    first = {Decision.PRIHVACENA.value: ACCEPTED, Decision.DELIMICNO.value: PARTIAL,
             Decision.ODBIJENA.value: REJECTED_SERVICE if away else REJECTED}.get(decision or "", SERVICE if away else ACCEPTED)
    return sorted(out, key=lambda m: m.kind != first)
