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
    GUMA_TRAKTORSKA = "guma_traktorska"
    GUMA_VILJUSKAR = "guma_viljuskar"
    GUMA_MOTO = "guma_moto"
    GUMA_BICIKL = "guma_bicikl"
    GUMA_UNUTRASNJA = "guma_unutrasnja"
    AKUMULATOR = "akumulator"
    # Vrste po delatnosti firme (ADR-041, activities.py)
    AUTO_DEO = "auto_deo"
    AUTO_OPREMA = "auto_oprema"
    MOTORNO_VOZILO = "motorno_vozilo"
    MOTOCIKL = "motocikl"
    BELA_TEHNIKA = "bela_tehnika"
    MALI_APARAT = "mali_aparat"
    KLIMA_UREDJAJ = "klima_uredjaj"
    RACUNAR = "racunar"
    TELEFON = "telefon"
    TV_AUDIO = "tv_audio"
    IT_PRIBOR = "it_pribor"
    RASVETA = "rasveta"
    POSUDJE = "posudje"
    TEKSTIL_ZA_KUCU = "tekstil_za_kucu"
    DUSEK = "dusek"
    ODECA = "odeca"
    OBUCA = "obuca"
    TORBA = "torba"
    GRADJ_MATERIJAL = "gradj_materijal"
    BOJE_LAKOVI = "boje_lakovi"
    SANITARIJE = "sanitarije"
    RUCNI_ALAT = "rucni_alat"
    ELEKTRICNI_ALAT = "elektricni_alat"
    SPORTSKA_OPREMA = "sportska_oprema"
    BICIKL = "bicikl"
    ELEKTRICNI_BICIKL = "elektricni_bicikl"
    IGRACKA = "igracka"
    DECJA_KOLICA = "decja_kolica"
    SAT = "sat"
    NAKIT = "nakit"
    KOZMETIKA = "kozmetika"
    KNJIGA = "knjiga"
    KANCELARIJSKI = "kancelarijski"
    BASTA = "basta"
    BASTENSKA_MASINA = "bastenska_masina"
    LJUBIMCI = "ljubimci"
    NAOCARE = "naocare"
    MED_POMAGALO = "med_pomagalo"
    HRANA_PICE = "hrana_pice"
    USLUGA_POPRAVKA = "usluga_popravka"
    USLUGA_MONTAZA = "usluga_montaza"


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
