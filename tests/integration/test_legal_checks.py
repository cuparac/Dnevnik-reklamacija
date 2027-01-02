"""Provere po Zakonu o zaštiti potrošača (ADR-067)."""

from datetime import UTC, date, datetime
from types import SimpleNamespace

import pytest

from integration.test_complaints import b2b, b2c
from reklamacije.core.complaints import checks, replies
from reklamacije.core.complaints.enums import ConsumerRequest, Decision, Module, ReceiptMethod
from reklamacije.core.complaints.status import Status
from reklamacije.core.errors import PermissionDenied, ValidationError
from reklamacije.core.security.permissions import Role
from reklamacije.core.services import deadlines
from reklamacije.core.services.complaints import SearchFilter
from reklamacije.core.services.documents import DocumentService
from reklamacije.core.services.reports import ReportFilter
from reklamacije.infrastructure.database.models import Complaint

DAY = date(2026, 12, 7)  # dan prijema i današnji dan u testovima


def answer(world, cid, **kw):
    kw = {"sent_on": DAY, "delivered_on": DAY, "decision": Decision.PRIHVACENA, "proposed_resolution": "Opravka do 15.12.2026."} | kw
    world.svc["complaints"].record_response(world.admin, cid, **kw)


def test_resolved_on_receipt_only_in_person(world):
    with pytest.raises(ValidationError, match="lično"):
        b2c(world, receipt_method=ReceiptMethod.TELEFON, resolved_on_receipt=True)
    assert b2c(world, receipt_method=ReceiptMethod.LICNO, resolved_on_receipt=True).number
    with pytest.raises(ValidationError, match="kupovine"):
        b2c(world, purchase_date=date(2026, 12, 8))


def test_rejected_complaint_needs_answer_before_closing(world):
    cs = world.svc["complaints"]
    cid = b2c(world).complaint_id
    cs.change_status(world.admin, cid, Status.ODBIJENA)
    with pytest.raises(ValidationError, match="odgovor kupcu"):
        cs.change_status(world.admin, cid, Status.ZATVORENA)
    answer(world, cid, decision=Decision.ODBIJENA, decision_reason="Mehaničko oštećenje.")
    cs.change_status(world.admin, cid, Status.ZATVORENA)
    firm = b2b(world).complaint_id  # na firme se zakon ne primenjuje
    cs.change_status(world.admin, firm, Status.ODBIJENA)
    cs.change_status(world.admin, firm, Status.ZATVORENA)


def test_accepted_complaint_needs_resolution_before_closing(world):
    cs = world.svc["complaints"]
    for kw in ({}, {"receipt_method": ReceiptMethod.LICNO, "resolved_on_receipt": True}):
        cid = b2c(world, **kw).complaint_id
        if not kw:
            answer(world, cid)
        cs.change_status(world.admin, cid, Status.PRIHVACENA)
        cs.change_status(world.admin, cid, Status.REALIZOVANA)
        with pytest.raises(ValidationError, match="Rešeno"):
            cs.change_status(world.admin, cid, Status.ZATVORENA)
        cs.resolve(world.admin, cid, resolved_on=DAY, method="Opravka")
        cs.change_status(world.admin, cid, Status.ZATVORENA)


@pytest.mark.parametrize(("status", "decision"), [(Status.PRIHVACENA, Decision.PRIHVACENA), (Status.ODBIJENA, Decision.ODBIJENA),
                                                  (Status.DELIMICNO_PRIHVACENA, Decision.DELIMICNO)])
def test_status_writes_the_same_decision_as_answer(world, status, decision):
    """Šifra statusa „delimično“ nije šifra odluke: izveštaji, odgovor i prozor „Odgovor…“ je nisu prepoznavali."""
    cs = world.svc["complaints"]
    cid = b2c(world).complaint_id
    cs.change_status(world.admin, cid, status)
    c = cs.get(world.admin, cid)["complaint"]
    assert c.decision == decision
    report = world.svc["reports"].build(world.admin, "odluke", ReportFilter(c.business_entity_id, Module.B2C, DAY, DAY))
    assert sum(r[1] for r in report.rows) == report.totals[1] == 1


def test_status_does_not_contradict_answer(world):
    cs = world.svc["complaints"]
    cid = b2c(world).complaint_id
    answer(world, cid)
    with pytest.raises(ValidationError, match="drugačija odluka"):
        cs.change_status(world.admin, cid, Status.ODBIJENA)
    answer(world, cid, decision=Decision.ODBIJENA, decision_reason="Mehaničko oštećenje.", proposed_resolution="")
    cs.change_status(world.admin, cid, Status.ODBIJENA)


def test_decision_can_change_after_consumer_refuses(world):
    """Redosled iz uputstva: odluka, odgovor, čeka se izjašnjenje; kupac odbije, pa nova odluka (ADR-078)."""
    cs = world.svc["complaints"]
    cid = b2c(world).complaint_id
    cs.change_status(world.admin, cid, Status.PRIHVACENA)
    partial = {"decision": Decision.DELIMICNO, "decision_reason": "Popravka nije moguća."}
    with pytest.raises(ValidationError, match="drugačija odluka"):
        answer(world, cid, **partial)
    answer(world, cid)
    cs.change_status(world.admin, cid, Status.CEKA_IZJASNJENJE)
    cs.record_consumer_reply(world.admin, cid, received_on=DAY, agreed=False)
    answer(world, cid, **partial)
    cs.change_status(world.admin, cid, Status.DELIMICNO_PRIHVACENA)
    c = cs.get(world.admin, cid)["complaint"]
    assert c.decision == Decision.DELIMICNO and c.consumer_agreed is None


def test_rejected_cannot_wait_for_realization(world):
    cs = world.svc["complaints"]
    cid = b2c(world).complaint_id
    cs.change_status(world.admin, cid, Status.ODBIJENA)
    cs.change_status(world.admin, cid, Status.CEKA_IZJASNJENJE)
    with pytest.raises(ValidationError, match="nema šta da se realizuje"):
        cs.change_status(world.admin, cid, Status.CEKA_REALIZACIJU)


def test_realization_needs_decision_and_stays_accepted(world):
    """ADR-079: bez odluke nema realizacije, a posle nje odgovor ne može da postane „Odbijena“."""
    cs = world.svc["complaints"]
    cid = b2c(world).complaint_id
    cs.change_status(world.admin, cid, Status.CEKA_IZJASNJENJE)
    with pytest.raises(ValidationError, match="Odluka još nije doneta"):
        cs.change_status(world.admin, cid, Status.CEKA_REALIZACIJU)
    answer(world, cid)
    for status in (Status.CEKA_REALIZACIJU, Status.REALIZOVANA):
        cs.change_status(world.admin, cid, status)
        with pytest.raises(ValidationError, match="ne može da bude odbijena"):
            answer(world, cid, decision=Decision.ODBIJENA, decision_reason="Mehaničko oštećenje.")
    answer(world, cid, decision=Decision.DELIMICNO, decision_reason="Popravka nije uspela.", proposed_resolution="Povraćaj novca.")
    assert cs.get(world.admin, cid)["complaint"].decision == Decision.DELIMICNO


def test_answer_dates_agree_with_consumer_reply(world):
    cs = world.svc["complaints"]
    cid = b2c(world).complaint_id
    world.clock.advance(days=5)
    answer(world, cid)
    cs.record_consumer_reply(world.admin, cid, received_on=date(2026, 12, 9), agreed=True)
    for delivered in (date(2026, 12, 10), None):
        with pytest.raises(ValidationError, match="izjasnio 09.12.2026"):
            answer(world, cid, delivered_on=delivered)
    answer(world, cid, delivered_on=date(2026, 12, 9))


def test_answer_needs_right_to_decide(world):
    cs = world.svc["complaints"]
    uid = world.svc["users"].create_user(world.admin, "prodavac", "Prodavac", "Lozinka-za-probu-123", Role.OPERATOR)
    seller = world.svc["auth"].context(uid, world.tenant)
    cid = b2c(world).complaint_id
    kw = {"sent_on": DAY, "delivered_on": DAY, "proposed_resolution": "Opravka do 15.12.2026."}
    with pytest.raises(PermissionDenied, match="Odluka"):
        cs.record_response(seller, cid, decision=Decision.PRIHVACENA, **kw)
    cs.change_status(world.admin, cid, Status.PRIHVACENA)
    cs.record_response(seller, cid, decision=Decision.PRIHVACENA, **kw)  # odluku je već doneo rukovodilac


def test_answer_document_needs_written_answer(world):
    cid = b2c(world).complaint_id
    world.svc["complaints"].change_status(world.admin, cid, Status.ODBIJENA)
    documents = DocumentService(world.store, world.clock)
    with pytest.raises(ValidationError, match="Odgovor…"):
        documents.prepare(world.admin, cid, "odgovor")
    answer(world, cid, decision=Decision.ODBIJENA, decision_reason="Mehaničko oštećenje.", proposed_resolution="")
    assert "Mehaničko oštećenje." in str(documents.prepare(world.admin, cid, "odgovor"))


def test_answered_rejection_is_not_overdue(world):
    cs = world.svc["complaints"]
    rejected, accepted = b2c(world).complaint_id, b2c(world).complaint_id
    answer(world, rejected, decision=Decision.ODBIJENA, decision_reason="Mehaničko oštećenje.", proposed_resolution="")
    answer(world, accepted)
    world.clock.advance(days=40)
    assert [c.id for c in cs.search(world.admin, SearchFilter(overdue_only=True))[0]] == [accepted]


def test_extension_without_contract_deadline_is_tracked(world):
    cs = world.svc["complaints"]
    cid = b2b(world).complaint_id
    with world.store.session() as s, s.begin():
        c = s.get(Complaint, cid)
        c.agreed_response_days = c.agreed_resolution_days = None
        deadlines.recompute(s, c)
    with pytest.raises(ValidationError, match="Novi rok ne može biti pre prijema"):
        cs.extend_deadline(world.admin, cid, new_due=date(2026, 1, 20), reason="Čeka se deo", consent_on=DAY)
    cs.extend_deadline(world.admin, cid, new_due=date(2027, 1, 20), reason="Čeka se deo", consent_on=DAY)
    assert cs.get(world.admin, cid)["deadlines"]["resavanje"].due_date == date(2027, 1, 20)


def test_new_proposal_needs_new_consent(world):
    cs = world.svc["complaints"]
    cid = b2c(world).complaint_id
    answer(world, cid, proposed_resolution="Umanjenje cene za 1.000 dinara.")
    cs.record_consumer_reply(world.admin, cid, received_on=DAY, agreed=True)
    answer(world, cid, proposed_resolution="Umanjenje cene za 1.000 dinara. ", decision_reason="Dopuna")  # predlog je isti
    assert cs.get(world.admin, cid)["complaint"].consumer_agreed is True
    answer(world, cid, proposed_resolution="Umanjenje cene za 100 dinara.")
    got = cs.get(world.admin, cid)
    c = got["complaint"]
    assert c.consumer_agreed is None and c.consumer_reply_received_at is None and "Nije upisano" in checks.resolve_warning(c)
    assert any("ranije izjašnjenje kupca (saglasan, 07.12.2026)" in (h.note or "") for h in got["history"])


def test_disproportionate_repair_is_not_a_rejection(world):
    cid = b2c(world).complaint_id
    reason = next(x for x in replies.reasons(SimpleNamespace(module="B2C", goods_category="ostalo")) if x.key == "nesrazmerno")
    text = reason.text.replace(replies.BLANK, "deo se više ne proizvodi")
    with pytest.raises(ValidationError, match="Delimično"):
        answer(world, cid, decision=Decision.ODBIJENA, decision_reason=text)
    answer(world, cid, decision=Decision.DELIMICNO, decision_reason=text, proposed_resolution="Umanjenje cene za 2.000 dinara.")


@pytest.mark.parametrize("dates", [{"sent_on": date(2026, 12, 6), "delivered_on": None}, {"sent_on": date(2026, 12, 9), "delivered_on": None},
                                   {"delivered_on": date(2026, 12, 9)}])
def test_impossible_answer_dates(world, dates):
    with pytest.raises(ValidationError, match="ne može biti"):
        answer(world, b2c(world).complaint_id, **dates)


def test_impossible_later_dates(world):
    cs = world.svc["complaints"]
    cid = b2c(world).complaint_id
    answer(world, cid)
    with pytest.raises(ValidationError, match="budućnosti"):
        cs.record_consumer_reply(world.admin, cid, received_on=date(2026, 12, 9), agreed=True)
    for day in (date(2026, 12, 6), date(2026, 12, 9)):
        with pytest.raises(ValidationError, match="Datum rešavanja"):
            cs.resolve(world.admin, cid, resolved_on=day, method="x")
        with pytest.raises(ValidationError, match="Datum saglasnosti"):
            cs.extend_deadline(world.admin, cid, new_due=date(2027, 1, 20), reason="Čeka se deo", consent_on=day)


def test_extension_needs_consent_before_deadline():
    c = SimpleNamespace(module="B2C", received_at=datetime(2026, 12, 7, 10))
    now, due = datetime(2027, 1, 10, 9, tzinfo=UTC), date(2026, 12, 22)
    checks.check_extension(c, due, due, now)
    with pytest.raises(ValidationError, match="istekao 22.12.2026"):
        checks.check_extension(c, due, date(2026, 12, 23), now)
    checks.check_extension(SimpleNamespace(module="B2B", received_at=c.received_at), due, date(2026, 12, 23), now)


def test_day_after_midnight_in_serbia_is_not_future():
    checks.not_future(date(2027, 1, 5), datetime(2027, 1, 4, 23, 5, tzinfo=UTC), "Datum")  # 00:05 po našem vremenu
    with pytest.raises(ValidationError):
        checks.not_future(date(2027, 1, 5), datetime(2027, 1, 4, 20, tzinfo=UTC), "Datum")


def test_resolving_without_consent_warns(world):
    cs = world.svc["complaints"]
    cid = b2c(world).complaint_id

    def warning():
        return checks.resolve_warning(cs.get(world.admin, cid)["complaint"])
    assert "odgovor kupcu" in warning()
    answer(world, cid)
    assert "Nije upisano" in warning()
    cs.record_consumer_reply(world.admin, cid, received_on=DAY, agreed=False)
    assert "nije saglasan" in warning()
    cs.record_consumer_reply(world.admin, cid, received_on=DAY, agreed=True)
    assert warning() == ""
    assert checks.resolve_warning(cs.get(world.admin, b2b(world).complaint_id)["complaint"]) == ""


def test_goods_bought_before_new_law(world):
    """Do šest meseci od kupovine pre 2.8.2026. važi širi izbor iz ranijeg zakona (88/2021, čl. 51; ADR-076)."""
    def first(bought):
        return b2c(world, purchase_date=bought, consumer_request=ConsumerRequest.RASKID_UGOVORA).warnings[0]
    assert "prava iz ranijeg zakona" in first(date(2026, 7, 1)) and "po pravilu sledi" in first(date(2026, 5, 1))
    assert "po pravilu sledi" in first(date(2026, 8, 2)) and "pravnu proveru" in first(date(2026, 11, 20))
    assert checks.six_months_old_law(date(2026, 8, 1), date(2027, 2, 1)) and not checks.six_months_old_law(date(2026, 8, 1), date(2027, 2, 2))
    assert checks.six_months_old_law(date(2025, 8, 31), date(2026, 2, 28)) and not checks.six_months_old_law(date(2025, 8, 31), date(2026, 3, 1))
    note = checks.old_law_note(SimpleNamespace(module="B2C", purchase_date=date(2026, 7, 1), received_at=datetime(2026, 12, 7)))
    assert "Ne odbijajte" in note and "izričita saglasnost" in note and "advokat" not in note
