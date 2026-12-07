"""Srpski nazivi šifarnika – zajednički za interfejs, dokumente i izveštaje (bez wx-a)."""

from __future__ import annotations

from reklamacije.core.complaints.enums import (
    ConsumerRequest, Decision, DeliveryMethod, GoodsCategory, ReceiptMethod,
)

REQUEST_LABELS = {ConsumerRequest.OPRAVKA: "Popravka", ConsumerRequest.ZAMENA: "Zamena",
                  ConsumerRequest.UMANJENJE_CENE: "Umanjenje cene",
                  ConsumerRequest.RASKID_UGOVORA: "Raskid ugovora i povraćaj novca",
                  ConsumerRequest.DRUGO: "Drugo (uz obrazloženje)"}
CATEGORY_LABELS = {GoodsCategory.OSTALO: "Ostala roba", GoodsCategory.TEHNICKA_ROBA: "Tehnička roba",
                   GoodsCategory.NAMESTAJ: "Nameštaj", GoodsCategory.USLUGA: "Usluga"}
RECEIPT_LABELS = {ReceiptMethod.LICNO: "Lično", ReceiptMethod.TELEFON: "Telefonom",
                  ReceiptMethod.PISANO: "Pisanim putem", ReceiptMethod.ELEKTRONSKI: "Elektronskom poštom",
                  ReceiptMethod.TRAJNI_NOSAC: "Na trajnom nosaču zapisa"}
DECISION_LABELS = {Decision.PRIHVACENA: "Reklamacija se prihvata",
                   Decision.DELIMICNO: "Reklamacija se delimično prihvata",
                   Decision.ODBIJENA: "Reklamacija se ne prihvata"}
DELIVERY_LABELS = {DeliveryMethod.LICNO: "Lično", DeliveryMethod.POSTA: "Poštom",
                   DeliveryMethod.ELEKTRONSKI: "Elektronskom poštom",
                   DeliveryMethod.TRAJNI_NOSAC: "Na trajnom nosaču zapisa"}
DEADLINE_LABELS = {"odgovor": "Odgovor na reklamaciju", "resavanje": "Rešavanje reklamacije",
                   "izjasnjenje": "Izjašnjenje potrošača"}
DAY_TYPE_LABELS = {"calendar": "kalendarskih", "working": "radnih"}


def label(mapping: dict, enum: type, value: str | None) -> str:  # type: ignore[type-arg]
    """Naziv za vrednost iz baze; prazno ako nema vrednosti, sama vrednost ako je nepoznata."""
    if not value:
        return ""
    try:
        return mapping[enum(value)]
    except (ValueError, KeyError):
        return value
