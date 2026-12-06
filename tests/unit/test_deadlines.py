"""Očekivani rezultati su ručno izračunati prema čl. 63 ZZP 35/2026 (vidi docs/legal/ZAKONSKI-ROKOVI.md)."""

from datetime import date

from reklamacije.core.deadlines.calculator import (
    ComplaintTimeline, DayType, DeadlineKind, Rule, add_days, compute,
)

ODG = Rule("ODG", DeadlineKind.ODGOVOR, 8)
RES = Rule("RES", DeadlineKind.RESAVANJE, 15)
RES_TEH = Rule("RES_T", DeadlineKind.RESAVANJE, 30)
IZJ = Rule("IZJ", DeadlineKind.IZJASNJENJE, 3)


def test_calendar_days_start_next_day():
    assert add_days(date(2026, 12, 7), ODG) == date(2026, 12, 15)
    assert add_days(date(2026, 12, 7), RES) == date(2026, 12, 22)
    assert add_days(date(2026, 12, 7), RES_TEH) == date(2027, 1, 6)


def test_working_days_skip_weekend_and_holidays():
    r = Rule("W", DeadlineKind.ODGOVOR, 3, DayType.WORKING)
    assert add_days(date(2026, 12, 4), r) == date(2026, 12, 9)  # petak -> sreda
    assert add_days(date(2026, 12, 4), r, {date(2026, 12, 8)}) == date(2026, 12, 10)


def test_shift_if_nonworking_only_when_rule_says_so():
    assert add_days(date(2026, 12, 4), ODG) == date(2026, 12, 12)  # subota, bez pomeranja (N3)
    shifted = Rule("S", DeadlineKind.ODGOVOR, 8, shift_if_nonworking=True)
    assert add_days(date(2026, 12, 4), shifted) == date(2026, 12, 14)


def test_basic_b2c_deadlines():
    d = compute(ComplaintTimeline(date(2026, 12, 7)), ODG, RES, IZJ)
    assert (d.response_due, d.resolution_due, d.stall_days) == (date(2026, 12, 15), date(2026, 12, 22), 0)
    assert d.consumer_reply_due is None


def test_stall_between_delivery_and_consumer_reply():
    t = ComplaintTimeline(date(2026, 12, 7), response_delivered=date(2026, 12, 10),
                          consumer_reply_received=date(2026, 12, 12))
    d = compute(t, ODG, RES, IZJ)
    assert d.consumer_reply_due == date(2026, 12, 13)
    assert d.stall_days == 2
    assert d.resolution_due == date(2026, 12, 24)


def test_stall_without_reply_is_capped_by_reply_deadline():
    t = ComplaintTimeline(date(2026, 12, 7), response_delivered=date(2026, 12, 10))
    assert compute(t, ODG, RES, IZJ, today=date(2026, 12, 11)).stall_days == 1
    d = compute(t, ODG, RES, IZJ, today=date(2026, 12, 30))
    assert d.stall_days == 3  # najviše 3 dana roka za izjašnjenje
    assert d.resolution_due == date(2026, 12, 25)
    assert any(a.startswith("N4") for a in d.assumptions)


def test_extension_overrides_resolution_due():
    t = ComplaintTimeline(date(2026, 12, 7), extension_until=date(2027, 1, 15))
    assert compute(t, ODG, RES, IZJ).resolution_due == date(2027, 1, 15)


def test_resolved_on_receipt_has_no_response_deadline():
    d = compute(ComplaintTimeline(date(2026, 12, 7), resolved_on_receipt=True), ODG, RES, IZJ)
    assert d.response_due is None


def test_rules_needing_legal_review_are_flagged():
    d = compute(ComplaintTimeline(date(2026, 12, 7)), ODG, RES, IZJ)
    assert any("pravnu proveru" in a for a in d.assumptions)
