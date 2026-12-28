"""Prikaz i unos podataka u interfejsu – bez wx-a, da bi se testiralo.

Datum DD.MM.YYYY, valuta RSD, srpski nazivi šifarnika.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation

from reklamacije.core.complaints.labels import (  # noqa: F401 – ponovni izvoz za ekrane
    CATEGORY_LABELS, DAY_TYPE_LABELS, DEADLINE_LABELS, DECISION_LABELS, DELIVERY_LABELS, RECEIPT_LABELS,
    REQUEST_LABELS,
)
from reklamacije.core.complaints.lists import status_name
from reklamacije.core.complaints.status import Status
from reklamacije.core.errors import ValidationError
from reklamacije.core.security.permissions import (
    ROLE_ACTIONS, ROLE_LABELS, Action, Role,
)
from reklamacije.core.services.audit import AccessEntry
from reklamacije.infrastructure.diagnostics import fmt_time_left  # noqa: F401 – ponovni izvoz za ekrane


def role_text(role: Role, actions: frozenset[Action] | None) -> str:
    """Šablon u spisku korisnika; prilagođena prava se posebno označavaju."""
    label = ROLE_LABELS[role]
    if actions is None or actions | {Action.VIEW} == ROLE_ACTIONS[role]:
        return label
    return f"{label} – prilagođeno"

# Boje statusa (pozadina, tekst) – heksadecimalno, da ih koristi i GUI i dokumenti.
STATUS_COLORS: dict[Status, tuple[str, str]] = {
    Status.PRIMLJENA: ("#DBEAFE", "#1E40AF"),
    Status.CEKA_PREGLED: ("#E0E7FF", "#3730A3"),
    Status.U_OBRADI: ("#FEF3C7", "#92400E"),
    Status.CEKA_DOKUMENTACIJU: ("#FFEDD5", "#9A3412"),
    Status.CEKA_IZJASNJENJE: ("#FFEDD5", "#9A3412"),
    Status.PRIHVACENA: ("#DCFCE7", "#166534"),
    Status.DELIMICNO_PRIHVACENA: ("#ECFCCB", "#3F6212"),
    Status.ODBIJENA: ("#FEE2E2", "#991B1B"),
    Status.CEKA_REALIZACIJU: ("#CCFBF1", "#115E59"),
    Status.REALIZOVANA: ("#D1FAE5", "#065F46"),
    Status.ZATVORENA: ("#E5E7EB", "#374151"),
    Status.STORNIRANA: ("#F3F4F6", "#4B5563"),
}

BACKUP_LABELS = {"rucno": "ručna", "auto": "automatska", "pre-nadogradnje": "pre nadogradnje", "pre-uvoza": "pre uvoza",
                 "pre-reseta": "pre reseta", "pre-prelaska": "pre prelaska na server"}


def status_label(value: str) -> str:
    return status_name(value)


def fmt_date(d: date | datetime | None) -> str:
    return "" if d is None else d.strftime("%d.%m.%Y")


def fmt_datetime(d: datetime | None) -> str:
    if d is None:
        return ""
    if d.tzinfo is not None:
        d = d.astimezone()
    return d.strftime("%d.%m.%Y %H:%M")


def fmt_timestamp(d: datetime | None) -> str:
    """Sistemsko vreme (istorija, audit, prilozi) čuva se u UTC; SQLite ga vraća bez zone.

    Vreme prijema reklamacije je, za razliku od ovoga, lokalno poslovno vreme (``fmt_datetime``).
    """
    if d is None:
        return ""
    if d.tzinfo is None:
        d = d.replace(tzinfo=UTC)
    return d.astimezone().strftime("%d.%m.%Y %H:%M")


DATE_SEPARATORS = ".,/- "


def auto_date(text: str, growing: bool = True) -> str:
    """Dok korisnik kuca datum: same se dodaju tačke (``07122026`` → ``07.12.2026``, ``7.12.`` → ``07.12.``).

    ``growing`` = tekst je upravo produžen; pri brisanju se tačka ne dodaje ponovo (da bi brisanje radilo).
    Korisnikov separator (tačka, zarez, kosa crta…) posle jedne cifre dopunjava dan/mesec nulom.
    """
    parts = [""]
    for ch in text:
        if ch.isdigit():
            # „71…“ ne može biti dan (> 31), „…13“ ne može biti mesec (> 12): prethodna cifra je
            # ceo dan/mesec, dopunjava se nulom (71226 → 07.12.26, 7122026 → 07.12.2026)
            limit = 31 if len(parts) == 1 else 12
            if len(parts) < 3 and len(parts[-1]) == 1 and int(parts[-1] + ch) > limit:
                parts[-1] = parts[-1].zfill(2)
                parts.append("")
            if len(parts) < 3 and len(parts[-1]) == 2:
                parts.append("")
            if len(parts) == 3 and len(parts[-1]) == 4:
                break
            parts[-1] += ch
        elif ch in DATE_SEPARATORS and parts[-1] and len(parts) < 3:
            parts[-1] = parts[-1].zfill(2)
            parts.append("")
        elif ch in DATE_SEPARATORS and len(parts) == 3 and parts[-1]:
            break  # posle godine nema ničega (npr. „2026-01-07“ nije DD.MM.GGGG)
    out = ".".join(parts)
    if growing and len(parts) < 3 and len(parts[-1]) == 2:
        out += "."
    return out


def digits_date_candidates(digits: str) -> list[date]:
    """Svi ispravni datumi koje mogu značiti same cifre: dan i mesec po 1–2 cifre, godina 2 ili 4
    (``7125`` → 7.1.25; ``11125`` → 1.11.25 i 11.1.25)."""
    found: set[date] = set()
    for dl in (1, 2):
        for ml in (1, 2):
            yl = len(digits) - dl - ml
            if yl not in (2, 4):
                continue
            d, m, y = int(digits[:dl]), int(digits[dl:dl + ml]), int(digits[dl + ml:])
            year = 2000 + y if yl == 2 else y
            if not 1900 <= year <= 2099:
                continue
            try:
                found.add(date(year, m, d))
            except ValueError:
                continue
    return sorted(found)


def _parse_digits(digits: str, field: str) -> date | None:
    options = digits_date_candidates(digits)
    if len(options) == 1:
        return options[0]
    if len(options) > 1:
        raise ValidationError(f"{field}: „{digits}“ može biti {' ili '.join(fmt_date(o) for o in options)} – "
                              "unesite datum sa tačkama (npr. 1.11.25).")
    return None


def parse_date(text: str, field: str = "Datum", required: bool = True) -> date | None:
    try:
        return _parse_date(text, field, required)
    except ValidationError:
        raw = text.strip()
        if raw.isdigit():  # same cifre koje tačke dodate pri kucanju ne objašnjavaju (7125 → 07.01.2025)
            found = _parse_digits(raw, field)
            if found is not None:
                return found
        raise


def resolve_date_input(shown: str, typed: str) -> str:
    """Polje za datum pri napuštanju/čuvanju: prikaz sa tačkama dodatim pri kucanju, ili – ako on nije
    ispravan datum – ono što je korisnik stvarno otkucao (samo cifre, npr. ``7125`` → 07.01.2025).
    Neispravno ostaje kakvo jeste (greška se javlja pri čuvanju)."""
    for candidate in (shown, typed):
        try:
            d = parse_date(candidate, required=False)
        except ValidationError:
            continue
        return fmt_date(d)
    return shown


def _parse_date(text: str, field: str, required: bool) -> date | None:
    t = auto_date(text.strip(), growing=False).rstrip(".")
    if not t:
        if required:
            raise ValidationError(f"{field}: unesite datum (DD.MM.GGGG).")
        return None
    day, _sep, rest = t.partition(".")
    month, _sep, year = rest.partition(".")
    if len(year) == 2:  # 07.12.26 → 2026
        t = f"{day}.{month}.20{year}"
    elif len(year) != 4:
        raise ValidationError(f"{field}: datum mora biti u obliku DD.MM.GGGG (npr. 07.12.2026).")
    try:
        d = datetime.strptime(t, "%d.%m.%Y").date()
    except ValueError:
        raise ValidationError(f"{field}: datum mora biti u obliku DD.MM.GGGG (npr. 07.12.2026).") from None
    if not 1900 <= d.year <= 2099:  # greška u kucanju (npr. 12.03.4567)
        raise ValidationError(f"{field}: proverite godinu ({d.year}).")
    return d


def normalize_date(text: str) -> str:
    """Pun oblik DD.MM.GGGG kada korisnik napusti polje (7.12.26 → 07.12.2026); neispravan unos ostaje
    kakav jeste, da bi ga korisnik video i ispravio (greška se javlja pri čuvanju)."""
    try:
        d = parse_date(text, required=False)
    except ValidationError:
        return text
    return fmt_date(d)


def parse_datetime(date_text: str, time_text: str, field: str = "Datum prijema") -> datetime:
    d = parse_date(date_text, field)
    assert d is not None
    return datetime.combine(d, parse_time(time_text, field))


TIME_SEPARATORS = ":.,h "


def parse_time(text: str, field: str = "Vreme") -> time:
    """Vreme kako se kuca: ``9:30``, ``9.30``, ``9,30``, ``930``, ``0930``, ``9`` (pun sat); prazno = 00:00."""
    t = text.strip().lower()
    if not t:
        return time(0, 0)
    sep = next((s for s in TIME_SEPARATORS if s in t), None)
    if sep is not None:
        h, _s, m = t.partition(sep)
        m = m.strip() or "0"
    elif t.isdigit() and len(t) <= 2:
        h, m = t, "0"
    elif t.isdigit() and len(t) in (3, 4):
        h, m = t[:-2], t[-2:]
    else:
        h = m = ""
    if not (h.strip().isdigit() and m.isdigit() and len(m) <= 2 and int(h) < 24 and int(m) < 60):
        raise ValidationError(f"{field}: vreme mora biti u obliku SS:MM (npr. 09:30).")
    return time(int(h), int(m))


def normalize_time(text: str) -> str:
    """Pun oblik SS:MM kad korisnik napusti polje (930 → 09:30); neispravno ostaje vidljivo."""
    if not text.strip():
        return text
    try:
        return parse_time(text).strftime("%H:%M")
    except ValidationError:
        return text


def parse_decimal(text: str, field: str, required: bool = False) -> Decimal | None:
    """Prihvata srpski zapis: 1.234,50 ili 1234,5 ili 1234.5."""
    t = text.strip().replace(" ", "").replace("RSD", "")
    if not t:
        if required:
            raise ValidationError(f"{field}: unesite broj.")
        return None
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    try:
        value = Decimal(t)
    except InvalidOperation:
        raise ValidationError(f"{field}: neispravan broj.") from None
    if not value.is_finite():
        raise ValidationError(f"{field}: neispravan broj.")
    return value


def parse_int(text: str, field: str, *, required: bool = False, minimum: int | None = None,
              maximum: int | None = None) -> int | None:
    t = text.strip()
    if not t:
        if required:
            raise ValidationError(f"{field}: unesite broj.")
        return None
    if not t.isdigit():
        raise ValidationError(f"{field}: dozvoljene su samo cifre.")
    v = int(t)
    if (minimum is not None and v < minimum) or (maximum is not None and v > maximum):
        raise ValidationError(f"{field}: dozvoljeno je od {minimum} do {maximum}.")
    return v


def fmt_money(value: Decimal | None) -> str:
    if value is None:
        return ""
    q = f"{value:,.2f}"  # 1,234.50
    return q.replace(",", " ").replace(".", ",").replace(" ", ".") + " RSD"


def year_choices(found: list[int]) -> list[int | None]:
    """Izbor godine: samo godine u kojima ima reklamacija (od najnovije), pa „Sve godine“ (None).

    Bez ijedne reklamacije – samo „Sve godine“; nova godina se pojavi sa prvom reklamacijom u njoj."""
    return [*sorted(set(found), reverse=True), None]


def other_years_text(n: int) -> str:
    if n <= 0:
        return ""
    word = "otvorena reklamacija" if n % 10 == 1 and n % 100 != 11 else "otvorenih reklamacija"
    if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14):
        word = "otvorene reklamacije"
    return f"Pažnja: u drugim godinama ima još {n} {word} – izaberite „Sve godine“ ili tu godinu."


def fmt_size(n: int) -> str:
    """Veličina fajla: 820 KB, 12,4 MB, 3,1 GB."""
    if n < 1024 * 1024:
        return f"{max(0, n) // 1024} KB"
    if n < 1024 ** 3:
        return f"{n / 1024 ** 2:.1f} MB".replace(".", ",")
    return f"{n / 1024 ** 3:.1f} GB".replace(".", ",")


def fmt_decimal(value: Decimal | None) -> str:
    """Iznos za polje za unos (bez „RSD“ i bez tačke za hiljade): 1234,50."""
    if value is None:
        return ""
    return f"{value:.2f}".replace(".", ",")


def fmt_quantity(value: Decimal) -> str:
    s = format(value.normalize(), "f")
    return s.replace(".", ",")


def deadline_state(due: date | None, done: bool, today: date, soon_days: int = 3) -> str:
    """'' (nema roka) | ispunjen | istekao | danas | uskoro | u_roku"""
    if due is None:
        return ""
    if done:
        return "ispunjen"
    if due < today:
        return "istekao"
    if due == today:
        return "danas"
    if (due - today).days <= soon_days:
        return "uskoro"
    return "u_roku"


DEADLINE_STATE_TEXT = {"ispunjen": "ispunjen", "istekao": "ISTEKAO", "danas": "DANAS",
                       "uskoro": "uskoro", "u_roku": "", "": ""}


def fmt_deadline(due: date | None, done: bool, today: date) -> str:
    if due is None:
        return ""
    state = DEADLINE_STATE_TEXT[deadline_state(due, done, today)]
    return f"{fmt_date(due)} ({state})" if state else fmt_date(due)


def default_received_time(now: datetime) -> tuple[str, str]:
    local = now.astimezone() if now.tzinfo else now
    return local.strftime("%d.%m.%Y"), local.strftime("%H:%M")


def start_of_day(d: date) -> datetime:
    return datetime.combine(d, time.min)


PERIOD_PRESETS = {"ova_godina": "Ova godina", "prosla_godina": "Prošla godina", "ovaj_mesec": "Ovaj mesec",
                  "prosli_mesec": "Prošli mesec", "proizvoljno": "Proizvoljan period"}


def period_preset(key: str, today: date) -> tuple[date, date] | None:
    """Brzi izbor perioda izveštaja; ``None`` za proizvoljan period."""
    if key == "ova_godina":
        return date(today.year, 1, 1), today
    if key == "prosla_godina":
        return date(today.year - 1, 1, 1), date(today.year - 1, 12, 31)
    if key == "ovaj_mesec":
        return today.replace(day=1), today
    if key == "prosli_mesec":
        end = today.replace(day=1) - timedelta(days=1)
        return end.replace(day=1), end
    return None


def device_code_message(code: str, urls: list[str]) -> tuple[str, str]:
    """Poruka sa kodom za novi računar (mejl ili nalepljen tekst): kod, adresa i port – bez otiska
    sertifikata (otisak se proverava drugim putem, inače bi lažna poruka mogla podmetnuti i lažan otisak)."""
    from urllib.parse import urlsplit

    lines = [f"Kod za povezivanje računara sa serverom Dnevnika reklamacija: {code}",
             "Kod važi 24 sata i može se iskoristiti jednom.", ""]
    for i, url in enumerate(urls):
        parts = urlsplit(url)
        label = "Adresa servera" if i == 0 else "Rezervna adresa"
        lines.append(f"{label}: {parts.hostname}   Port: {parts.port or 443}")
    lines += ["", "Na novom računaru: prvo pokretanje programa → „Sa serverom firme…“ → „kod računara (od "
              "administratora firme)“.",
              "Otisak sertifikata proverite sa administratorom drugim putem (telefonom ili sa servera), "
              "ne iz ove poruke."]
    return "Dnevnik reklamacija – kod za novi računar", "\n".join(lines)


def phone_code_message(code: str, address: str, app: bool = False) -> tuple[str, str]:
    """Poruka sa kodom za rad u pregledaču, na telefonu ili računaru (ADR-050), ili za aplikaciju (ADR-054)."""
    place = address or "adresu koju ste dobili od administratora"
    if app:
        return "Dnevnik reklamacija – kod za aplikaciju", "\n".join([
            f"Kod za aplikaciju Dnevnik reklamacija na Android telefonu: {code}",
            "Kod važi 24 sata i može se iskoristiti jednom.", "",
            f"U aplikaciji upišite adresu servera: {place.removesuffix('/telefon/')}",
            "Upišite naziv uređaja (npr. Prodavnica 1) i kod, pa se prijavite svojim nalogom."])
    return "Dnevnik reklamacija – kod za rad u pregledaču", "\n".join([
        f"Kod za Dnevnik reklamacija u pregledaču: {code}",
        "Kod važi 24 sata i može se iskoristiti jednom.", "",
        f"Na telefonu ili računaru, u pregledaču (Chrome, Edge, Safari…), otvorite: {place}",
        "Upišite naziv uređaja (npr. Prodavnica 1) i kod, pa se prijavite svojim nalogom."])


def mailto_link(subject: str, body: str, to: str = "") -> str:
    """Link koji otvara mejl program korisnika sa napisanom porukom (program sam ništa ne šalje)."""
    from urllib.parse import quote

    return f"mailto:{quote(to)}?subject={quote(subject)}&body={quote(body.replace(chr(10), chr(13) + chr(10)))}"


# ---------------------------------------------------------------- evidencija aktivnosti
AUDIT_LABELS = {
    "reklamacija.kreirana": "Uneta reklamacija", "reklamacija.izmenjena": "Izmenjeni podaci reklamacije",
    "reklamacija.status": "Promenjen status", "reklamacija.neposlata_uklonjena": "Uklonjena neposlata reklamacija",
    "reklamacija.potvrda_prijema": "Upisano izdavanje potvrde o prijemu",
    "reklamacija.odgovor_poslat": "Upisan odgovor potrošaču", "reklamacija.izjasnjenje_potrosaca": "Upisano izjašnjenje potrošača",
    "reklamacija.rok_produzen": "Produžen rok", "reklamacija.reklamacija_resena": "Reklamacija rešena",
    "reklamacija.pregled_poslato": "Roba poslata na pregled", "reklamacija.pregled_vraceno": "Roba vraćena sa pregleda",
    "reklamacija.poruka_kupcu": "Upisana poruka kupcu",
    "artikal.dodat": "Dodat artikal",
    "dokument.izdat": "Izdat dokument", "prilog.dodat": "Dodat prilog", "prilog.uklonjen": "Uklonjen prilog",
    "artikal.kreiran": "Dodat artikal", "artikal.izmenjen": "Izmenjen artikal", "artikal.obrisan": "Obrisan artikal",
    "artikal.vracen": "Vraćen obrisan artikal", "artikli.uvezeni": "Uvezeni artikli",
    "artikli.dodeljeni": "Artikli dodeljeni pravnom licu", "partner.kreiran": "Dodat partner",
    "partner.izmenjen": "Izmenjen partner", "partneri.uvezeni": "Uvezeni partneri",
    "partneri.dodeljeni": "Partneri dodeljeni pravnom licu", "dobavljac.kreiran": "Dodat dobavljač",
    "izvestaj.izvezen": "Izvezen izveštaj", "podaci.izvezeni": "Izvezeni podaci firme",
    "podaci.uvezeni": "Uvezeni podaci firme", "podaci.prebaceni_na_server": "Podaci prebačeni na server",
    "korisnik.kreiran": "Dodat korisnik", "korisnik.izmenjen": "Izmenjen korisnik",
    "korisnik.obrisan": "Obrisan korisnik", "korisnik.aktiviran": "Aktiviran korisnik",
    "korisnik.deaktiviran": "Deaktiviran korisnik", "korisnik.uloga_promenjena": "Promenjena uloga korisnika",
    "korisnik.ovlascenja_promenjena": "Promenjena ovlašćenja korisnika",
    "korisnik.lozinka_promenjena": "Promenjena lozinka", "korisnik.lozinka_postavljena": "Postavljena nova lozinka",
    "korisnik.prodavci": "Izmenjeni prodavci naloga", "prijava.uspesna": "Prijava", "odjava": "Odjava",
    "prijava.neuspesna": "Neuspešna prijava", "prijava.nalog_zakljucan": "Nalog zaključan (pogrešne lozinke)",
    "pravno_lice.kreirano": "Dodato pravno lice", "pravno_lice.izmenjeno": "Izmenjeno pravno lice",
    "pravno_lice.arhivirano": "Arhivirano pravno lice", "pravno_lice.delatnosti": "Izmenjene delatnosti",
    "pravno_lice.logo": "Postavljen logo", "pravno_lice.logo_uklonjen": "Uklonjen logo",
    "pravno_lice.sablon": "Izmenjen izgled dokumenata",
    "pravno_lice.sablon_podrazumevani": "Vraćen podrazumevani izgled dokumenata",
    "prodavnica.kreirana": "Dodata prodavnica", "prodavnica.izmenjena": "Izmenjena prodavnica",
    "prodavnica.racunar": "Određen računar za unos", "numeracija.izmenjena": "Izmenjena numeracija",
    "podesavanje.izmenjeno": "Izmenjeno podešavanje", "praznik.dodat": "Dodat praznik",
    "praznik.uklonjen": "Uklonjen praznik", "mejl.poslat": "Poslat mejl iz programa",
    "server.uredjaj_registrovan": "Povezan uređaj", "server.uredjaj_opozvan": "Opozvan uređaj",
    "server.kod_uredjaja": "Izdat kod za uređaj", "server.kod_prelaska": "Izdat kod za prelazak na server",
    "server.poziv_izdat": "Izdat poziv", "server.poziv_prihvacen": "Prihvaćen poziv",
    "server.firma_prebacena": "Firma prebačena na server", "podrska.pristup_odobren": "Odobren pristup podršci",
    "podrska.pristup_opozvan": "Opozvan pristup podršci", "program.nadogradnja": "Nadogradnja programa",
    "program.reset": "Brisanje probnih podataka", "backup.vracen": "Podaci vraćeni iz kopije",
    "instalacija.podesena": "Podešena instalacija", "platforma.firma_kreirana": "Firma otvorena na serveru",
    "platforma.status_firme": "Promenjen status firme na serveru", "platforma.vlasnik_kreiran": "Nalog vlasnika platforme",
    "prijava.vlasnik_spolja_odbijena": "Odbijena prijava vlasnika platforme",
}


def audit_action(action: str) -> str:
    """Razumljiv naziv aktivnosti; nepoznata (novija) aktivnost prikazuje se kako je zapisana."""
    return AUDIT_LABELS.get(action, action)


def audit_who(user_name: str, seller: str | None) -> str:
    """Nalog koji je radio; kod naloga prodavnice i izabrani prodavac (ADR-038)."""
    name = user_name or "—"
    return f"{name} ({seller})" if seller else name


def audit_detail(action: str, details: dict[str, object]) -> str:
    """Kratko objašnjenje iz zapisa (bez ličnih podataka): novi status, vrsta dokumenta, izveštaj."""
    from reklamacije.core.documents.templates import KINDS as DOC_KINDS

    if action == "reklamacija.status" and details.get("novo"):
        old = str(details.get("staro") or "")
        return (f"{status_label(old)} → " if old else "") + status_label(str(details["novo"]))
    if action == "dokument.izdat" and details.get("vrsta"):
        return DOC_KINDS.get(str(details["vrsta"]), str(details["vrsta"]))
    if action in ("server.uredjaj_registrovan", "server.uredjaj_opozvan", "server.kod_uredjaja"):
        from reklamacije.core.devices import PREFIX, kind_of

        return PREFIX[kind_of(details["vrsta"])] if details.get("vrsta") else ""
    if action == "izvestaj.izvezen":
        return " ".join(str(details[k]) for k in ("vrsta", "format") if details.get(k))
    return ""


ACCESS_EVENTS = {"prijava": "Uspešna prijava", "prijava_odbijena": "Odbijena prijava",
                 "uredjaj_povezan": "Povezan nov uređaj", "kod_odbijen": "Odbijen nov uređaj"}
ACCESS_REASONS = {
    "lozinka": "pogrešna lozinka", "nepoznat": "nepoznato korisničko ime", "zakljucan": "nalog je privremeno zaključan",
    "deaktiviran": "nalog je deaktiviran", "uredjaj": "uređaj nije odobren", "vrsta_uredjaja": "uređaj je odobren za drugi način rada",
    "druga_firma": "korisnik nije iz ove firme", "kod": "neispravan ili istekao kod",
    "kod_vrsta": "kod je za drugu vrstu uređaja",
}


def access_ip(ip: str) -> str:
    """IP adresa sa objašnjenjem odakle je."""
    import ipaddress

    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return "—"
    return f"{ip} ({'sam server' if a.is_loopback else 'lokalna mreža' if a.is_private else 'internet'})"


def access_row(e: AccessEntry) -> list[str]:
    """Red pregleda prijava: vreme, korisnik, šta se desilo, IP adresa, uređaj (ADR-053)."""
    from reklamacije.core.devices import DeviceKind, kind_of

    what: str = ACCESS_EVENTS.get(e.event, e.event)
    if e.reason:
        what += f" – {ACCESS_REASONS.get(e.reason, e.reason)}"
    if e.count > 1:
        what += f" ({e.count} puta, od {e.first_at.astimezone():%H:%M})"
    kinds = {DeviceKind.RACUNAR: "računar", DeviceKind.VEB: "veb", DeviceKind.APLIKACIJA: "mobilna aplikacija"}
    device = f"{e.device_name} ({kinds[kind_of(e.device_kind)]})" if e.device_kind else (
        f"{e.device_name} (nije odobren)" if e.device_name else "nepoznat")
    who = e.user_name or (f"nepoznato ime „{e.name_hint}“" if e.name_hint else "—")
    return [fmt_timestamp(e.last_at), who, what, access_ip(e.ip), device]


def audit_period(d_from: date, d_to: date) -> tuple[datetime, datetime]:
    """Period evidencije po lokalnim danima: od početka prvog do početka dana posle poslednjeg (sa zonom)."""
    if d_to < d_from:
        raise ValidationError("Kraj perioda je pre početka.")
    return (datetime.combine(d_from, time.min).astimezone(),
            datetime.combine(d_to + timedelta(days=1), time.min).astimezone())
