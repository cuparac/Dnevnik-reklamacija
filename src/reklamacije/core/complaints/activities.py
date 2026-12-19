"""Delatnosti firme (ADR-041): svako pravno lice bira čime se bavi, a program mu nudi samo te vrste robe.

Vrste koje nisu ni u jednoj delatnosti (ostala i tehnička roba, nameštaj, usluga) nude se uvek. Delatnost
određuje samo izbor u programu; rok zavisi od vrste robe, a već upisane vrste ostaju. Podela prati oblasti
trgovine iz Uredbe o klasifikaciji delatnosti („Sl. glasnik RS“ 91/2026), bez šifara – one se menjaju 1.1.2027.
"""

from __future__ import annotations

from reklamacije.core.complaints.enums import GoodsCategory as C

ACTIVITIES: tuple[tuple[str, str, tuple[C, ...]], ...] = (
    ("gume", "Prodaja guma", (C.GUMA_PUTNICKA, C.GUMA_POLUTERETNA, C.GUMA_TERETNA, C.GUMA_TRAKTORSKA, C.GUMA_VILJUSKAR,
                              C.GUMA_MOTO, C.GUMA_BICIKL, C.GUMA_UNUTRASNJA)),
    ("akumulatori", "Akumulatori", (C.AKUMULATOR,)),
    ("auto_delovi", "Auto-delovi i oprema", (C.AUTO_DEO, C.AUTO_OPREMA)),
    ("vozila", "Motorna vozila i motocikli", (C.MOTORNO_VOZILO, C.MOTOCIKL)),
    ("kucni_aparati", "Kućni aparati i bela tehnika", (C.BELA_TEHNIKA, C.MALI_APARAT, C.KLIMA_UREDJAJ)),
    ("elektronika", "Računari, telefoni i elektronika", (C.RACUNAR, C.TELEFON, C.TV_AUDIO, C.IT_PRIBOR)),
    ("oprema_za_kucu", "Oprema za kuću", (C.RASVETA, C.POSUDJE, C.TEKSTIL_ZA_KUCU, C.DUSEK)),
    ("odeca_obuca", "Odeća i obuća", (C.ODECA, C.OBUCA, C.TORBA)),
    ("gradjevina", "Građevinski materijal i alat",
     (C.GRADJ_MATERIJAL, C.BOJE_LAKOVI, C.SANITARIJE, C.RUCNI_ALAT, C.ELEKTRICNI_ALAT)),
    ("sport", "Sport i bicikli", (C.SPORTSKA_OPREMA, C.BICIKL, C.ELEKTRICNI_BICIKL)),
    ("decja_oprema", "Igračke i dečja oprema", (C.IGRACKA, C.DECJA_KOLICA)),
    ("satovi_nakit", "Satovi i nakit", (C.SAT, C.NAKIT)),
    ("kozmetika", "Kozmetika", (C.KOZMETIKA,)),
    ("knjige_kancelarija", "Knjige i kancelarijski materijal", (C.KNJIGA, C.KANCELARIJSKI)),
    ("basta_ljubimci", "Bašta i kućni ljubimci", (C.BASTA, C.BASTENSKA_MASINA, C.LJUBIMCI)),
    ("pomagala_optika", "Medicinska pomagala i optika", (C.NAOCARE, C.MED_POMAGALO)),
    ("hrana_pice", "Hrana i piće", (C.HRANA_PICE,)),
    ("servis", "Servis i popravke", (C.USLUGA_POPRAVKA, C.USLUGA_MONTAZA)),
)


def pack(values: list[str]) -> str:
    """Za upis u bazu: vrednosti u redosledu spiska, razdvojene zarezom."""
    chosen = set(values)
    return ",".join(v for v, _name, _cats in ACTIVITIES if v in chosen)


def unpack(stored: str | None) -> frozenset[str]:
    return frozenset(v for v in (stored or "").split(",") if v)
