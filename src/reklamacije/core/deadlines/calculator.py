"""Računanje rokova – čista funkcija, bez baze.

Pravila (broj dana, način računanja, period važenja) dolaze iz baze
(`legal_rules`) – ništa nije hardkodovano. Vidi docs/legal/ZAKONSKI-ROKOVI.md.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum


class DayType(StrEnum):
    CALENDAR = "calendar"
    WORKING = "working"


class DeadlineKind(StrEnum):
    ODGOVOR = "odgovor"
    RESAVANJE = "resavanje"
    IZJASNJENJE = "izjasnjenje"


@dataclass(frozen=True)
class Rule:
    code: str
    kind: DeadlineKind
    days: int
    day_type: DayType = DayType.CALENDAR
    # Dan događaja se ne računa; rok počinje narednog dana (pretpostavka N1).
    # Rok koji ističe u nedelju ili na praznik pomera se na prvi naredni radni dan (N3, ADR-046).
    shift_if_nonworking: bool = False
    requires_legal_review: bool = True


def is_working_day(d: date, holidays: frozenset[date]) -> bool:
    return d.weekday() < 5 and d not in holidays


def _shift(end: date, rule: Rule, holidays: frozenset[date]) -> date:
    """Subota se ne pomera dok pravnik ne potvrdi da je neradna – raniji rok je bezbedniji (ADR-046)."""
    if rule.shift_if_nonworking:
        while end.weekday() == 6 or end in holidays:
            end += timedelta(days=1)
    return end


def _last_day(start: date, rule: Rule, hol: frozenset[date]) -> date:
    if rule.day_type is DayType.CALENDAR:
        end = start + timedelta(days=rule.days)
    else:
        end, left = start, rule.days
        while left > 0:
            end += timedelta(days=1)
            if is_working_day(end, hol):
                left -= 1
    return end


def add_days(start: date, rule: Rule, holidays: Iterable[date] = ()) -> date:
    """Poslednji dan roka koji počinje dan posle ``start``."""
    hol = frozenset(holidays)
    return _shift(_last_day(start, rule, hol), rule, hol)


@dataclass(frozen=True)
class ComplaintTimeline:
    received: date
    response_delivered: date | None = None  # potrošač primio odgovor -> počinje zastoj
    consumer_reply_received: date | None = None  # trgovac primio izjašnjenje -> kraj zastoja
    extension_until: date | None = None  # produžen rok uz saglasnost (samo jednom)
    resolved_on_receipt: bool = False


@dataclass(frozen=True)
class Deadlines:
    response_due: date | None
    consumer_reply_due: date | None
    resolution_base_due: date
    stall_days: int
    resolution_due: date
    assumptions: tuple[str, ...]


def compute(
    t: ComplaintTimeline,
    response_rule: Rule | None,
    resolution_rule: Rule,
    reply_rule: Rule | None,
    holidays: Iterable[date] = (),
) -> Deadlines:
    hol = frozenset(holidays)
    notes: list[str] = []
    response_due = None
    if response_rule is not None and not t.resolved_on_receipt:
        response_due = add_days(t.received, response_rule, hol)
    base = add_days(t.received, resolution_rule, hol)

    reply_due = None
    stall = 0
    if t.response_delivered is not None and reply_rule is not None:
        reply_due = add_days(t.response_delivered, reply_rule, hol)
        if t.consumer_reply_received is not None and t.consumer_reply_received <= reply_due:
            stall_end = t.consumer_reply_received
        else:
            # N4: bez izjašnjenja u roku zastoj traje do isteka roka za izjašnjenje, i kada izjašnjenje stigne kasnije.
            # Dok to pravnik ne potvrdi, pomeranje tog roka zbog neradnog dana ne produžava zastoj (raniji rok za trgovca).
            # Upisan rok ne zavisi od današnjeg dana, jer se računa samo pri izmeni reklamacije (ADR-075).
            stall_end = _last_day(t.response_delivered, reply_rule, hol)
            notes.append("N4: potrošač se nije izjasnio u roku – zastoj se računa do isteka roka za izjašnjenje")
        stall = max(0, (stall_end - t.response_delivered).days)

    # Pomera se tek konačan rok (posle zastoja), ne i osnovni – inače bi se neradni dan računao dvaput.
    resolution_due = _shift(_last_day(t.received, resolution_rule, hol) + timedelta(days=stall),
                            resolution_rule, hol)
    if t.extension_until is not None:
        resolution_due = t.extension_until
        notes.append("Rok produžen uz saglasnost potrošača")
    for r in (response_rule, resolution_rule, reply_rule):
        if r is not None and r.requires_legal_review:
            notes.append(f"Pravilo {r.code} čeka pravnu proveru")
    return Deadlines(response_due, reply_due, base, stall, resolution_due, tuple(notes))
