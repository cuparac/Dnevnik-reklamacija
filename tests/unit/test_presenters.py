"""Formatiranje i unos u interfejsu: DD.MM.GGGG, RSD, srpski zapis brojeva, ćirilica, stanje rokova."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from reklamacije.apps.desktop.i18n import to_cyrillic
from reklamacije.apps.desktop.presenters import (
    deadline_state,
    fmt_date,
    fmt_deadline,
    fmt_money,
    fmt_quantity,
    fmt_timestamp,
    parse_date,
    parse_datetime,
    parse_decimal,
    parse_int,
)
from reklamacije.core.errors import ValidationError

TODAY = date(2026, 12, 6)


def test_date_format_and_parse():
    assert fmt_date(date(2026, 1, 7)) == "07.01.2026"
    assert fmt_date(None) == ""
    assert parse_date("07.01.2026") == date(2026, 1, 7)
    assert parse_date("7.1.2026.") == date(2026, 1, 7)  # tačka na kraju je uobičajena
    assert parse_date("", required=False) is None
    for bad in ("2026-01-07", "31.02.2026", "abc"):
        with pytest.raises(ValidationError, match="DD.MM.GGGG"):
            parse_date(bad)
    with pytest.raises(ValidationError):
        parse_date("  ")


def test_datetime_parse():
    assert parse_datetime("06.12.2026", "09:30") == datetime(2026, 12, 6, 9, 30)
    assert parse_datetime("06.12.2026", "") == datetime(2026, 12, 6, 0, 0)
    with pytest.raises(ValidationError, match="SS:MM"):
        parse_datetime("06.12.2026", "25:00")


def test_timestamp_is_utc_converted_to_local():
    utc_naive = datetime(2026, 12, 6, 22, 42)  # kako ga SQLite vraća
    expected = utc_naive.replace(tzinfo=UTC).astimezone().strftime("%d.%m.%Y %H:%M")
    assert fmt_timestamp(utc_naive) == expected
    assert fmt_timestamp(utc_naive.replace(tzinfo=UTC)) == expected
    assert fmt_timestamp(None) == ""


@pytest.mark.parametrize(("text", "value"), [
    ("1.234,50", Decimal("1234.50")), ("1234,5", Decimal("1234.5")), ("1234.5", Decimal("1234.5")),
    ("1 234,00 RSD", Decimal("1234.00")), ("0", Decimal("0")),
])
def test_decimal_serbian_notation(text, value):
    assert parse_decimal(text, "Cena") == value


def test_decimal_rejects_garbage():
    assert parse_decimal("", "Cena") is None
    for bad in ("abc", "NaN", "Infinity"):
        with pytest.raises(ValidationError):
            parse_decimal(bad, "Cena")
    with pytest.raises(ValidationError):
        parse_decimal("", "Količina", required=True)


def test_int_parse_limits():
    assert parse_int("15", "Rok", minimum=1, maximum=365) == 15
    assert parse_int("", "Rok") is None
    for bad in ("-1", "1,5", "x"):
        with pytest.raises(ValidationError):
            parse_int(bad, "Rok")
    with pytest.raises(ValidationError, match="od 1 do 365"):
        parse_int("366", "Rok", minimum=1, maximum=365)


def test_money_and_quantity():
    assert fmt_money(Decimal("1234.5")) == "1.234,50 RSD"
    assert fmt_money(Decimal("1234567.891")) == "1.234.567,89 RSD"
    assert fmt_money(None) == ""
    assert fmt_quantity(Decimal("2.500")) == "2,5"
    assert fmt_quantity(Decimal("3")) == "3"


def test_deadline_state():
    assert deadline_state(None, False, TODAY) == ""
    assert deadline_state(TODAY - timedelta(days=1), True, TODAY) == "ispunjen"
    assert deadline_state(TODAY - timedelta(days=1), False, TODAY) == "istekao"
    assert deadline_state(TODAY, False, TODAY) == "danas"
    assert deadline_state(TODAY + timedelta(days=3), False, TODAY) == "uskoro"
    assert deadline_state(TODAY + timedelta(days=4), False, TODAY) == "u_roku"
    assert fmt_deadline(TODAY, False, TODAY) == "06.12.2026 (DANAS)"
    assert fmt_deadline(TODAY + timedelta(days=10), False, TODAY) == "16.12.2026"


def test_cyrillic_transliteration():
    assert to_cyrillic("Reklamacija primljena") == "Рекламација примљена"
    assert to_cyrillic("Ljubljana, NJEGOŠ, džep, Đorđe, Ćuprija") == "Љубљана, ЊЕГОШ, џеп, Ђорђе, Ћуприја"
    assert to_cyrillic("PIB 123, e-mail") == "ПИБ 123, е-маил"
