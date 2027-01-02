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
    assert add_days(date(2026, 12, 4), shifted) == date(2026, 12, 12)  # subota ostaje (ADR-046)
    assert add_days(date(2026, 12, 5), shifted) == date(2026, 12, 14)  # nedelja → ponedeljak
    assert add_days(date(2026, 12, 4), shifted, {date(2026, 12, 12)}) == date(2026, 12, 14)  # praznik u subotu
    assert add_days(date(2026, 12, 5), shifted, {date(2026, 12, 14)}) == date(2026, 12, 15)  # i ponedeljak praznik


def test_shift_applies_once_after_stall():
    odg, res, izj = (Rule(r.code, r.kind, r.days, shift_if_nonworking=True) for r in (ODG, RES, IZJ))
    # osnovni rok je nedelja 20.12, zastoj 1 dan → ponedeljak 21.12 (ne utorak)
    t = ComplaintTimeline(date(2026, 12, 5), response_delivered=date(2026, 12, 9),
                          consumer_reply_received=date(2026, 12, 10))
    assert compute(t, odg, res, izj).resolution_due == date(2026, 12, 21)
    # osnovni rok je petak 18.12, zastoj 2 dana → nedelja 20.12 → ponedeljak 21.12
    t = ComplaintTimeline(date(2026, 12, 3), response_delivered=date(2026, 12, 8),
                          consumer_reply_received=date(2026, 12, 10))
    assert compute(t, odg, res, izj).resolution_due == date(2026, 12, 21)


def test_shifted_reply_deadline_does_not_prolong_stall():
    res, izj = (Rule(r.code, r.kind, r.days, shift_if_nonworking=True) for r in (RES, IZJ))
    # odgovor primljen u četvrtak 10.12: rok za izjašnjenje nedelja 13.12 → ponedeljak 14.12; zastoj ostaje 3 dana
    d = compute(ComplaintTimeline(date(2026, 12, 7), response_delivered=date(2026, 12, 10)), ODG, res, izj)
    assert (d.consumer_reply_due, d.stall_days, d.resolution_due) == (date(2026, 12, 14), 3, date(2026, 12, 25))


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
    d = compute(t, ODG, RES, IZJ)
    assert d.stall_days == 3  # najviše 3 dana roka za izjašnjenje
    assert d.resolution_due == date(2026, 12, 25)
    assert any(a.startswith("N4") for a in d.assumptions)


def test_late_reply_does_not_prolong_stall():
    def due(reply, rule=IZJ):
        d = compute(ComplaintTimeline(date(2026, 12, 7), date(2026, 12, 10), reply), ODG, RES, rule)
        return d.stall_days, d.resolution_due

    assert due(date(2026, 12, 13)) == (3, date(2026, 12, 25))  # poslednji dan roka
    assert due(date(2026, 12, 14)) == (3, date(2026, 12, 25))  # dan kasnije
    assert due(date(2026, 12, 22)) == (3, date(2026, 12, 25))
    # rok za izjašnjenje pomeren sa nedelje na ponedeljak: izjašnjenje u ponedeljak je na vreme
    shifted = Rule("IZJ", DeadlineKind.IZJASNJENJE, 3, shift_if_nonworking=True)
    assert due(date(2026, 12, 14), shifted) == (4, date(2026, 12, 26))
    assert due(date(2026, 12, 15), shifted) == (3, date(2026, 12, 25))


def test_extension_overrides_resolution_due():
    t = ComplaintTimeline(date(2026, 12, 7), extension_until=date(2027, 1, 15))
    assert compute(t, ODG, RES, IZJ).resolution_due == date(2027, 1, 15)


def test_resolved_on_receipt_has_no_response_deadline():
    d = compute(ComplaintTimeline(date(2026, 12, 7), resolved_on_receipt=True), ODG, RES, IZJ)
    assert d.response_due is None


def test_rules_needing_legal_review_are_flagged():
    d = compute(ComplaintTimeline(date(2026, 12, 7)), ODG, RES, IZJ)
    assert any("pravnu proveru" in a for a in d.assumptions)
