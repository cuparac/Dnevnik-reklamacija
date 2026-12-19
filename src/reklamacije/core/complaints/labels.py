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
                   GoodsCategory.NAMESTAJ: "Nameštaj", GoodsCategory.USLUGA: "Usluga",
                   GoodsCategory.GUMA_PUTNICKA: "Guma – putnička",
                   GoodsCategory.GUMA_POLUTERETNA: "Guma – poluteretna",
                   GoodsCategory.GUMA_TERETNA: "Guma – teretna",
                   GoodsCategory.AKUMULATOR: "Akumulator"}
# Vrsta robe po zakonu (rok i dokumenti): zakon poznaje samo tehničku robu i nameštaj (30 dana), sve ostalo
# je 15 dana. Guma nije uređaj sa pogonom (čl. 5. tač. 41); za akumulator zakon nije izričit – uzet je
# kraći rok, čeka pravnu proveru (docs/legal/ZAKONSKI-ROKOVI.md, N8).
LEGAL_CATEGORY = {GoodsCategory.GUMA_PUTNICKA: GoodsCategory.OSTALO,
                  GoodsCategory.GUMA_POLUTERETNA: GoodsCategory.OSTALO,
                  GoodsCategory.GUMA_TERETNA: GoodsCategory.OSTALO,
                  GoodsCategory.AKUMULATOR: GoodsCategory.OSTALO}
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


def legal_category(value: str) -> str:
    """Vrsta robe po zakonu za vrednost iz baze (nepoznata vrednost ostaje ista)."""
    for detailed, legal in LEGAL_CATEGORY.items():
        if detailed.value == value:
            return legal.value
    return value


def label(mapping: dict, enum: type, value: str | None) -> str:  # type: ignore[type-arg]
    """Naziv za vrednost iz baze; prazno ako nema vrednosti, sama vrednost ako je nepoznata."""
    if not value:
        return ""
    try:
        return mapping[enum(value)]
    except (ValueError, KeyError):
        return value
