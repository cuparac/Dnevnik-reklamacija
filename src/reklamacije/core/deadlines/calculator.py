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
    shift_if_nonworking: bool = False
    requires_legal_review: bool = True


def is_working_day(d: date, holidays: frozenset[date]) -> bool:
    return d.weekday() < 5 and d not in holidays


def add_days(start: date, rule: Rule, holidays: Iterable[date] = ()) -> date:
    """Poslednji dan roka koji počinje dan posle ``start``."""
    hol = frozenset(holidays)
    if rule.day_type is DayType.CALENDAR:
        end = start + timedelta(days=rule.days)
    else:
        end, left = start, rule.days
        while left > 0:
            end += timedelta(days=1)
            if is_working_day(end, hol):
                left -= 1
    if rule.shift_if_nonworking:
        while not is_working_day(end, hol):
            end += timedelta(days=1)
    return end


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
    today: date | None = None,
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
        if t.consumer_reply_received is not None:
            stall_end = t.consumer_reply_received
        else:
            # N4: bez izjašnjenja zastoj traje najduže do isteka roka za izjašnjenje.
            stall_end = min(reply_due, today) if today else reply_due
            notes.append("N4: potrošač se nije izjasnio – zastoj se računa do isteka roka za izjašnjenje")
        stall = max(0, (stall_end - t.response_delivered).days)

    resolution_due = base + timedelta(days=stall)
    if t.extension_until is not None:
        resolution_due = t.extension_until
        notes.append("Rok produžen uz saglasnost potrošača")
    for r in (response_rule, resolution_rule, reply_rule):
        if r is not None and r.requires_legal_review:
            notes.append(f"Pravilo {r.code} čeka pravnu proveru")
    return Deadlines(response_due, reply_due, base, stall, resolution_due, tuple(notes))
