"""Predlozi kratkih poruka za kupca – SMS i slično (ADR-059). Program poruku samo sastavlja; šalje je zaposleni."""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from typing import Any

from reklamacije.core.complaints.enums import Decision
from reklamacije.core.complaints.status import Status

ACCEPTED, PARTIAL, REJECTED, REJECTED_SERVICE, SERVICE = "prihvacena", "delimicno", "odbijena", "odbijena_servis", "servis"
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


def _sentence(text: str) -> str:
    text = " ".join((text or "").split())
    return text if not text or text[-1] in ".!?" else text + "."


def suggestions(c: Any) -> list[CustomerMessage]:
    """Sve poruke, redom; prva je ona koja odgovara stanju reklamacije."""
    store, entity = c.store_snapshot or {}, c.entity_snapshot or {}
    sign = " ".join(x for x in (store.get("name") or entity.get("name") or "", store.get("phone") or "") if x)
    away = c.inspection_sent_on is not None and c.inspection_returned_on is None
    reason, proposal = _sentence(c.decision_reason), _sentence(c.proposed_resolution)
    start = f"Poštovani, reklamacija {c.number_display}"
    service = f"Roba je poslata na pregled: {_sentence(c.inspection_place)}" if away else "Roba se šalje u servis."
    decision = Decision.DELIMICNO.value if c.decision == Status.DELIMICNO_PRIHVACENA else c.decision  # upisana kroz status
    decided = {ACCEPTED: Decision.PRIHVACENA, PARTIAL: Decision.DELIMICNO,
               REJECTED: Decision.ODBIJENA, REJECTED_SERVICE: Decision.ODBIJENA}

    def message(kind: str, title: str, *parts: str) -> CustomerMessage:
        want, warning = decided.get(kind), ""
        if want is not None and decision != want.value:
            warning = "U reklamaciji nije upisana ova odluka. Prvo upišite odgovor i odluku."
        elif kind in (SERVICE, REJECTED_SERVICE) and not away:
            warning = "U reklamaciji nije upisano da je roba poslata na pregled."
        return CustomerMessage(kind, title, " ".join(p for p in (*parts, sign) if p), warning)

    out = [
        message(ACCEPTED, "Reklamacija je prihvaćena", f"{start} je prihvaćena.", proposal),
        message(PARTIAL, "Reklamacija je delimično prihvaćena", f"{start} je delimično prihvaćena.", reason, proposal),
        message(REJECTED, "Reklamacija nije prihvaćena", f"{start} nije prihvaćena.", reason and f"Obrazloženje: {reason}"),
        message(REJECTED_SERVICE, "Nije prihvaćena, roba ide u servis", f"{start} nije prihvaćena.",
                reason and f"Obrazloženje: {reason}", service, "Javićemo vam ishod."),
        message(SERVICE, "Roba je u servisu / na pregledu", f"{start}: {service[0].lower()}{service[1:]}", "Javićemo vam ishod."),
    ]
    first = {Decision.PRIHVACENA.value: ACCEPTED, Decision.DELIMICNO.value: PARTIAL,
             Decision.ODBIJENA.value: REJECTED_SERVICE if away else REJECTED}.get(decision or "", SERVICE if away else ACCEPTED)
    return sorted(out, key=lambda m: m.kind != first)
