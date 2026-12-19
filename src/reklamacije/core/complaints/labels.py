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
                   GoodsCategory.GUMA_TRAKTORSKA: "Guma – traktorska",
                   GoodsCategory.GUMA_VILJUSKAR: "Guma – viljuškar",
                   GoodsCategory.GUMA_MOTO: "Guma – moto",
                   GoodsCategory.GUMA_BICIKL: "Guma – bicikl",
                   GoodsCategory.GUMA_UNUTRASNJA: "Guma – unutrašnja",
                   GoodsCategory.AKUMULATOR: "Akumulator"}
# Vrsta robe po zakonu (rok i dokumenti): zakon poznaje samo tehničku robu i nameštaj (30 dana), sve ostalo
# je 15 dana. Guma nije uređaj sa pogonom (čl. 5. tač. 41); za akumulator zakon nije izričit – uzet je
# kraći rok, čeka pravnu proveru (docs/legal/ZAKONSKI-ROKOVI.md, N8).
LEGAL_CATEGORY = {GoodsCategory.GUMA_PUTNICKA: GoodsCategory.OSTALO,
                  GoodsCategory.GUMA_POLUTERETNA: GoodsCategory.OSTALO,
                  GoodsCategory.GUMA_TERETNA: GoodsCategory.OSTALO,
                  GoodsCategory.GUMA_TRAKTORSKA: GoodsCategory.OSTALO,
                  GoodsCategory.GUMA_VILJUSKAR: GoodsCategory.OSTALO,
                  GoodsCategory.GUMA_MOTO: GoodsCategory.OSTALO,
                  GoodsCategory.GUMA_BICIKL: GoodsCategory.OSTALO,
                  GoodsCategory.GUMA_UNUTRASNJA: GoodsCategory.OSTALO,
                  GoodsCategory.AKUMULATOR: GoodsCategory.OSTALO}
# Vrste po delatnosti firme (ADR-041): vrsta, naziv, vrsta po zakonu. Tehnička roba je samo uređaj kome je za
# rad neophodna struja, baterija ili motor (čl. 5. tač. 41); gde to nije jasno – kraći rok (N9).
_BY_ACTIVITY = (
    (GoodsCategory.AUTO_DEO, "Auto-deo", GoodsCategory.OSTALO),
    (GoodsCategory.AUTO_OPREMA, "Auto-oprema i kozmetika", GoodsCategory.OSTALO),
    (GoodsCategory.MOTORNO_VOZILO, "Motorno vozilo", GoodsCategory.TEHNICKA_ROBA),
    (GoodsCategory.MOTOCIKL, "Motocikl / skuter", GoodsCategory.TEHNICKA_ROBA),
    (GoodsCategory.BELA_TEHNIKA, "Bela tehnika", GoodsCategory.TEHNICKA_ROBA),
    (GoodsCategory.MALI_APARAT, "Mali kućni aparat", GoodsCategory.TEHNICKA_ROBA),
    (GoodsCategory.KLIMA_UREDJAJ, "Klima-uređaj", GoodsCategory.TEHNICKA_ROBA),
    (GoodsCategory.RACUNAR, "Računar / laptop", GoodsCategory.TEHNICKA_ROBA),
    (GoodsCategory.TELEFON, "Telefon / tablet", GoodsCategory.TEHNICKA_ROBA),
    (GoodsCategory.TV_AUDIO, "TV i audio uređaj", GoodsCategory.TEHNICKA_ROBA),
    (GoodsCategory.IT_PRIBOR, "Pribor za računare i telefone", GoodsCategory.OSTALO),
    (GoodsCategory.RASVETA, "Rasveta", GoodsCategory.OSTALO),
    (GoodsCategory.POSUDJE, "Posuđe i kućne potrepštine", GoodsCategory.OSTALO),
    (GoodsCategory.TEKSTIL_ZA_KUCU, "Posteljina, zavese i tepisi", GoodsCategory.OSTALO),
    (GoodsCategory.DUSEK, "Dušek", GoodsCategory.OSTALO),
    (GoodsCategory.ODECA, "Odeća", GoodsCategory.OSTALO),
    (GoodsCategory.OBUCA, "Obuća", GoodsCategory.OSTALO),
    (GoodsCategory.TORBA, "Torbe i kožna galanterija", GoodsCategory.OSTALO),
    (GoodsCategory.GRADJ_MATERIJAL, "Građevinski materijal", GoodsCategory.OSTALO),
    (GoodsCategory.BOJE_LAKOVI, "Boje i lakovi", GoodsCategory.OSTALO),
    (GoodsCategory.SANITARIJE, "Sanitarije i vodovod", GoodsCategory.OSTALO),
    (GoodsCategory.RUCNI_ALAT, "Ručni alat", GoodsCategory.OSTALO),
    (GoodsCategory.ELEKTRICNI_ALAT, "Električni i motorni alat", GoodsCategory.TEHNICKA_ROBA),
    (GoodsCategory.SPORTSKA_OPREMA, "Sportska oprema", GoodsCategory.OSTALO),
    (GoodsCategory.BICIKL, "Bicikl", GoodsCategory.OSTALO),
    (GoodsCategory.ELEKTRICNI_BICIKL, "Električni bicikl / trotinet", GoodsCategory.TEHNICKA_ROBA),
    (GoodsCategory.IGRACKA, "Igračka", GoodsCategory.OSTALO),
    (GoodsCategory.DECJA_KOLICA, "Dečja kolica i auto-sedišta", GoodsCategory.OSTALO),
    (GoodsCategory.SAT, "Sat", GoodsCategory.OSTALO),
    (GoodsCategory.NAKIT, "Nakit", GoodsCategory.OSTALO),
    (GoodsCategory.KOZMETIKA, "Kozmetički proizvod", GoodsCategory.OSTALO),
    (GoodsCategory.KNJIGA, "Knjige i štampa", GoodsCategory.OSTALO),
    (GoodsCategory.KANCELARIJSKI, "Kancelarijski materijal", GoodsCategory.OSTALO),
    (GoodsCategory.BASTA, "Biljke i baštenska oprema", GoodsCategory.OSTALO),
    (GoodsCategory.BASTENSKA_MASINA, "Baštenska mašina (kosilica, trimer…)", GoodsCategory.TEHNICKA_ROBA),
    (GoodsCategory.LJUBIMCI, "Oprema i hrana za ljubimce", GoodsCategory.OSTALO),
    (GoodsCategory.NAOCARE, "Naočare i sočiva", GoodsCategory.OSTALO),
    (GoodsCategory.MED_POMAGALO, "Medicinsko pomagalo", GoodsCategory.OSTALO),
    (GoodsCategory.HRANA_PICE, "Hrana i piće", GoodsCategory.OSTALO),
    (GoodsCategory.USLUGA_POPRAVKA, "Usluga – popravka", GoodsCategory.USLUGA),
    (GoodsCategory.USLUGA_MONTAZA, "Usluga – montaža", GoodsCategory.USLUGA),
)
CATEGORY_LABELS |= {c: name for c, name, _legal in _BY_ACTIVITY}
LEGAL_CATEGORY |= {c: legal for c, _name, legal in _BY_ACTIVITY}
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
