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
    parse_int,
)
from reklamacije.core.errors import ValidationError
from reklamacije.core.text import parse_number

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
    ("12.500", Decimal("12500")), ("1.234.567", Decimal("1234567")), ("12.50", Decimal("12.50")), ("0.500", Decimal("0.500")),
])
def test_decimal_serbian_notation(text, value):
    assert parse_number(text, "Cena", price=True) == value


def test_decimal_rejects_garbage():
    assert parse_number("", "Cena") is None
    assert parse_number("1.500", "Količina") == Decimal("1.5")  # samo kod cene je tačka za hiljade
    for bad in ("abc", "NaN", "Infinity"):
        with pytest.raises(ValidationError):
            parse_number(bad, "Cena")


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


def test_auto_date_inserts_dots_while_typing():
    """ADR-025: korisnik kuca samo cifre, tačke se dodaju same."""
    from reklamacije.apps.desktop.presenters import auto_date, fmt_decimal

    assert auto_date("0") == "0"
    assert auto_date("07") == "07."
    assert auto_date("0712") == "07.12."
    assert auto_date("07122026") == "07.12.2026"
    assert auto_date("071220261") == "07.12.2026"  # najviše 4 cifre godine
    assert auto_date("7.") == "07."  # separator posle jedne cifre dopunjava nulom
    assert auto_date("7/1/2026") == "07.01.2026"
    assert auto_date("07", growing=False) == "07"  # posle brisanja tačke ona se ne vraća
    assert parse_date("07122026") == date(2026, 12, 7)
    assert parse_date("7.12.26") == date(2026, 12, 7)
    with pytest.raises(ValidationError):
        parse_date("31.02.2026")
    assert fmt_decimal(Decimal("1234.5")) == "1234,50" and fmt_decimal(None) == ""


def test_short_digit_dates_recognized_and_padded():
    """Vlasnik: 71226 ili 7122026 → 07.12.2026 (dan i mesec uvek sa dve cifre)."""
    from reklamacije.apps.desktop.presenters import auto_date, normalize_date

    assert auto_date("71") == "07.1"
    assert auto_date("71226") == "07.12.26"
    assert auto_date("7122026") == "07.12.2026"
    assert auto_date("35") == "03.5"
    assert auto_date("0713") == "07.01.3"  # mesec 13 ne postoji → 01
    assert auto_date("1122026") == "11.02.2026"  # 11 je ispravan dan, 22 nije mesec
    for typed in ("71226", "7122026", "071226", "07122026", "7.12.26", "7.12.2026", "07.12.2026"):
        assert parse_date(typed) == date(2026, 12, 7), typed
        assert normalize_date(typed) == "07.12.2026", typed
    assert normalize_date("") == "" and normalize_date("31.02.2026") == "31.02.2026"  # neispravno ostaje vidljivo


def test_digits_only_dates_resolved_like_typed():
    """Vlasnik: 7125 → 07.01.2025 (tačke dodate pri kucanju bi dale 07.12.5)."""
    from reklamacije.apps.desktop.presenters import auto_date, digits_date_candidates, resolve_date_input

    assert auto_date("7125") == "07.12.5"  # pri kucanju se još ne zna da je 12 deo godine
    cases = {"7125": date(2025, 1, 7), "1225": date(2025, 2, 1), "12125": date(2025, 1, 12),
             "112025": date(2025, 1, 1), "7126": date(2026, 1, 7), "07125": date(2025, 1, 7),
             "3132025": date(2025, 3, 31), "71226": date(2026, 12, 7), "07012025": date(2025, 1, 7)}
    for typed, expected in cases.items():
        assert parse_date(typed) == expected, typed
        assert resolve_date_input(auto_date(typed), typed) == fmt_date(expected), typed
    assert parse_date("1122026") == date(2026, 2, 11)  # prikaz 11.02.2026 je ispravan i ostaje
    assert digits_date_candidates("11125") == [date(2025, 1, 11), date(2025, 11, 1)]
    with pytest.raises(ValidationError, match="11.01.2025 ili 01.11.2025|01.11.2025 ili 11.01.2025"):
        parse_date("11125")
    assert parse_date("3122") == date(2022, 1, 3)
    for bad in ("715", "3", "123456789", "3022"):  # 30.2. ne postoji
        with pytest.raises(ValidationError):
            parse_date(bad)
    assert resolve_date_input(auto_date("11125"), "11125") == auto_date("11125")  # ostaje da se ispravi
    assert resolve_date_input("7.1.25", "7.1.25") == "07.01.2025"



def test_time_typed_loosely():
    """Vreme bez dvotačke: 930 → 09:30, 9 → 09:00."""
    from datetime import time

    from reklamacije.apps.desktop.presenters import normalize_time, parse_time

    ok = {"9:30": time(9, 30), "09:30": time(9, 30), "9.30": time(9, 30), "9,30": time(9, 30),
          "930": time(9, 30), "0930": time(9, 30), "2359": time(23, 59), "9": time(9, 0), "14": time(14, 0),
          "9:": time(9, 0), "9h": time(9, 0), " 7 15 ": time(7, 15), "": time(0, 0)}
    for typed, expected in ok.items():
        assert parse_time(typed) == expected, typed
    for bad in ("24", "2460", "9:60", "12345", "ab", "9:5x", ":30"):
        with pytest.raises(ValidationError, match="SS:MM"):
            parse_time(bad)
    assert normalize_time("930") == "09:30" and normalize_time("25") == "25" and normalize_time("") == ""
    assert parse_datetime("06.12.2026", "930") == datetime(2026, 12, 6, 9, 30)


def test_audit_texts():
    import re
    from pathlib import Path

    from reklamacije.apps.desktop.presenters import AUDIT_LABELS, audit_action, audit_detail, audit_period, audit_who

    assert audit_action("reklamacija.kreirana") == "Uneta reklamacija"
    assert audit_action("nova.aktivnost") == "nova.aktivnost"  # noviji server: prikazuje se kako je zapisano
    assert audit_who("Prodavnica Centar", "Marko") == "Prodavnica Centar (Marko)"
    assert audit_who("", None) == "—"
    assert audit_detail("reklamacija.status", {"staro": "primljena", "novo": "u_obradi"}) == "Primljena → U obradi"
    assert audit_detail("dokument.izdat", {"vrsta": "potvrda_prijema"}) == "Potvrda o prijemu reklamacije"
    assert audit_detail("prilog.dodat", {"reklamacija": "x"}) == ""
    since, until = audit_period(date(2026, 12, 1), date(2026, 12, 20))
    assert since.tzinfo is not None and (until - since).days == 20
    with pytest.raises(ValidationError):
        audit_period(date(2026, 12, 2), date(2026, 12, 1))
    # svaka aktivnost koju program upisuje ima razumljiv naziv
    src = Path(__file__).parents[2] / "src" / "reklamacije"
    code = "\n".join(p.read_text(encoding="utf-8") for p in src.rglob("*.py"))
    written = set(re.findall(r'action="([a-z_]+\.[a-z_]+|odjava)"', code))
    written |= {f"reklamacija.{n}" for n in re.findall(r'self\._event\(ctx, complaint_id, "([a-z_]+)"', code)}
    written |= set(re.findall(r'action = "([a-z_]+\.[a-z_]+)"', code))
    written |= set(re.findall(r'row, action = self\._item\(s, c, item_id\), "([a-z_]+\.[a-z_]+)"', code))
    assert written and not written - set(AUDIT_LABELS), sorted(written - set(AUDIT_LABELS))
