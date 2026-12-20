"""Evidencija aktivnosti za administratora: ko je radio (i prodavac kod naloga prodavnice), koja reklamacija,
izbor perioda i korisnika."""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import pytest

from reklamacije.core.complaints.status import Status
from reklamacije.core.errors import PermissionDenied
from reklamacije.core.security.permissions import Role, Scope
from reklamacije.core.services.audit import AuditFilter, AuditService

from test_complaints import RECEIVED, b2c


def test_entries_show_user_seller_and_complaint_number(world):
    users, auth, cs, docs = (world.svc[k] for k in ("users", "auth", "complaints", "documents"))
    audit = world.svc.get("audit") or AuditService(world.store, world.clock)  # --api: preko servera
    uid = users.create_user(world.admin, "prodavnica1", "Prodavnica Centar", "Probna-lozinka-2026", Role.OPERATOR)
    users.set_scopes(world.admin, uid, [Scope(business_entity_id=world.entity, store_id=world.store_a, module="B2C")])
    users.set_sellers(world.admin, uid, ["Marko Marković", "Ana Anić"])
    shop = auth.context(uid, world.tenant)
    marko, ana = (replace(shop, extra={"prodavac": n}) for n in ("Marko Marković", "Ana Anić"))

    start = world.clock()
    world.clock.advance(minutes=5)
    r = b2c(world)  # administrator
    world.clock.advance(minutes=5)
    from reklamacije.core.complaints.enums import ConsumerRequest
    from reklamacije.core.services.complaints import B2CInput, ConsumerData, ItemInput
    r2 = cs.create_b2c(marko, B2CInput(store_id=world.store_a, consumer=ConsumerData(name="Petar", phone="060111222"),
                                       received_at=RECEIVED, proof_of_purchase="Račun 2", purchase_date=date(2026, 11, 20),
                                       consumer_request=ConsumerRequest.OPRAVKA,
                                       defect_description="Ne radi.", items=[ItemInput(name="Fen")]))
    world.clock.advance(minutes=5)
    cs.change_status(ana, r2.complaint_id, Status.U_OBRADI)
    world.clock.advance(minutes=5)
    doc = docs.prepare(world.admin, r.complaint_id, "potvrda_prijema")
    docs.issue(world.admin, r.complaint_id, doc, docs.render(doc))
    world.clock.advance(minutes=5)

    got = audit.entries(world.admin, world.tenant, AuditFilter(since=start, until=world.clock()))
    rows = [(e.action, e.user_name, e.seller, e.complaint_number) for e in got]
    assert ("dokument.izdat", "Admin A", None, r.number) in rows[:2]
    assert ("reklamacija.status", "Prodavnica Centar", "Ana Anić", r2.number) in rows
    assert ("reklamacija.kreirana", "Prodavnica Centar", "Marko Marković", r2.number) in rows
    assert ("reklamacija.kreirana", "Admin A", None, r.number) in rows
    status = next(e for e in got if e.action == "reklamacija.status")
    assert status.details == {"staro": Status.PRIMLJENA.value, "novo": Status.U_OBRADI.value}
    assert [e.occurred_at for e in got] == sorted((e.occurred_at for e in got), reverse=True)

    # samo jedan korisnik
    only = audit.entries(world.admin, world.tenant, AuditFilter(since=start, user_id=uid))
    assert {e.action for e in only} == {"reklamacija.kreirana", "reklamacija.status"}
    # period: samo poslednjih 7 minuta (izdat dokument)
    late = audit.entries(world.admin, world.tenant, AuditFilter(since=world.clock() - timedelta(minutes=7)))
    assert {e.action for e in late} == {"dokument.izdat", "reklamacija.potvrda_prijema", "prilog.dodat"}
    assert all(e.occurred_at.tzinfo is not None and e.occurred_at > world.clock() - timedelta(minutes=7) for e in late)
    # vreme sa drugom zonom znači isti trenutak
    from datetime import timezone
    plus2 = world.clock().astimezone(timezone(timedelta(hours=2)))
    assert audit.entries(world.admin, world.tenant, AuditFilter(since=plus2)) == []
    # ograničen broj zapisa
    assert len(audit.entries(world.admin, world.tenant, AuditFilter(since=start, limit=2))) == 2

    # samo administrator
    with pytest.raises(PermissionDenied):
        audit.entries(shop, world.tenant, AuditFilter())


def test_entries_attachment_points_to_complaint(world):
    from reklamacije.core.services.complaints import AttachmentInput

    audit = world.svc.get("audit") or AuditService(world.store, world.clock)  # --api: preko servera
    r = b2c(world)
    world.clock.advance(minutes=1)
    world.svc["complaints"].add_attachment(world.admin, r.complaint_id,
                                           AttachmentInput(filename="racun.pdf", data=b"%PDF-1.4 x"))
    e = audit.entries(world.admin, world.tenant, AuditFilter(since=datetime(2026, 1, 1, tzinfo=UTC)))[0]
    assert (e.action, e.object_type, e.complaint_id, e.complaint_number) == (
        "prilog.dodat", "complaint_document", r.complaint_id, r.number)


def test_users_and_stores_sorted_by_number(world):
    """„Prodavnica 2“ pre „Prodavnica 10“ – i kod korisnika, prodavnica i pravnih lica."""
    from reklamacije.core.services.org import EntityData, StoreData

    users, org = world.svc["users"], world.svc["org"]
    for n in (10, 2, 1):
        users.create_user(world.admin, f"prodavnica{n}", f"Prodavnica {n}", "Probna-lozinka-2026", Role.OPERATOR)
        org.create_store(world.admin, world.entity, StoreData(name=f"Radnja {n}", code=f"R{n}"))
    for n in (11, 3):
        org.create_business_entity(world.admin, EntityData(name=f"Firma {n}", city="Beograd"))
    names = [u.display_name for u in users.list_users(world.admin) if u.display_name.startswith("Prodavnica")]
    assert names == ["Prodavnica 1", "Prodavnica 2", "Prodavnica 10"]
    stores = [s.name for s in org.list_stores(world.admin, world.entity) if s.name.startswith("Radnja")]
    assert stores == ["Radnja 1", "Radnja 2", "Radnja 10"]
    ents = [e.name for e in org.list_business_entities(world.admin) if e.name.startswith("Firma")]
    assert ents == ["Firma 3", "Firma 11"]
