"""Šifarnici reklamacija."""

from __future__ import annotations

from enum import StrEnum


class Module(StrEnum):
    B2B = "B2B"
    B2C = "B2C"


class GoodsCategory(StrEnum):
    OSTALO = "ostalo"
    TEHNICKA_ROBA = "tehnicka_roba"
    NAMESTAJ = "namestaj"
    USLUGA = "usluga"
    # Vrste za lakši izbor u prodavnici (ADR-039); zakonska vrsta je u labels.LEGAL_CATEGORY
    GUMA_PUTNICKA = "guma_putnicka"
    GUMA_POLUTERETNA = "guma_poluteretna"
    GUMA_TERETNA = "guma_teretna"
    AKUMULATOR = "akumulator"


class ConsumerRequest(StrEnum):
    OPRAVKA = "opravka"
    ZAMENA = "zamena"
    UMANJENJE_CENE = "umanjenje_cene"
    RASKID_UGOVORA = "raskid_ugovora"
    DRUGO = "drugo"


class ReceiptMethod(StrEnum):
    LICNO = "licno"
    TELEFON = "telefon"
    PISANO = "pisano"
    ELEKTRONSKI = "elektronski"
    TRAJNI_NOSAC = "trajni_nosac"


class Decision(StrEnum):
    """Odluka trgovca u odgovoru na reklamaciju (čl. 63: da li prihvata reklamaciju)."""

    PRIHVACENA = "prihvacena"
    DELIMICNO = "delimicno"
    ODBIJENA = "odbijena"


class DeliveryMethod(StrEnum):
    """Način dostavljanja odgovora potrošaču (podatak evidencije)."""

    LICNO = "licno"
    POSTA = "posta"
    ELEKTRONSKI = "elektronski"
    TRAJNI_NOSAC = "trajni_nosac"


class DocumentScript(StrEnum):
    LATINICA = "latinica"
    CIRILICA = "cirilica"
