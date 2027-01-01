"""Gotovi tekstovi za odgovor na reklamaciju (ADR-066): zaposleni bira i dopunjuje, program ne odlučuje umesto njega.

Tekst se nudi, a obrazloženje mora da odgovara onome što je pregledom zaista utvrđeno. ``ROK`` se menja izabranim datumom, a
``BLANK`` je mesto koje mora da se dopuni i sa kojim se odgovor ne može sačuvati.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from reklamacije.core.complaints.enums import ConsumerRequest

ROK = "{rok}"
BLANK = "____"


@dataclass(frozen=True)
class ReadyText:
    key: str
    title: str
    text: str


_REASONS = (
    ReadyText("ispravna", "Nedostatak nije utvrđen", "Pregledom robe prijavljeni nedostatak nije utvrđen. Roba je ispravna i saobrazna ugovoru."),
    ReadyText("mehanicko", "Mehaničko oštećenje",
              "Pregledom je utvrđeno mehaničko oštećenje nastalo posle isporuke, a ne greška u izradi ili materijalu."),
    ReadyText("upotreba", "Upotreba suprotno uputstvu",
              "Pregledom je utvrđeno da je nedostatak nastao zbog upotrebe ili održavanja suprotno uputstvu, a ne zbog greške u izradi ili materijalu."),
    ReadyText("ugradnja", "Nepravilna ugradnja (nije je radio trgovac)",
              "Pregledom je utvrđeno da je nedostatak nastao zbog nepravilne ugradnje, koju nije izvršio trgovac niti je izvršena na njegovu "
              "odgovornost, a nije posledica nedostatka u uputstvu."),
    ReadyText("habanje", "Uobičajeno habanje",
              "Pregledom je utvrđeno uobičajeno habanje usled upotrebe, a ne greška u izradi ili materijalu."),
)
_TYRE = (
    ReadyText("guma_udar", "Guma: oštećenje od udara",
              "Pregledom je utvrđeno oštećenje gume od udara (rupa, ivičnjak ili oštar predmet), a ne greška u izradi ili materijalu."),
    ReadyText("guma_pritisak", "Guma: vožnja sa neodgovarajućim pritiskom",
              "Pregledom su utvrđeni tragovi vožnje sa neodgovarajućim pritiskom u gumi, a ne greška u izradi ili materijalu."),
)
_BATTERY = (
    ReadyText("akumulator", "Akumulator: ispražnjen, bez greške",
              "Merenjem je utvrđeno da je akumulator ispražnjen i da posle punjenja radi ispravno. Greška u izradi nije utvrđena."),
)
_CONSUMER = (
    ReadyText("rok", "Prošle su dve godine od isporuke",
              "Nedostatak se pojavio po isteku dve godine od isporuke robe, a trgovac po zakonu odgovara za nedostatke koji se pojave u tom roku."),
    ReadyText("obavesten", "Kupac je pri kupovini pristao na nedostatak",
              "Pri kupovini ste posebno obavešteni o ovom nedostatku i izričito ste ga prihvatili posebnom izjavom."),
    ReadyText("nesrazmerno", "Popravka ili zamena nije moguća ili je nesrazmerna (samo uz delimično)",
              f"Tražena popravka ili zamena nije moguća ili za trgovca predstavlja nesrazmerno opterećenje, jer: {BLANK}. "
              "Umesto toga imate pravo na umanjenje cene ili raskid ugovora."),
)
_PARTIAL = ReadyText("deo", "Prihvata se samo deo zahteva", f"Reklamacija se prihvata za: {BLANK}. Za ostalo nedostatak nije utvrđen.")


def reasons(c: Any) -> list[ReadyText]:
    """Obrazloženja za robu iz ove reklamacije; ona po Zakonu o zaštiti potrošača samo za B2C."""
    category = c.goods_category or ""
    special = _TYRE if category.startswith("guma") else _BATTERY if category == "akumulator" else ()
    return [*special, *_REASONS, *(_CONSUMER if c.module == "B2C" else ()), _PARTIAL]


def proposals(c: Any) -> list[ReadyText]:
    """Predlozi rešenja; prvi je ono što je kupac tražio."""
    money = "u roku od tri dana od dana kada primimo robu ili dokaz da ste je poslali" if c.module == "B2C" else f"najkasnije do {ROK}"  # čl. 57
    out = [
        ReadyText("opravka", "Besplatna popravka (ponovna samo uz saglasnost kupca)", f"Robu ćemo besplatno popraviti najkasnije do {ROK}."),
        ReadyText("zamena", "Besplatna zamena", f"Robu ćemo besplatno zameniti ispravnom najkasnije do {ROK}."),
        ReadyText("umanjenje_cene", "Umanjenje cene (upišite iznos)",
                  f"Cenu ćemo umanjiti za {BLANK} dinara i taj iznos vam vratiti najkasnije do {ROK}."),
        ReadyText("raskid_ugovora", "Raskid ugovora i povraćaj novca", f"Prihvatamo raskid ugovora. Plaćeni iznos vraćamo {money}."),
    ]
    return sorted(out, key=lambda x: x.key != c.consumer_request)


def requested_proposal(c: Any) -> ReadyText | None:
    """Predlog koji odgovara zahtevu kupca; bez zahteva (ili uz „Drugo“) zaposleni bira sam."""
    return next((x for x in proposals(c) if x.key == c.consumer_request and x.key in set(ConsumerRequest)), None)


def with_date(text: str, day: date | None) -> str:
    return text.replace(ROK, f"{day:%d.%m.%Y}" if day else BLANK)


def swap(text: str, old: str, new: str) -> str:
    """Zameni ranije ubačen gotov tekst novim, a ono što je zaposleni sam dopisao ostavi."""
    if old and old in text:
        return text.replace(old, new, 1).strip()
    return "\n".join(x for x in (text.strip(), new) if x)


def burden_note(c: Any) -> str:
    """Čl. 59: u prvoj godini od isporuke pretpostavlja se da je nedostatak postojao, a suprotno dokazuje trgovac."""
    if c.module != "B2C" or c.purchase_date is None or c.received_at.date() > c.purchase_date + timedelta(days=365):
        return ""
    return ("Roba je kupljena pre manje od godinu dana: pretpostavlja se da je nedostatak postojao pri isporuci, a suprotno "
            "dokazuje trgovac (čl. 59). Uz odbijanje priložite nalaz.")
