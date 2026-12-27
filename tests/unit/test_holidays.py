"""Neradni praznici po zakonu (ADR-058); datumi su provereni ručno prema čl. 1–3a zakona."""

from datetime import date

from reklamacije.core.deadlines.holidays import orthodox_easter, state_holidays


def test_easter():
    known = [date(2023, 4, 16), date(2024, 5, 5), date(2025, 4, 20), date(2026, 4, 12), date(2027, 5, 2), date(2028, 4, 16)]
    assert [orthodox_easter(d.year) for d in known] == known


def test_holidays_2027():
    days = state_holidays(2027)
    assert [f"{d:%d.%m}" for d in days] == ["01.01", "02.01", "07.01", "15.02", "16.02", "30.04", "01.05", "02.05", "03.05",
                                            "04.05", "11.11"]
    assert days[date(2027, 5, 2)] == "Praznik rada / Vaskrs"
    assert "nedelju" in days[date(2027, 5, 4)]  # 2. maj je nedelja, a 3. maj drugi dan Vaskrsa


def test_sunday_moves_only_state_holidays():
    days = state_holidays(2026)  # 15.02. je nedelja, 16.02. praznik – slobodan je i utorak
    assert date(2026, 2, 17) in days and date(2026, 11, 12) not in days
    assert date(2029, 1, 8) not in state_holidays(2029)  # Božić u nedelju se ne prenosi
    assert date(2026, 5, 9) not in days  # Dan pobede se praznuje radno
