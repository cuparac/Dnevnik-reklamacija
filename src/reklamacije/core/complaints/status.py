"""Statusi reklamacija i dozvoljeni prelazi."""

from __future__ import annotations

from enum import StrEnum

from reklamacije.core.complaints.enums import Decision
from reklamacije.core.errors import ValidationError


class Status(StrEnum):
    PRIMLJENA = "primljena"
    CEKA_PREGLED = "ceka_pregled"
    U_OBRADI = "u_obradi"
    CEKA_DOKUMENTACIJU = "ceka_dokumentaciju"
    CEKA_IZJASNJENJE = "ceka_izjasnjenje"
    PRIHVACENA = "prihvacena"
    DELIMICNO_PRIHVACENA = "delimicno_prihvacena"
    ODBIJENA = "odbijena"
    CEKA_REALIZACIJU = "ceka_realizaciju"
    REALIZOVANA = "realizovana"
    ZATVORENA = "zatvorena"
    STORNIRANA = "stornirana"


LABELS: dict[Status, str] = {
    Status.PRIMLJENA: "Primljena",
    Status.CEKA_PREGLED: "Čeka se pregled",
    Status.U_OBRADI: "U obradi",
    Status.CEKA_DOKUMENTACIJU: "Čeka se dodatna dokumentacija",
    Status.CEKA_IZJASNJENJE: "Čeka se izjašnjenje potrošača",
    Status.PRIHVACENA: "Prihvaćena",
    Status.DELIMICNO_PRIHVACENA: "Delimično prihvaćena",
    Status.ODBIJENA: "Odbijena",
    Status.CEKA_REALIZACIJU: "Čeka se realizacija",
    Status.REALIZOVANA: "Realizovana",
    Status.ZATVORENA: "Zatvorena",
    Status.STORNIRANA: "Stornirana",
}

S = Status
TRANSITIONS: dict[Status, frozenset[Status]] = {
    S.PRIMLJENA: frozenset({S.CEKA_PREGLED, S.U_OBRADI, S.CEKA_DOKUMENTACIJU, S.CEKA_IZJASNJENJE,
                            S.PRIHVACENA, S.DELIMICNO_PRIHVACENA, S.ODBIJENA, S.STORNIRANA}),
    S.CEKA_PREGLED: frozenset({S.U_OBRADI, S.CEKA_DOKUMENTACIJU, S.STORNIRANA}),
    S.U_OBRADI: frozenset({S.CEKA_DOKUMENTACIJU, S.CEKA_IZJASNJENJE, S.PRIHVACENA,
                           S.DELIMICNO_PRIHVACENA, S.ODBIJENA, S.STORNIRANA}),
    S.CEKA_DOKUMENTACIJU: frozenset({S.U_OBRADI, S.STORNIRANA}),
    S.CEKA_IZJASNJENJE: frozenset({S.U_OBRADI, S.PRIHVACENA, S.DELIMICNO_PRIHVACENA,
                                   S.ODBIJENA, S.CEKA_REALIZACIJU}),
    # iz odluke nazad na izjašnjenje: kupac odbije predlog, pa odluka može da se promeni (ADR-078)
    S.PRIHVACENA: frozenset({S.CEKA_IZJASNJENJE, S.CEKA_REALIZACIJU, S.REALIZOVANA}),
    S.DELIMICNO_PRIHVACENA: frozenset({S.CEKA_IZJASNJENJE, S.CEKA_REALIZACIJU, S.REALIZOVANA}),
    S.ODBIJENA: frozenset({S.CEKA_IZJASNJENJE, S.ZATVORENA}),
    S.CEKA_REALIZACIJU: frozenset({S.REALIZOVANA}),
    S.REALIZOVANA: frozenset({S.ZATVORENA}),
    S.ZATVORENA: frozenset(),
    S.STORNIRANA: frozenset(),
}

FINAL = frozenset({S.ZATVORENA, S.STORNIRANA})
# Šifra statusa „delimično“ nije ista kao šifra odluke (ADR-077)
DECISIONS = {S.PRIHVACENA: Decision.PRIHVACENA, S.DELIMICNO_PRIHVACENA: Decision.DELIMICNO, S.ODBIJENA: Decision.ODBIJENA}


def ensure_transition(current: Status, new: Status) -> None:
    if new not in TRANSITIONS[current]:
        raise ValidationError(
            f"Promena statusa iz „{LABELS[current]}“ u „{LABELS[new]}“ nije dozvoljena."
        )
