"""Rokovi i podsetnici. Pravila se čitaju iz baze (legal_rules) – ništa nije hardkodovano."""

from __future__ import annotations

import uuid

from datetime import date, timedelta

from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from reklamacije.core.complaints.enums import Decision
from reklamacije.core.complaints.labels import legal_category
from reklamacije.core.complaints.status import FINAL
from reklamacije.core.deadlines.calculator import (
    ComplaintTimeline, DayType, DeadlineKind, Rule, add_days, compute,
)
from reklamacije.infrastructure.database.models import (
    AppMeta, Complaint, ComplaintDeadline, Holiday, LegalRule, Notification,
)

REMINDER_KEY = "podsetnik_dana_unapred"
DEFAULT_DAYS_BEFORE = 2


def _to_rule(r: LegalRule) -> Rule:
    return Rule(code=r.code, kind=DeadlineKind(r.kind), days=r.days, day_type=DayType(r.day_type),
                shift_if_nonworking=r.shift_if_nonworking, requires_legal_review=r.requires_legal_review)


def find_rule(s: Session, kind: DeadlineKind, module: str, category: str, on: date) -> Rule | None:
    rows = s.scalars(select(LegalRule).where(
        LegalRule.kind == kind.value, LegalRule.module == module, LegalRule.valid_from <= on,
        or_(LegalRule.valid_to.is_(None), LegalRule.valid_to >= on),
        or_(LegalRule.category == category, LegalRule.category.is_(None)))).all()
    if not rows:
        return None
    specific = [r for r in rows if r.category == category]
    return _to_rule((specific or rows)[0])


def holidays(s: Session) -> frozenset[date]:
    return frozenset(s.scalars(select(Holiday.day)))


def reminder_days(s: Session, tenant_id: uuid.UUID | None = None) -> int:
    from reklamacije.core.services.base import meta_key

    m = s.get(AppMeta, meta_key(s, REMINDER_KEY, tenant_id))
    return int(m.value) if m else DEFAULT_DAYS_BEFORE


def recompute(s: Session, c: Complaint) -> list[str]:
    """Izračuna i upiše rokove reklamacije i podsetnike. Vraća napomene/pretpostavke."""
    s.execute(delete(ComplaintDeadline).where(ComplaintDeadline.complaint_id == c.id))
    s.execute(delete(Notification).where(Notification.complaint_id == c.id))  # pročitano: notification_reads
    received = c.received_at.date()
    hol = holidays(s)
    due: dict[str, tuple[date, str | None, bool]] = {}
    notes: list[str] = []
    category = legal_category(c.goods_category)  # npr. guma → ostala roba (ADR-039)
    if c.module == "B2C":
        resp = find_rule(s, DeadlineKind.ODGOVOR, "B2C", category, received)
        reso = find_rule(s, DeadlineKind.RESAVANJE, "B2C", category, received)
        reply = find_rule(s, DeadlineKind.IZJASNJENJE, "B2C", category, received)
        if reso is None:
            notes.append("Za datum prijema ne postoji zakonsko pravilo u aplikaciji – rokove unesite ručno.")
        else:
            d = compute(ComplaintTimeline(received, c.response_delivered_at, c.consumer_reply_received_at,
                                          c.extension_until, c.resolved_on_receipt),
                        resp, reso, reply, hol)
            notes.extend(d.assumptions)
            review = any(r is not None and r.requires_legal_review for r in (resp, reso, reply))
            if d.response_due:
                due[DeadlineKind.ODGOVOR] = (d.response_due, resp.code if resp else None, review)
            due[DeadlineKind.RESAVANJE] = (d.resolution_due, reso.code, review)
            if d.consumer_reply_due:
                due[DeadlineKind.IZJASNJENJE] = (d.consumer_reply_due, reply.code if reply else None, review)
    else:  # B2B – samo ugovoreni rokovi
        dt = DayType(c.agreed_day_type or "calendar")
        for kind, days in ((DeadlineKind.ODGOVOR, c.agreed_response_days),
                           (DeadlineKind.RESAVANJE, c.agreed_resolution_days)):
            if days:
                rule = Rule(code="UGOVOR", kind=kind, days=days, day_type=dt, requires_legal_review=False)
                due[kind] = (add_days(received, rule, hol), "UGOVOR", False)
        if c.extension_until:  # i kada rok nije ugovoren: dogovoren datum se prati (ADR-078)
            due[DeadlineKind.RESAVANJE] = (c.extension_until, "UGOVOR", False)
        if not due:
            notes.append("Ugovorni rokovi nisu uneti za ovog partnera.")

    # odbijena reklamacija: posle odgovora nema šta da se rešava, pa se ne vodi kao zakasnela (ADR-078)
    rejected = c.response_sent_at if c.decision == Decision.ODBIJENA else None
    fulfilled = {DeadlineKind.ODGOVOR: c.response_sent_at, DeadlineKind.RESAVANJE: c.resolved_at or rejected,
                 DeadlineKind.IZJASNJENJE: c.consumer_reply_received_at}
    for kind, (d, code, review) in due.items():
        s.add(ComplaintDeadline(tenant_id=c.tenant_id, complaint_id=c.id, kind=str(kind), due_date=d,
                                rule_code=code, fulfilled_at=fulfilled.get(DeadlineKind(kind)),
                                requires_legal_review=review, note="; ".join(notes)[:2000]))
    if c.status not in FINAL:
        _reminders(s, c, due, fulfilled, received, reminder_days(s, c.tenant_id))
    return notes


def add_missing_reminders(s: Session, tenant_id: uuid.UUID) -> None:
    """Posle uvoza: podsetnici nisu deo izvoza, pa se prave iz uvezenih rokova (ADR-082). Rokovi se ne menjaju, da
    ponovljen uvoz istog fajla ne bi prijavio razlike."""
    before = reminder_days(s, tenant_id)
    for c in s.scalars(select(Complaint).where(
            Complaint.tenant_id == tenant_id, Complaint.status.not_in([f.value for f in FINAL]),
            Complaint.id.not_in(select(Notification.complaint_id).where(Notification.tenant_id == tenant_id)))).all():
        rows = s.scalars(select(ComplaintDeadline).where(ComplaintDeadline.complaint_id == c.id)).all()
        _reminders(s, c, {r.kind: (r.due_date, r.rule_code, r.requires_legal_review) for r in rows},
                   {DeadlineKind(r.kind): r.fulfilled_at for r in rows}, c.received_at.date(), before)


LABEL = {DeadlineKind.ODGOVOR: "odgovor", DeadlineKind.RESAVANJE: "rešavanje",
         DeadlineKind.IZJASNJENJE: "izjašnjenje potrošača"}


def _reminders(s: Session, c: Complaint, due: dict, fulfilled: dict, received: date,  # noqa: ANN001
               before: int) -> None:
    def add(kind: str, on: date, d: date, msg: str) -> None:
        s.add(Notification(tenant_id=c.tenant_id, complaint_id=c.id, kind=kind, remind_on=on,
                           due_date=d, message=f"{c.number_display}: {msg}"))

    add("prijem", received, received, "reklamacija primljena")
    for kind, (d, _code, _rev) in due.items():
        k = DeadlineKind(kind)
        if fulfilled.get(k) or k is DeadlineKind.IZJASNJENJE:
            continue
        label = LABEL[k]
        if before > 0 and d - timedelta(days=before) > received:
            add(f"{k}_uskoro", d - timedelta(days=before), d, f"rok za {label} ističe {d:%d.%m.%Y}")
        add(f"{k}_danas", d, d, f"danas ističe rok za {label}")
        add(f"{k}_istekao", d + timedelta(days=1), d, f"istekao rok za {label} ({d:%d.%m.%Y})")
