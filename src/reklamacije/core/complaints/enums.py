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
