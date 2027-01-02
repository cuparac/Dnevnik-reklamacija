# pyright: reportMissingImports=false
"""Istovremene izmene, prijave posle promene lozinke i završene reklamacije na pravoj bazi (ADR-068)."""

from __future__ import annotations

import threading
import time
import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import func, select, text

from reklamacije.apps.server.cli import _unused_attachments
from reklamacije.core.complaints.enums import ConsumerRequest
from reklamacije.core.complaints.status import Status
from reklamacije.core.errors import DeviceRevoked, SessionExpired, ValidationError
from reklamacije.core.services.auth import AuthService
from reklamacije.core.services.complaints import (
    AttachmentInput, B2CInput, ComplaintService, ConsumerData, ItemInput, SearchFilter,
)
from reklamacije.infrastructure.database.models import Complaint, ComplaintDocument, User
from reklamacije.infrastructure.server_db.models import ApiSession
from reklamacije.infrastructure.server_db.store import request_context

from .conftest import PASSWORD
from .test_desktop_server_mode import b2c, live  # noqa: F401 – fixture
from .test_offline_entry import firm  # noqa: F401 – fixture


tzset = getattr(time, "tzset", lambda: None)  # nema je na Windows-u


def together(*work):  # noqa: ANN002, ANN201
    out: list = [None] * len(work)

    def run(i, f):  # noqa: ANN001, ANN202
        try:
            out[i] = f()
        except Exception as exc:  # noqa: BLE001
            out[i] = exc

    threads = [threading.Thread(target=run, args=(i, f)) for i, f in enumerate(work)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return out


def slow(monkeypatch, name: str) -> None:  # noqa: ANN001
    """Posle čitanja čeka, da oba zahteva budu u toku."""
    real = getattr(ComplaintService, name)

    def wait(self, *a, **k):  # noqa: ANN001, ANN002, ANN003, ANN202
        r = real(self, *a, **k)
        time.sleep(0.4)
        return r

    monkeypatch.setattr(ComplaintService, name, wait)


def test_second_simultaneous_change_is_refused(live, server_db, firm, monkeypatch):  # noqa: F811
    a = firm.admin
    cid = b2c(firm.shop.login("ana"), firm.store).complaint_id
    svc = ComplaintService(server_db.data)
    slow(monkeypatch, "_load")

    def change(note: str):  # noqa: ANN202
        def f() -> None:
            with request_context(a.ctx.tenant_id, a.ctx.user_id):
                svc.update_details(a.ctx, cid, expected_version=1, defect_description="Ne radi.", employee_note=note)
        return f

    out = together(change("prvi"), change("drugi"))
    assert sorted(type(x).__name__ for x in out) == ["ConflictError", "NoneType"]
    with server_db.system.session() as s:
        c = s.get(Complaint, cid)
        assert c is not None and c.version == 2


def test_changes_do_not_block_recomputing_all_deadlines(live, server_db, firm):  # noqa: F811
    """Podsetnik menja administrator dok drugi radi: upis rokova samo pokazuje na reklamaciju i ne sme da čeka njenu bravu."""
    from reklamacije.core.services.deadlines import REMINDER_KEY

    a = firm.admin
    cid = b2c(firm.shop.login("ana"), firm.store).complaint_id
    svc = ComplaintService(server_db.data)
    with request_context(a.ctx.tenant_id, a.ctx.user_id), server_db.data.session() as s, s.begin():
        from reklamacije.core.security.permissions import Action

        svc._load(s, a.ctx, cid, Action.EDIT)
        done = threading.Event()
        t = threading.Thread(target=lambda: (a.settings.set_int(a.ctx, REMINDER_KEY, 3), done.set()))
        t.start()
        free = done.wait(5)
    t.join()
    assert free


def test_same_web_entry_sent_twice_at_once(live, server_db, firm, monkeypatch):  # noqa: F811
    a = firm.admin
    a.conn.assign_store_device(firm.store, None)
    svc, own = ComplaintService(server_db.data), uuid.uuid4()
    slow(monkeypatch, "_already")
    d = B2CInput(store_id=firm.store, consumer=ConsumerData(name="Petar", phone="060"), received_at=datetime(2026, 12, 9, 10),
                 purchase_date=date(2026, 11, 20), proof_of_purchase="1", consumer_request=ConsumerRequest.OPRAVKA,
                 defect_description="Ne radi.", items=[ItemInput(name="Fen")])

    def send():  # noqa: ANN202
        with request_context(a.ctx.tenant_id, a.ctx.user_id):
            return svc.create_from_web(a.ctx, d, own)

    one, two = together(send, send)
    assert one.number == two.number and one.complaint_id == two.complaint_id == own


def test_store_is_not_deleted_while_a_complaint_is_entered(live, server_db, firm, monkeypatch):  # noqa: F811
    """ADR-069: unos koji je počeo pre brisanja se sačuva, a brisanje se odbije – bez uzajamnog čekanja."""
    from reklamacije.core.services import numbering
    from reklamacije.core.services.org import OrgService, StoreData

    a = firm.admin
    store = a.org.create_store(a.ctx, firm.entity, StoreData(name="Nova", code="N"))
    svc, org, started = ComplaintService(server_db.data), OrgService(server_db.data), threading.Event()
    real = numbering.allocate

    def slow_number(*x, **k):  # noqa: ANN002, ANN003, ANN202
        r = real(*x, **k)
        started.set()
        time.sleep(0.5)
        return r

    monkeypatch.setattr(numbering, "allocate", slow_number)
    d = B2CInput(store_id=store, consumer=ConsumerData(name="Petar", phone="060"), received_at=datetime(2026, 12, 9, 10),
                 purchase_date=date(2026, 11, 20), proof_of_purchase="1", consumer_request=ConsumerRequest.OPRAVKA,
                 defect_description="Ne radi.", items=[ItemInput(name="Fen")])

    def enter():  # noqa: ANN202
        with request_context(a.ctx.tenant_id, a.ctx.user_id):
            return svc.create_from_web(a.ctx, d, uuid.uuid4())

    def remove() -> None:
        assert started.wait(10)
        with request_context(a.ctx.tenant_id, a.ctx.user_id):
            org.delete_store(a.ctx, store)

    saved, refused = together(enter, remove)
    assert saved.number and isinstance(refused, ValidationError) and "ima reklamacije" in str(refused)


def test_store_deleted_twice_at_once(live, server_db, firm, monkeypatch):  # noqa: F811
    from reklamacije.core.errors import NotFound
    from reklamacije.core.services import numbering
    from reklamacije.core.services.org import OrgService, StoreData

    a = firm.admin
    store = a.org.create_store(a.ctx, firm.entity, StoreData(name="Nova", code="N"))
    org, both = OrgService(server_db.data), threading.Barrier(2)
    real = numbering.sequence_for

    def read_together(*x, **k):  # noqa: ANN002, ANN003, ANN202
        r = real(*x, **k)
        both.wait(10)
        return r

    monkeypatch.setattr(numbering, "sequence_for", read_together)

    def remove() -> None:
        with request_context(a.ctx.tenant_id, a.ctx.user_id):
            org.delete_store(a.ctx, store)

    out = together(remove, remove)
    assert sorted(type(x).__name__ for x in out) == ["NoneType", NotFound.__name__]


def test_closed_complaint_keeps_its_attachments(live, server_db, firm):  # noqa: F811
    a = firm.admin
    cid = b2c(firm.shop.login("ana"), firm.store, data=b"%PDF-1.4 racun").complaint_id
    with server_db.system.session() as s, s.begin():
        c = s.get(Complaint, cid)
        assert c is not None
        c.status = Status.ZATVORENA
    doc = a.complaints.get(a.ctx, cid)["documents"][0]
    with pytest.raises(ValidationError, match="završena"):
        a.complaints.remove_attachment(a.ctx, doc.id, "greška")
    with pytest.raises(ValidationError, match="završena"):
        a.complaints.add_attachment(a.ctx, cid, AttachmentInput(filename="x.pdf", data=b"%PDF-1.4 x"))
    pdf = a.documents.prepare(a.ctx, cid, "potvrda_prijema")
    a.documents.issue(a.ctx, cid, pdf, a.documents.render(pdf))  # štampa dokumenta i dalje radi
    assert len(a.complaints.get(a.ctx, cid)["documents"]) == 2


def test_attachments_are_added_all_or_none(live, server_db, firm, monkeypatch):  # noqa: F811
    a = firm.admin
    cid = b2c(firm.shop.login("ana"), firm.store).complaint_id
    svc = ComplaintService(server_db.data)
    files = [AttachmentInput(filename=f"{i}.pdf", data=b"%PDF-1.4 " + bytes([i])) for i in range(2)]
    from reklamacije.core.services import audit
    real, calls = audit.record, []

    def fail_second(*x, **k):  # noqa: ANN002, ANN003, ANN202
        calls.append(1)
        if len(calls) == 2:
            raise OSError("prekid")
        return real(*x, **k)

    with request_context(a.ctx.tenant_id, a.ctx.user_id):
        monkeypatch.setattr(audit, "record", fail_second)
        with pytest.raises(OSError, match="prekid"):
            svc.add_attachments(a.ctx, cid, files)
        monkeypatch.setattr(audit, "record", real)
        assert svc.get(a.ctx, cid)["documents"] == []
        assert len(svc.add_attachments(a.ctx, cid, files)) == 2


def test_new_password_signs_out_other_devices(live, server_db, firm):  # noqa: F811
    ana = firm.shop.login("ana")
    firm.admin.users.reset_password(firm.admin.ctx, firm.users["ana"], PASSWORD + "2")
    with pytest.raises(SessionExpired):
        ana.org.list_business_entities(ana.ctx)
    # ko menja svoju lozinku ostaje prijavljen na svom uređaju, a ostali uređaji ne
    from .test_desktop_server_mode import computer
    from .test_offline_entry import pc

    other = pc(live, firm.admin, firm.shop.root, "Drugi")
    second = computer(live.url, firm.shop.root, other.token, "admin")
    firm.admin.users.change_own_password(firm.admin.ctx, PASSWORD, PASSWORD + "3")
    assert firm.admin.org.list_business_entities(firm.admin.ctx)
    with pytest.raises(SessionExpired):
        second.org.list_business_entities(second.ctx)


def test_simultaneous_wrong_passwords_are_all_counted(live, server_db, firm):  # noqa: F811
    auth = AuthService(server_db.system)
    together(*[lambda: auth.login("bora", "pogresna")] * 4)
    with server_db.system.session() as s:
        assert s.scalar(select(User.failed_logins).where(User.username == "bora")) == 4


def test_login_does_not_wait_for_records_about_the_user(live, server_db, firm):  # noqa: F811
    """Evidencija drži svoju bravu i pokazuje na korisnika: prijava mora da prođe, inače se uzajamno čekaju."""
    done = threading.Event()
    with server_db.system.session() as s, s.begin():
        s.execute(text("SELECT 1 FROM users WHERE username = 'bora' FOR KEY SHARE"))
        t = threading.Thread(target=lambda: (AuthService(server_db.system).login("bora", PASSWORD), done.set()))
        t.start()
        free = done.wait(5)
    t.join()
    assert free


def test_account_is_not_locked_without_a_device(live, server_db, firm):  # noqa: F811
    """Ko u mreži nema odobren uređaj ne može da zaključa tuđ nalog, ni da vidi koji je nalog vlasnikov."""
    from reklamacije.core.services.server_access import ServerAccessService

    access = ServerAccessService(server_db.system)
    told = set()
    for name in ("bora", "vlasnik", "nema"):
        for _ in range(6):
            with pytest.raises(Exception) as e:  # noqa: PT011
                access.login(name, "pogresna", "", owner_allowed=False)
            told.add((type(e.value).__name__, str(e.value)))
        with pytest.raises(DeviceRevoked):
            access.login(name, "pogresna", "izmisljen", owner_allowed=False)
    assert len(told) == 1
    with server_db.system.session() as s:
        assert set(s.scalars(select(User.failed_logins).where(User.username.in_(["bora", "vlasnik"])))) == {0}


def test_old_sessions_are_removed(live, server_db, firm):  # noqa: F811
    with server_db.system.session() as s, s.begin():
        before = s.scalar(select(func.count()).select_from(ApiSession)) or 0
        old = s.scalars(select(ApiSession)).first()
        assert old is not None
        old.expires_at = datetime.now(UTC) - timedelta(days=91)
    firm.shop.login("ana")
    with server_db.system.session() as s:
        assert s.scalar(select(func.count()).select_from(ApiSession)) == before


def test_unused_attachments_are_removed_after_a_week(live, server_db, firm):  # noqa: F811
    a = firm.admin
    cid = b2c(firm.shop.login("ana"), firm.store, data=b"%PDF-1.4 racun").complaint_id
    a.complaints.remove_attachment(a.ctx, a.complaints.get(a.ctx, cid)["documents"][0].id, "greška")  # uklonjen se čuva
    store = server_db.system
    lost, recent = store.attachments.put(b"izgubljen")[0], store.attachments.put(b"nov")[0]
    with store.session() as s, s.begin():
        s.execute(text("UPDATE blobs SET created_at = now() - interval '8 days' WHERE id <> :r"), {"r": recent})
    assert _unused_attachments(store) == 1
    with store.session() as s:
        kept = set(s.scalars(select(ComplaintDocument.blob_id)))
    assert lost not in store.attachments.ids() and store.attachments.ids() == kept | {recent}


@pytest.mark.skipif(not hasattr(time, "tzset"), reason="Windows nema promenu vremenske zone u programu")
def test_after_midnight_and_literal_search(live, server_db, firm, monkeypatch):  # noqa: F811
    a = firm.admin
    cid = b2c(firm.shop.login("ana"), firm.store).complaint_id
    monkeypatch.setenv("TZ", "Europe/Belgrade")
    tzset()
    try:
        svc = ComplaintService(server_db.data, lambda: datetime(2027, 1, 10, 23, 30, tzinfo=UTC))
        assert svc.today() == date(2027, 1, 11)
        with request_context(a.ctx.tenant_id, a.ctx.user_id):
            svc.send_to_inspection(a.ctx, cid, "Servis", date(2027, 1, 11))
            assert [svc.search(a.ctx, SearchFilter(text=x))[1] for x in ("usis", "%", "_")] == [1, 0, 0]
    finally:
        monkeypatch.undo()
        tzset()


def test_program_does_not_overwrite_change_it_has_not_seen(live, server_db, firm):  # noqa: F811
    """ADR-070: druga osoba sa starim prikazom dobija sukob kod odgovora, izjašnjenja, produženja, rešavanja i pregleda."""
    from reklamacije.core.complaints.enums import Decision
    from reklamacije.core.errors import ConflictError

    a, c = firm.shop.login("ana"), firm.admin  # odluku upisuje administrator (ADR-078), a prodavac ima star prikaz
    cid = b2c(a, firm.store).complaint_id
    day = date(2026, 12, 10)

    def answer(pc, reason: str, version: int) -> None:  # noqa: ANN001
        pc.complaints.record_response(pc.ctx, cid, sent_on=day, delivered_on=day, decision=Decision.ODBIJENA,
                                      decision_reason=reason, expected_version=version)

    answer(c, "Prvi odgovor", 1)
    svc = a.complaints
    for late in (lambda: answer(a, "Drugi odgovor", 1),
                 lambda: svc.record_consumer_reply(a.ctx, cid, received_on=day, agreed=True, expected_version=1),
                 lambda: svc.extend_deadline(a.ctx, cid, new_due=date(2027, 3, 1), reason="Deo", consent_on=day, expected_version=1),
                 lambda: svc.resolve(a.ctx, cid, resolved_on=day, method="Zamena", expected_version=1),
                 lambda: svc.send_to_inspection(a.ctx, cid, "Servis", day, expected_version=1)):
        with pytest.raises(ConflictError):
            late()
    svc.send_to_inspection(a.ctx, cid, "Servis", day, expected_version=2)
    with pytest.raises(ConflictError):
        svc.inspection_returned(a.ctx, cid, day, expected_version=2)
    with server_db.system.session() as s:
        x = s.get(Complaint, cid)
        assert x is not None and (x.decision_reason, x.version, x.resolved_at) == ("Prvi odgovor", 3, None)


def test_unlock_after_administrator_removed_the_seller(live, firm):  # noqa: F811
    """ADR-070: otključavanje uspeva i kad izabranog prodavca više nema; posle toga se bira ponovo."""
    from reklamacije.apps.desktop.state import ServerAuth

    a, uid = firm.admin, firm.users["ana"]
    a.users.set_sellers(a.ctx, uid, ["Mara", "Pera"])
    c = firm.shop.login("ana")
    c.mode.ctx = c.conn.choose_seller("Mara")
    auth = ServerAuth(c.mode, c.device_token)
    assert auth.login("ana", PASSWORD) == uid and c.mode.ctx.seller == "Mara"
    a.users.set_sellers(a.ctx, uid, ["Pera"])
    assert auth.login("ana", PASSWORD) == uid and not c.mode.ctx.seller
    assert c.conn.choose_seller("Pera").seller == "Pera"


def test_same_username_at_once_gives_a_clear_answer(live, server_db, firm, monkeypatch):  # noqa: F811
    """Oba zahteva prođu proveru, a baza odbije drugi upis: korisnik dobija poruku umesto „greška na serveru“."""
    from reklamacije.core.errors import ConflictError
    from reklamacije.core.security.permissions import Role
    from reklamacije.core.services import users

    a, both = firm.admin, threading.Barrier(2)
    real = users.hash_password

    def together_hash(p: str) -> str:
        both.wait(10)
        return real(p)

    monkeypatch.setattr(users, "hash_password", together_hash)

    def add():  # noqa: ANN202
        return a.users.create_user(a.ctx, "novi", "Novi", PASSWORD, Role.OPERATOR)

    out = together(add, add)
    refused = [x for x in out if isinstance(x, Exception)]
    assert len(refused) == 1 and type(refused[0]) is ConflictError


def test_shared_products_assigned_to_two_firms_at_once(live, server_db, firm):  # noqa: F811
    from reklamacije.core.services.catalog import CatalogService
    from reklamacije.core.services.org import EntityData
    from reklamacije.infrastructure.database.models import Product

    a = firm.admin
    other = a.org.create_business_entity(a.ctx, EntityData(name="Druga firma"))
    with server_db.system.session() as s, s.begin():
        s.add(Product(tenant_id=a.ctx.tenant_id, business_entity_id=None, name="Zajednički", code="Z", created_by=a.ctx.user_id))
    cat = CatalogService(server_db.data)

    def assign(entity: uuid.UUID):  # noqa: ANN202
        def f():  # noqa: ANN202
            with request_context(a.ctx.tenant_id, a.ctx.user_id):
                return cat.assign_to_entity(a.ctx, "products", entity).assigned
        return f

    with server_db.system.session() as s, s.begin():  # oba čekaju na istom redu
        s.execute(text("SELECT 1 FROM products WHERE code = 'Z' FOR UPDATE"))
        t = threading.Thread(target=lambda: out.extend(together(assign(firm.entity), assign(other))))
        out: list = []
        t.start()
        time.sleep(0.5)
    t.join()
    assert sorted(out) == [0, 1]


def test_assigning_products_does_not_wait_for_complaint_entry(live, server_db, firm):  # noqa: F811
    from reklamacije.core.services.catalog import CatalogService
    from reklamacije.infrastructure.database.models import Product

    a = firm.admin
    with server_db.system.session() as s, s.begin():
        s.add(Product(tenant_id=a.ctx.tenant_id, business_entity_id=None, name="Zajednički", code="Z", created_by=a.ctx.user_id))
    done = threading.Event()

    def assign() -> None:
        with request_context(a.ctx.tenant_id, a.ctx.user_id):
            CatalogService(server_db.data).assign_to_entity(a.ctx, "products", firm.entity)
        done.set()

    with server_db.system.session() as s, s.begin():  # unos reklamacije ovako drži artikal na koji pokazuje
        s.execute(text("SELECT 1 FROM products WHERE code = 'Z' FOR KEY SHARE"))
        t = threading.Thread(target=assign)
        t.start()
        free = done.wait(5)
    t.join()
    assert free
