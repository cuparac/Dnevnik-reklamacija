"""Dokumenti reklamacije (Faza 4): šabloni, pismo, PDF i izdavanje kopije."""

from datetime import date
from decimal import Decimal

import pypdfium2 as pdfium
import pytest
from sqlalchemy import select, update

from conftest import PASSWORD
from reklamacije.core.complaints.enums import Decision, DeliveryMethod
from reklamacije.core.errors import PermissionDenied, ValidationError
from reklamacije.core.security.permissions import Role, Scope
from reklamacije.core.services.complaints import ItemInput, with_refund_receipt
from reklamacije.core.services.documents import DocumentService
from reklamacije.core.services.org import EntityData
from reklamacije.infrastructure.database.models import AuditLog, BusinessEntity, NumberingSequence

from integration.test_complaints import b2b, b2c


def svc(world) -> DocumentService:
    return world.svc["documents"]


def text_of(doc) -> str:
    parts = [doc.title, doc.subtitle]
    for p in (doc.issuer, doc.store, doc.recipient):
        if p:
            parts += [p.title, *p.lines]
    for b in doc.blocks:
        parts.append(repr(b))
    return "\n".join(parts)


def pdf_pages(data: bytes) -> list[str]:
    pdf = pdfium.PdfDocument(data)
    return [pdf[i].get_textpage().get_text_range() for i in range(len(pdf))]


def test_receipt_confirmation_content_and_pdf(world):
    r = b2c(world)
    ds = svc(world)
    doc = ds.prepare(world.admin, r.complaint_id, "potvrda_prijema")
    t = text_of(doc)
    assert "Trgovina d.o.o." in t and "Prodavnica Centar" in t and "Petar Petrović" in t
    assert "15.12.2026" in t and "22.12.2026" in t  # rok za odgovor i rešavanje
    assert "Usisivač X1" in t and "SN123" in t
    pages = pdf_pages(ds.render(doc))
    assert len(pages) == 1
    assert "POTVRDA O PRIJEMU REKLAMACIJE" in pages[0] and "Strana 1 od 1" in pages[0]


def test_cyrillic_entity_documents(world):
    e = world.svc["org"].get_business_entity(world.admin, world.entity)
    world.svc["org"].update_business_entity(world.admin, world.entity, EntityData(
        name=e.name, pib=e.pib, maticni_broj=e.maticni_broj, address=e.address, city=e.city,
        document_script="cirilica"))
    r = b2c(world)
    doc = svc(world).prepare(world.admin, r.complaint_id, "potvrda_prijema")
    t = text_of(doc)
    assert "ПОТВРДА О ПРИЈЕМУ" in doc.title.upper()
    assert "Петар Петровић" in t and "SN123" in t and "U-1" in t  # šifre ostaju latinicom
    page = pdf_pages(svc(world).render(doc))[0]
    assert "Страна 1 од 1" in page
    with world.store.session() as s, s.begin():  # ADR-088: broj i roba kako su upisani, i unutar teksta
        s.execute(update(NumberingSequence).values(prefix="NS ", pattern="{prefix}{broj}"))
    r = b2c(world, items=[ItemInput(name="Bosch bušilica")])
    doc = svc(world).prepare(world.admin, r.complaint_id, "potvrda_prijema")
    assert r.number in doc.subtitle and f"под бројем {r.number}." in text_of(doc) and "Bosch bušilica" in text_of(doc)


def test_invalid_document_script_rejected(world):
    with pytest.raises(ValidationError):
        world.svc["org"].update_business_entity(world.admin, world.entity, EntityData(
            name="Trgovina d.o.o.", document_script="arapsko"))
    with world.store.session() as s:
        assert s.get(BusinessEntity, world.entity).document_script == "latinica"


def test_documents_require_recorded_data(world):
    r = b2c(world)
    ds = svc(world)
    for kind in ("odgovor", "produzenje", "realizacija", "dodatna_dokumentacija"):
        with pytest.raises(ValidationError):
            ds.prepare(world.admin, r.complaint_id, kind)
    with pytest.raises(ValidationError):
        ds.prepare(world.admin, r.complaint_id, "nepostojeci")


def test_response_and_other_documents(world):
    world.clock.advance(days=1)
    r = b2c(world)
    cs, ds = world.svc["complaints"], svc(world)
    with pytest.raises(ValidationError):  # odbijanje bez obrazloženja
        cs.record_response(world.admin, r.complaint_id, sent_on=date(2026, 12, 8), delivered_on=None,
                           decision=Decision.ODBIJENA)
    cs.record_response(world.admin, r.complaint_id, sent_on=date(2026, 12, 8), delivered_on=None,
                       decision=Decision.ODBIJENA, decision_reason="Mehaničko oštećenje.",
                       delivery_method=DeliveryMethod.POSTA)
    c = cs.get(world.admin, r.complaint_id)["complaint"]
    assert c.decision == "odbijena" and c.response_delivery_method == "posta"
    doc = ds.prepare(world.admin, r.complaint_id, "odgovor")
    assert "Mehaničko oštećenje." in text_of(doc)
    req = ds.prepare(world.admin, r.complaint_id, "dodatna_dokumentacija", extra_text="Fiskalni račun",
                     extra_due=date(2026, 12, 20))
    assert "Fiskalni račun" in text_of(req) and "20.12.2026" in text_of(req)
    for d in (doc, req, ds.prepare(world.admin, r.complaint_id, "interni")):
        assert pdf_pages(ds.render(d))


def test_b2b_document_without_consumer_law(world):
    r = b2b(world)
    doc = svc(world).prepare(world.admin, r.complaint_id, "potvrda_prijema")
    t = text_of(doc)
    assert "Kupac d.o.o." in t
    assert "Zakon o zaštiti potrošača" not in t


def test_issue_stores_copy_audit_and_receipt_date(world):
    r = b2c(world)
    ds, cs = svc(world), world.svc["complaints"]
    doc = ds.prepare(world.admin, r.complaint_id, "potvrda_prijema")
    pdf = ds.render(doc)
    doc_id = ds.issue(world.admin, r.complaint_id, doc, pdf)
    got = cs.get(world.admin, r.complaint_id)
    att = [d for d in got["documents"] if d.id == doc_id]
    assert att and att[0].kind == "generisan" and att[0].filename.startswith("potvrda")
    assert cs.open_attachment(world.admin, doc_id)[1] == pdf
    assert got["complaint"].receipt_confirmation_at is not None
    with world.store.session() as s:
        actions = list(s.scalars(select(AuditLog.action)))
    assert "dokument.izdat" in actions


def test_read_only_can_view_but_not_issue(world):
    r = b2c(world)
    uid = world.svc["users"].create_user(world.admin, "citalac", "Čitalac", PASSWORD, Role.READ_ONLY)
    ro = world.svc["auth"].context(uid, world.tenant)
    ds = svc(world)
    doc = ds.prepare(ro, r.complaint_id, "potvrda_prijema")
    with pytest.raises(PermissionDenied):
        ds.issue(ro, r.complaint_id, doc, ds.render(doc))


def respond(world, r, decision, **kw):
    world.svc["complaints"].record_response(world.admin, r.complaint_id, sent_on=date(2026, 12, 8), delivered_on=None,
                                            decision=decision, **kw)
    return text_of(svc(world).prepare(world.admin, r.complaint_id, "odgovor"))


def test_consumer_response_requires_decision_and_proposal(world):
    world.clock.advance(days=1)
    r = b2c(world)
    with pytest.raises(ValidationError, match="odluku"):
        respond(world, r, None, proposed_resolution="Zamena")
    for d in (Decision.PRIHVACENA, Decision.DELIMICNO):
        with pytest.raises(ValidationError, match="do kada"):
            respond(world, r, d, decision_reason="Razlog")
    # B2B: ugovor, ne zakon o zaštiti potrošača
    world.svc["complaints"].record_response(world.admin, b2b(world).complaint_id, sent_on=date(2026, 12, 8),
                                            delivered_on=None)


def test_response_tells_duty_to_reply_and_dispute_resolution(world):
    world.clock.advance(days=1)
    accepted = respond(world, b2c(world), Decision.PRIHVACENA, proposed_resolution="Opravka do 20.12.2026.")
    assert "Dužni ste da se o ovom odgovoru izjasnite" in accepted and "roku od 3 dana" in accepted
    assert "zastaje" in accepted and "Vaš zahtev" in accepted and "Opravka" in accepted
    assert "vansudsk" not in accepted
    for d, kw in ((Decision.ODBIJENA, {}), (Decision.DELIMICNO, {"proposed_resolution": "Popust do 20.12.2026."})):
        t = respond(world, b2c(world), d, decision_reason="Mehaničko oštećenje.", **kw)
        assert "Vansudsko rešavanje spora" in t and "https://vansudsko.must.gov.rs/adrbodies" in t
    firm = respond(world, b2b(world), Decision.ODBIJENA, decision_reason="Mehaničko oštećenje.")
    assert "ansudsk" not in firm and "Dužni ste" not in firm and "('Vaš zahtev', '')" in firm  # prazno se ne štampa


def test_store_notice(world):
    ds = svc(world)
    doc = ds.store_notice(world.admin, world.store_a)
    t = text_of(doc)
    assert "Prodavnica Centar" in t and "obavezan da učestvuje" in t
    assert "8 dana" in t and "15 dana" in t and "30 dana" in t and "35/2026" in t
    pages = pdf_pages(ds.render(doc))
    assert len(pages) == 1 and "OBAVEŠTENJE O REKLAMACIJAMA" in pages[0]
    uid = world.svc["users"].create_user(world.admin, "menadzer", "Menadžer", PASSWORD, Role.MANAGER)
    world.svc["users"].set_scopes(world.admin, uid, [Scope(world.entity, world.store_a, "B2C")])
    mgr = world.svc["auth"].context(uid, world.tenant)
    assert ds.store_notice(mgr, world.store_a)
    with pytest.raises(PermissionDenied):
        ds.store_notice(mgr, world.store_b)


def test_receipt_confirmation_has_privacy_notice_only_for_consumers(world):
    ds = svc(world)
    doc = ds.prepare(world.admin, b2c(world).complaint_id, "potvrda_prijema")
    t = text_of(doc)
    assert "Rukovalac podacima je Trgovina d.o.o., Glavna 1, Beograd" in t and "Povereniku" in t
    kinds = [type(b).__name__ for b in doc.blocks]
    assert kinds.index("Signatures") == len(kinds) - 3  # ispod potpisa: potpis nije pristanak
    assert len(pdf_pages(ds.render(doc))) == 1
    assert "Rukovalac" not in text_of(ds.prepare(world.admin, b2b(world).complaint_id, "potvrda_prijema"))


def test_refund_receipt_number_is_added_once():
    once = with_refund_receipt("Povraćaj novca", " ABC-1 ")
    assert once == "Povraćaj novca\nRačun refundacije: ABC-1"
    assert with_refund_receipt(once, "ABC-1") == once
    assert with_refund_receipt("Opravka", "") == "Opravka" and with_refund_receipt("", "ABC-1") == ""


def test_extension_notice_names_the_right_side(world):
    world.clock.advance(days=1)
    for r, word in ((b2c(world), "Saglasnost potrošača data"), (b2b(world), "Saglasnost kupca data")):
        world.svc["complaints"].extend_deadline(world.admin, r.complaint_id, new_due=date(2027, 3, 1), reason="Čeka se deo",
                                                consent_on=date(2026, 12, 8))
        assert word in text_of(svc(world).prepare(world.admin, r.complaint_id, "produzenje"))


def test_many_serial_numbers_continue_on_next_page(world):
    serials = [f"DOT{i:09d}" for i in range(140)]
    r = b2c(world, items=[ItemInput(name="Guma", serial_number="\n".join(serials), quantity=Decimal(140))])
    ds = svc(world)
    text = "".join(pdf_pages(ds.render(ds.prepare(world.admin, r.complaint_id, "potvrda_prijema"))))
    assert all(x in text for x in serials)


def test_receipt_confirmation_time_is_local(world, monkeypatch):
    """ADR-082: potvrda izdata 08.12. u 00:30 po našem vremenu (u bazi 07.12. u 23:30 UTC)."""
    import time
    from datetime import UTC, date, datetime

    from reklamacije.core.complaints.enums import Module
    from reklamacije.core.documents.model import Fields
    from reklamacije.core.services.reports import ReportFilter

    tzset = getattr(time, "tzset", None)
    if tzset is None:
        pytest.skip("zona se na Windows-u ne menja iz testa")
    try:
        with monkeypatch.context() as m:
            m.setenv("TZ", "Europe/Belgrade")
            tzset()
            cid = b2c(world).complaint_id
            world.svc["complaints"].record_receipt_confirmation(world.admin, cid, datetime(2026, 12, 7, 23, 30, tzinfo=UTC))
            sheet = world.svc["documents"].prepare(world.admin, cid, "interni")
            rows = [r for b in sheet.blocks if isinstance(b, Fields) for r in b.rows]
            assert ("Potvrda o prijemu izdata", "08.12.2026 u 00:30") in rows
            rep = world.svc["reports"].build(world.admin, "evidencija", ReportFilter(
                world.entity, Module.B2C, date(2026, 12, 1), date(2026, 12, 31)))
            assert rep.rows[0][[c.title for c in rep.columns].index("Potvrda")] == date(2026, 12, 8)
    finally:
        tzset()
