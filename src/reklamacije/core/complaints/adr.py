"""Tela za vansudsko rešavanje potrošačkih sporova (ADR-065).

Prepisano sa zvanične liste ministarstva (``LIST_URL``), stanje ``LIST_DATE``. Zakon (čl. 172 i 181 ZZP 35/2026) ne vezuje telo za
mesto: potrošač predlog podnosi bilo kom telu sa liste. Mesto zato služi samo da se kupcu ponudi najbliže, uz adresu cele liste.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date
from typing import Any

LIST_URL = "https://vansudsko.must.gov.rs/adrbodies"
LIST_DATE = date(2026, 12, 28)


@dataclass(frozen=True)
class AdrBody:
    name: str
    address: str
    city: str
    phone: str

    @property
    def text(self) -> str:
        return f"{self.name}, {self.address}, {self.city}"


BODIES: tuple[AdrBody, ...] = (
    AdrBody("Savo Vešković", "Rasinska 2", "Prokuplje", "063/7491075"),
    AdrBody("Luka Vranešević", "Krušedolska 1b", "Beograd", "061/6444069"),
    AdrBody("Dušica Gajinov", "Rudi Čajaveca 19/15", "Beograd", "064/1117191"),
    AdrBody("Aleksandar Dimitrijević", "Dubočica 15", "Leskovac", "063/8335255"),
    AdrBody("Tamara Dojčinović", "Partizanski put 7", "Vranje", "064/5728842"),
    AdrBody("Đurđa Dragović Furtula", "Palmira Toljatija 68b", "Beograd", "064/2387246"),
    AdrBody("Vladimir Zlatanović", "Takovska 20/22", "Pirot", "062/1838606"),
    AdrBody("Saša Jovanović", "Vladimira Tomanovića 35", "Beograd", "061/2111360"),
    AdrBody("Vesna Kovač", "Vojvode Radomira Putnika 28", "Rastina", "064/6661102"),
    AdrBody("Nevenka Kominac", "Dr Zorana Đinđića 15a", "Kragujevac", "069/1772884"),
    AdrBody("Marija Marinković", "Tihomira Đorđevića 3", "Aleksinac", "060/0921288"),
    AdrBody("Milan Marković", "Dubljanska 7/13", "Beograd", "064/1739690"),
    AdrBody("Srđan Mauković", "Šafarikova 6", "Beograd", "064/9929652"),
    AdrBody("Teodora Milenović Petrović", "Valtazara Bogišića 1", "Beograd", "064/1974763"),
    AdrBody("Ivan Miloradović", "Šulejićeva 81", "Smederevska Palanka", "064/3111407"),
    AdrBody("Nenad Mihajlović", "Radomira Milenića Rusa 1/2/4", "Požarevac", "066/431440"),
    AdrBody("Aleksandar Nikolić", "Todora od Stalaća 8, stan L1", "Beograd", "064/1222024"),
    AdrBody("Igor Pejović", "Bulevar Zorana Đinđića 211/6", "Beograd", "063/1718199"),
    AdrBody("Predrag Popović", "Hajduk Stanka 17", "Niš", "063/603931"),
    AdrBody("Ružica Popović", "Kosovska 27", "Novi Sad", "065/8177780"),
    AdrBody("Srbijanka Radišić", "Stevana Švabića 24", "Topola", "063/8496900"),
    AdrBody("Nadica Radosavljević", "27. marta 20", "Beograd", "069/4050132"),
    AdrBody("Danilo Raičić", "Miloša Obilića 42/1", "Čačak", "060/1328600"),
    AdrBody("Radina Rajaković", "Vodna 40/33", "Sremska Mitrovica", "063/522718"),
    AdrBody("Valentina Rajčić Jovanović", "Rastoka lamela 2a/9", "Negotin", "060/0542151"),
    AdrBody("Dušan Rančić", "Srpskih vladara 102/22", "Pirot", "064/8513463"),
    AdrBody("Zorica Simeunović", "Kijevska 8/17", "Beograd", "064/1426749"),
    AdrBody("Violeta Stamenković", "Maksima Gorkog 10/13", "Niš", "063/445800"),
    AdrBody("Nikola Stanimirović", "Bulevar Zorana Đinđića 83", "Beograd", "060/5523306"),
    AdrBody("Sanja Stanković Ribarac", "Jupiterova 77/2", "Sremska Mitrovica", "060/6188377"),
    AdrBody("Ana Stefanović", "Pantićeva 133d", "Valjevo", "061/2796222"),
    AdrBody("Gordana Stojanović Dakić", "9. januara 16", "Zrenjanin", "069/2341993"),
    AdrBody("Dragan Stojiljković", "Braće Jerković 117 VII/43", "Beograd", "063/286814"),
    AdrBody("Marija Stojmenović", "Vojvode Stepe 5/17", "Niš", "069/2761808"),
    AdrBody("Ružica Strajnić Berbakov", "Stanoja Glavaša 1/b", "Zrenjanin", "064/2677737"),
    AdrBody("Stefan Cvetković", "Zmaj Jovina 5/5", "Leskovac", "064/4379602"),
)
CITIES: tuple[str, ...] = tuple(sorted({b.city for b in BODIES}, key=lambda c: c.translate(str.maketrans("ČĆŠŽĐ", "CCSZD"))))
# opštine i naselja koja se često upišu umesto grada; Palilula i Stari grad postoje i u drugim gradovima, pa ih nema
_PART_OF = {"zemun": "Beograd", "vracar": "Beograd", "zvezdara": "Beograd", "vozdovac": "Beograd", "cukarica": "Beograd",
            "rakovica": "Beograd", "savski venac": "Beograd", "barajevo": "Beograd", "grocka": "Beograd", "lazarevac": "Beograd",
            "mladenovac": "Beograd", "obrenovac": "Beograd", "sopot": "Beograd", "surcin": "Beograd", "niska banja": "Niš"}
_LATIN = dict(zip("абвгдђежзијклљмнњопрстћуфхцчџш",
                  ("a", "b", "v", "g", "d", "dj", "e", "z", "z", "i", "j", "k", "l", "lj", "m", "n", "nj", "o", "p", "r", "s", "t",
                   "c", "u", "f", "h", "c", "c", "dz", "s"), strict=True))


def _key(text: str) -> str:
    """„Београд“, „BEOGRAD“ i „beograd“ su isto mesto; kvačice i crtice se ne gledaju."""
    from reklamacije.core.complaints.messages import without_diacritics

    text = without_diacritics("".join(_LATIN.get(ch, ch) for ch in text.lower())).lower()
    return " ".join("".join(ch if ch.isalnum() else " " for ch in text).split())


def city_of(typed: str) -> str | None:
    """Grad sa liste prema onome što je izabrano ili ručno upisano („11000 Beograd“, „Novi Beograd“); None ako ga nema."""
    words = f" {_key(typed)} "
    for city in CITIES:
        if f" {_key(city)} " in words:
            return city
    return next((city for part, city in _PART_OF.items() if f" {part} " in words), None)


def bodies_for(c: Any) -> list[AdrBody]:
    """Tela u mestu kupca; ako mesto nije upisano ili u njemu nema tela, u mestu prodavnice."""
    for snapshot in (c.customer_snapshot, c.store_snapshot):
        city = city_of((snapshot or {}).get("city") or "")
        if city:
            return [b for b in BODIES if b.city == city]
    return []


def default_body(c: Any) -> AdrBody | None:
    """Telo za kratku poruku. Kada ih je u gradu više, reklamacije se dele ravnomerno, da program nijedno ne favorizuje."""
    near = bodies_for(c)
    return near[uuid.UUID(str(c.id)).int % len(near)] if near else None


def choices(c: Any) -> list[AdrBody]:
    """Za izbor: prvo ona u mestu kupca, pa ostala po gradovima."""
    near = bodies_for(c)
    return near + [b for city in CITIES for b in BODIES if b.city == city and b not in near]


def by_name(name: str) -> AdrBody | None:
    return next((b for b in BODIES if b.name == name), None)
