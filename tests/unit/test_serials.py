"""Više komada istog artikla sa različitim serijskim brojevima (ADR-026)."""

from decimal import Decimal

import pytest

from reklamacije.core.complaints.serials import display_serials, normalize_serials, split_serials
from reklamacije.core.errors import ValidationError


def test_split_keeps_spaces_inside_serial():
    assert split_serials("DOT 2322\nDOT 2422, A3; A4\n\n") == ["DOT 2322", "DOT 2422", "A3", "A4"]
    assert split_serials("") == [] and split_serials(None) == []


def test_normalize_checks_count_allows_repeats():
    assert normalize_serials("A1, A2", Decimal(4)) == "A1\nA2"  # manje brojeva od komada je dozvoljeno
    assert normalize_serials("A1\nA2\nA3\nA4", Decimal(4)) == "A1\nA2\nA3\nA4"
    with pytest.raises(ValidationError, match="količina je 3"):
        normalize_serials("A1\nA2\nA3\nA4", Decimal(3))
    assert normalize_serials("DOT 2322\nDOT 2322", Decimal(2)) == "DOT 2322\nDOT 2322"  # ista serija – dozvoljeno
    assert normalize_serials("A1\nA2", Decimal("1.5"))  # nije ceo broj komada (npr. litri) – bez provere broja
    assert display_serials("A1\nA2") == "A1, A2"
