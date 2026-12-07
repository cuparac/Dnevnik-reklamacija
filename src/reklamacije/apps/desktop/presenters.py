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
from reklamacije.core.complaints.status import LABELS, Status
from reklamacije.core.errors import ValidationError
from reklamacije.core.security.permissions import Role

ROLE_LABELS = {Role.TENANT_ADMIN: "Administrator firme", Role.MANAGER: "Rukovodilac",
               Role.OPERATOR: "Operater", Role.READ_ONLY: "Samo pregled"}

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

BACKUP_LABELS = {"rucno": "ručna", "auto": "automatska", "pre-nadogradnje": "pre nadogradnje", "pre-uvoza": "pre uvoza"}


def status_label(value: str) -> str:
    try:
        return LABELS[Status(value)]
    except ValueError:
        return value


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


def parse_date(text: str, field: str = "Datum", required: bool = True) -> date | None:
    t = text.strip().rstrip(".")
    if not t:
        if required:
            raise ValidationError(f"{field}: unesite datum (DD.MM.GGGG).")
        return None
    try:
        return datetime.strptime(t, "%d.%m.%Y").date()
    except ValueError:
        raise ValidationError(f"{field}: datum mora biti u obliku DD.MM.GGGG (npr. 07.12.2026).") from None


def parse_datetime(date_text: str, time_text: str, field: str = "Datum prijema") -> datetime:
    d = parse_date(date_text, field)
    assert d is not None
    t = time_text.strip() or "00:00"
    try:
        tm = datetime.strptime(t, "%H:%M").time()
    except ValueError:
        raise ValidationError(f"{field}: vreme mora biti u obliku SS:MM (npr. 09:30).") from None
    return datetime.combine(d, tm)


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
