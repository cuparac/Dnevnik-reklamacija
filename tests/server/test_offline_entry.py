# pyright: reportMissingImports=false
"""Unos nove reklamacije bez veze na računaru prodavnice (ADR-045): pravi server (uvicorn), prekid veze,
izgubljen odgovor, ponovljeno slanje, zauzet broj, zamena računara, više korisnika istog računara."""

from __future__ import annotations

import errno
import urllib.request
import uuid
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
from sqlalchemy import func, select

from reklamacije.core.complaints.enums import ConsumerRequest
from reklamacije.core.devices import DeviceKind
from reklamacije.core.errors import NotFound, PermissionDenied, ValidationError
from reklamacije.core.security.permissions import Role, Scope
from reklamacije.core.services.complaints import AttachmentInput, B2CInput, ConsumerData, ItemInput, SaveResult
from reklamacije.core.services.org import EntityData, NumberingSettings, StoreData
from reklamacije.infrastructure.database.models import AuditLog, Complaint, ComplaintStatusHistory, Customer
from reklamacije.infrastructure.paths import AppPaths
from reklamacije.infrastructure.remote.connection import ServerConnection
from reklamacije.infrastructure.remote.http import ConnectionLost, HttpTransport
from reklamacije.infrastructure.remote.mode import ServerMode
from reklamacije.infrastructure.remote.outbox import NUMBER_TAKEN, PROBLEM, open_outbox
from reklamacije.infrastructure.remote.replica import Replica
from reklamacije.infrastructure.remote.services import SERVICES
from reklamacije.infrastructure.security.keystore import MemoryKeyStore

from .conftest import PASSWORD
from .test_desktop_server_mode import Computer, b2c, first_admin, live  # noqa: F401 – fixture


@dataclass
class Pc:
    """Fizički računar: registrovan jednom, na njemu se prijavljuju različiti korisnici."""
    url: str
    root: Path
    device_id: uuid.UUID
    token: str
    tenant: uuid.UUID
    keystore: MemoryKeyStore

    def login(self, username: str) -> Computer:
        conn = ServerConnection(HttpTransport(self.url))
        ctx = conn.login(username, PASSWORD, self.token)
        return self._mode(conn, ctx, online=True)

    def login_offline(self, user_id: uuid.UUID) -> Computer:
        replica = Replica(AppPaths(self.root / "ServerKopija" / user_id.hex), self.keystore)
        replica.open()
        ctx = replica.offline_context(PASSWORD)
        assert ctx is not None
        return self._mode(ServerConnection(HttpTransport(self.url)), ctx, online=False, replica=replica)

    def _mode(self, conn, ctx, online, replica=None) -> Computer:  # noqa: ANN001
        if replica is None:
            replica = Replica(AppPaths(self.root / "ServerKopija" / ctx.user_id.hex), self.keystore)
            replica.open()
            replica.remember_login(PASSWORD, ctx)
        local = {name: cls(replica.store) for name, cls in SERVICES.items()}
        mode = ServerMode(conn, replica, local, ctx, online=online, device_id=self.device_id,
                          outbox=open_outbox(AppPaths(self.root), self.keystore, self.tenant))
        mode.load_info()
        mode.restore_unsent()
        return Computer(conn, replica, mode, self.token)


def pc(live, admin: Computer, tmp_path, name: str) -> Pc:  # noqa: ANN001, F811
    reg = ServerConnection(HttpTransport(live.url)).register_device(admin.conn.create_device_code(), name)
    return Pc(live.url, tmp_path / uuid.uuid4().hex, reg.device_id, reg.device_token, reg.tenant_id, MemoryKeyStore())


@dataclass
class Firm:
    admin: Computer
    entity: uuid.UUID
    store: uuid.UUID
    shop: Pc
    users: dict[str, uuid.UUID]


@pytest.fixture
def firm(live, tmp_path) -> Firm:  # noqa: F811
    a = first_admin(live, tmp_path)
    entity = a.org.create_business_entity(a.ctx, EntityData(name="Trgovina d.o.o.", pib="123456789",
                                                           maticni_broj="12345678", city="Beograd"))
    store = a.org.create_store(a.ctx, entity, StoreData(name="Prodavnica Centar", code="P1"),
                               NumberingSettings(pattern="{prefix}{broj}/{godina}", prefix="P1-", yearly_reset=True))
    users = {}
    for name in ("ana", "bora"):
        users[name] = a.users.create_user(a.ctx, name, name.title(), PASSWORD, Role.OPERATOR)
        a.users.set_scopes(a.ctx, users[name], [Scope(business_entity_id=entity, store_id=store, module="B2C")])
    shop = pc(live, a, tmp_path, "Centar-1")
    a.conn.assign_store_device(store, shop.device_id)
    return Firm(a, entity, store, shop, users)


def total(server_db, store) -> int:  # noqa: ANN001
    with server_db.system.session() as s:
        return s.scalar(select(func.count()).select_from(Complaint).where(Complaint.store_id == store)) or 0


def test_shop_enters_without_connection_and_sends_later(live, server_db, firm):  # noqa: F811
    c = firm.shop.login("ana")
    c.mode.sync()
    assert b2c(c, firm.store).number == "P1-1/2026"  # uz vezu: broj odmah na serveru
    live.stop()  # #1 nije ni stigao u lokalnu kopiju – sledeći broj ipak mora biti 2
    r2, r3 = b2c(c, firm.store, data=b"%PDF-1.4 racun"), b2c(c, firm.store)
    assert (r2.number, r3.number) == ("P1-2/2026", "P1-3/2026") and "sačuvana na ovom računaru" in r2.warnings[0]
    # vidi se, otvara i štampa kao i svaka druga
    got = c.complaints.get(c.ctx, r2.complaint_id)
    assert got["deadlines"] and c.complaints.open_attachment(c.ctx, got["documents"][0].id)[1] == b"%PDF-1.4 racun"
    doc = c.documents.prepare(c.ctx, r2.complaint_id, "potvrda_prijema")
    pdf = c.documents.render(doc)
    c.documents.issue(c.ctx, r2.complaint_id, doc, pdf)
    assert c.complaints.get(c.ctx, r2.complaint_id)["complaint"].receipt_confirmation_at is not None
    with pytest.raises(ValidationError, match="još nije poslata"):
        c.complaints.record_receipt_confirmation(c.ctx, r2.complaint_id, datetime(2026, 12, 20))
    assert len(c.mode.unsent()) == 2 and total(server_db, firm.store) == 1
    live.start()
    assert c.mode.try_reconnect()
    c.mode.sync()
    assert c.mode.unsent() == [] and total(server_db, firm.store) == 3
    # na serveru: isti brojevi, prilog, potvrda i onaj ko je uneo
    got = firm.admin.complaints.get(firm.admin.ctx, r2.complaint_id)
    assert got["complaint"].number_display == "P1-2/2026" and got["complaint"].created_by == firm.users["ana"]
    assert got["complaint"].receipt_confirmation_at is not None
    assert sorted(x.kind for x in got["documents"]) == ["dokument", "generisan"]
    # u lokalnoj kopiji nema dvostrukih zapisa, a zaštita istorije je i dalje tu
    assert c.replica_rows()[1] == 3
    with c.replica.store.session() as s:
        assert s.scalar(select(func.count()).select_from(ComplaintStatusHistory)) == 3
        assert s.scalar(select(func.count()).select_from(Customer)) == 3
        from sqlalchemy import text
        assert s.scalar(text("SELECT count(*) FROM sqlite_master WHERE type='trigger' AND tbl_name="
                             "'complaint_status_history'")) == 2
        assert not s.execute(text("PRAGMA foreign_key_check")).all()
    assert b2c(c, firm.store).number == "P1-4/2026"


def test_lost_answer_does_not_make_a_second_complaint(live, server_db, firm):  # noqa: F811
    c = firm.shop.login("ana")
    c.mode.sync()
    real = c.conn.transport.request

    def lose_answer(method, path, *a, **k):  # noqa: ANN001, ANN002, ANN003, ANN202
        out = real(method, path, *a, **k)
        if path.endswith("/receive_b2c"):
            raise ConnectionLost("prekid posle upisa na serveru")
        return out

    c.conn.transport.request = lose_answer  # type: ignore[method-assign]
    r = b2c(c, firm.store)
    assert r.number == "P1-1/2026" and total(server_db, firm.store) == 1 and len(c.mode.unsent()) == 1
    c.conn.transport.request = real  # type: ignore[method-assign]
    assert c.mode.try_reconnect()
    c.mode.sync()
    c.mode.sync()
    assert total(server_db, firm.store) == 1 and c.mode.unsent() == [] and c.replica_rows()[1] == 1
    assert b2c(c, firm.store).number == "P1-2/2026"


def test_network_gone_while_waiting_for_answer(live, server_db, firm, monkeypatch):  # noqa: F811
    """ADR-087: „mreža je isključena“ stiže kao običan OSError, a i to je prekid veze: reklamacija ostaje na računaru."""
    c = firm.shop.login("ana")
    c.mode.sync()
    real = urllib.request.urlopen

    def network_down(req, **k):  # noqa: ANN001, ANN003, ANN202
        out = real(req, **k)
        if req.full_url.endswith("/receive_b2c"):
            out.close()
            raise OSError(errno.ENETDOWN, "Network is down")
        return out

    monkeypatch.setattr(urllib.request, "urlopen", network_down)
    assert b2c(c, firm.store).number == "P1-1/2026" and not c.mode.online
    monkeypatch.setattr(urllib.request, "urlopen", real)
    assert c.mode.try_reconnect()
    c.mode.sync()
    assert total(server_db, firm.store) == 1 and c.mode.unsent() == []


def test_two_users_one_computer_and_restart(live, server_db, firm):  # noqa: F811
    """Brojeve vodi računar, ne korisnik: drugi korisnik sa starijom kopijom ne ponavlja broj."""
    b = firm.shop.login("bora")
    b.mode.sync()
    a = firm.shop.login("ana")
    a.mode.sync()
    assert b2c(a, firm.store).number == "P1-1/2026"
    live.stop()
    ra = b2c(a, firm.store)
    assert ra.number == "P1-2/2026"
    # program zatvoren i ponovo otvoren bez veze, drugi korisnik
    b2 = firm.shop.login_offline(firm.users["bora"])
    assert b2.complaints.get(b2.ctx, ra.complaint_id)["complaint"].created_by == firm.users["ana"]
    assert b2c(b2, firm.store).number == "P1-3/2026"
    live.start()
    b3 = firm.shop.login("bora")  # šalje i ono što je unela ana
    b3.mode.sync()
    assert b3.mode.unsent() == [] and total(server_db, firm.store) == 3
    with server_db.system.session() as s:
        who = {c.number: c.created_by for c in s.scalars(select(Complaint))}
        assert who == {1: firm.users["ana"], 2: firm.users["ana"], 3: firm.users["bora"]}
        sent = [x.user_id for x in s.scalars(select(AuditLog).where(AuditLog.action == "reklamacija.kreirana",
                                                                   AuditLog.object_id == str(ra.complaint_id)))]
        assert sent == [firm.users["bora"]]  # evidencija: ko je poslao
    b3.mode.sync()
    assert b3.replica_rows()[1] == 3


def test_only_the_shop_computer_creates(live, firm, tmp_path):  # noqa: F811
    with pytest.raises(ValidationError, match="Centar-1"):
        b2c(firm.admin, firm.store)
    other = pc(live, firm.admin, tmp_path, "Kancelarija 2").login("ana")
    other.mode.sync()
    with pytest.raises(ValidationError, match="Centar-1"):
        b2c(other, firm.store)
    live.stop()
    other.mode.went_offline()
    with pytest.raises(ValidationError, match="samo računar koji je administrator"):
        b2c(other, firm.store)
    live.start()
    # određuje samo administrator, i samo aktivan računar svoje firme
    shop = firm.shop.login("ana")
    with pytest.raises(PermissionDenied):
        shop.conn.assign_store_device(firm.store, firm.shop.device_id)
    with pytest.raises(NotFound):
        firm.admin.conn.assign_store_device(firm.store, uuid.uuid4())
    # nema zaobilaznog puta preko servisa, na kome se računar ne proverava
    assert firm.admin.conn.transport.request("POST", "/api/v1/servis/org/assign_device", {"args": [], "kwargs": {}},
                                             firm.admin.conn.token)[0] == 404
    firm.admin.conn.assign_store_device(firm.store, None)
    assert b2c(firm.admin, firm.store).number == "P1-1/2026"


def test_replaced_computer_and_taken_number(live, server_db, firm, tmp_path):  # noqa: F811
    now = datetime.now() - timedelta(minutes=1)  # ručno upisan sledeći broj važi za tekuću godinu
    old = firm.shop.login("ana")
    old.mode.sync()
    live.stop()
    r1, r2, r3 = (b2c(old, firm.store, received=now) for _ in range(3))
    live.start()
    # stari računar se ne javlja; administrator određuje novi, ali upiše premali sledeći broj (3 umesto 4)
    new_pc = pc(live, firm.admin, tmp_path, "Centar-2")
    firm.admin.conn.assign_store_device(firm.store, new_pc.device_id, 3)
    new = new_pc.login("bora")
    new.mode.sync()
    assert b2c(new, firm.store, received=now).number == f"P1-3/{now.year}"
    # stari se ipak javi: 1 i 2 se primaju pod istim brojem, 3 je zauzet – ništa se ne gubi
    assert old.mode.try_reconnect()
    old.mode.sync()
    left = old.mode.unsent()
    assert [(x.id, x.state, x.problem) for x in left] == [(r3.complaint_id, PROBLEM, NUMBER_TAKEN)]
    assert total(server_db, firm.store) == 3
    assert old.complaints.get(old.ctx, r3.complaint_id)["complaint"].number_display == f"P1-3/{now.year}"
    assert old.mode.assign_new_number(r3.complaint_id) == f"P1-4/{now.year}"
    got = firm.admin.complaints.get(firm.admin.ctx, r3.complaint_id)["complaint"]
    assert got.number_display == f"P1-4/{now.year}" and f"P1-3/{now.year}" in got.employee_note
    old.mode.sync()
    assert old.mode.unsent() == [] and old.replica_rows()[1] == 4
    # stari računar više ne unosi, a novi nastavlja posle dodeljenog broja
    with pytest.raises(ValidationError, match="Centar-2"):
        b2c(old, firm.store, received=now)
    assert b2c(new, firm.store, received=now).number == f"P1-5/{now.year}"
    assert {r1.number, r2.number} == {f"P1-1/{now.year}", f"P1-2/{now.year}"}


def test_shop_computer_renumbers_its_own_past_waiting_ones(live, server_db, firm):  # noqa: F811
    """Broj zauzet dok je prodavnica bila bez veze, a iza njega čekaju još reklamacije istog računara."""
    c = firm.shop.login("ana")
    c.mode.sync()
    live.stop()
    r1, r2 = b2c(c, firm.store), b2c(c, firm.store)
    live.start()
    firm.admin.conn.assign_store_device(firm.store, None)
    assert b2c(firm.admin, firm.store).number == "P1-1/2026"  # zauzeo broj prve
    firm.admin.conn.assign_store_device(firm.store, firm.shop.device_id)
    assert c.mode.try_reconnect()
    c.mode.sync()
    assert [x.id for x in c.mode.unsent()] == [r1.complaint_id]
    assert c.mode.assign_new_number(r1.complaint_id) == "P1-3/2026"
    assert firm.admin.complaints.get(firm.admin.ctx, r2.complaint_id)["complaint"].number == 2
    assert total(server_db, firm.store) == 3 and c.mode.unsent() == []


def test_admin_changes_next_number_while_online(live, firm):  # noqa: F811
    now = datetime.now() - timedelta(minutes=1)  # ručno upisan sledeći broj važi za tekuću godinu
    c = firm.shop.login("ana")
    c.mode.sync()
    firm.admin.conn.assign_store_device(firm.store, firm.shop.device_id, 100)
    assert b2c(c, firm.store, received=now).number == f"P1-100/{now.year}"  # računar još nije video izmenu – uzima je pri čuvanju
    live.stop()
    assert b2c(c, firm.store, received=now).number == f"P1-101/{now.year}"


def test_rejected_data_leaves_nothing_behind(live, server_db, firm):  # noqa: F811
    c = firm.shop.login("ana")
    c.mode.sync()
    from reklamacije.core.services.complaints import B2CInput, ConsumerData, ItemInput

    bad = B2CInput(store_id=firm.store, consumer=ConsumerData(name=""), items=[ItemInput(name="X")],
                   received_at=datetime(2026, 12, 9, 10))
    for _ in range(2):  # uz vezu, pa bez nje
        with pytest.raises(ValidationError, match="obavezna polja"):
            c.complaints.create_b2c(c.ctx, bad)
        assert c.mode.unsent() == []
        live.stop()
        c.mode.went_offline()
    assert b2c(c, firm.store).number == "P1-1/2026"  # broj nije potrošen
    live.start()


def test_server_refuses_then_admin_withdraws(live, server_db, firm):  # noqa: F811
    c = firm.shop.login("ana")
    c.mode.sync()
    live.stop()
    r = b2c(c, firm.store)
    live.start()
    # korisnik koji je uneo obrisan iz firme ne sme da blokira: prijavljeni bez prava unosa ne može da pošalje
    firm.admin.users.set_role(firm.admin.ctx, firm.users["ana"], Role.READ_ONLY)
    assert c.mode.try_reconnect()
    c.mode.sync()
    row = c.mode.unsent()[0]
    assert row.state == PROBLEM and "ovlašćenje" in row.reason
    with pytest.raises(PermissionDenied):  # uklanja samo administrator
        c.mode.withdraw(r.complaint_id, "proba")
    assert len(c.mode.unsent()) == 1
    adm = firm.shop.login("admin")  # na istom računaru: administrator ima pravo unosa – šalje se sama
    adm.mode.sync()
    assert adm.mode.unsent() == [] and total(server_db, firm.store) == 1
    live.stop()
    adm.mode.went_offline()
    r2 = b2c(adm, firm.store)
    live.start()
    assert adm.mode.try_reconnect()
    adm.mode.withdraw(r2.complaint_id, "Uneta na drugom računaru")
    assert adm.mode.unsent() == [] and adm.replica_rows()[1] == 1
    with server_db.system.session() as s:
        log = s.scalar(select(AuditLog).where(AuditLog.action == "reklamacija.neposlata_uklonjena"))
        assert log is not None and "Uneta na drugom računaru" in str(log.details)
    assert b2c(adm, firm.store).number == "P1-3/2026"  # uklonjen broj se ne ponavlja


def test_seller_chosen_offline_and_rights_rebuild(live, firm):  # noqa: F811
    firm.admin.users.set_sellers(firm.admin.ctx, firm.users["ana"], ["Mira", "Goran"])
    c = firm.shop.login("ana")
    c.mode.sync()
    live.stop()
    off = firm.shop.login_offline(firm.users["ana"])
    with pytest.raises(ValidationError, match="Izaberite prodavca"):
        b2c(off, firm.store)
    off.mode.ctx = replace(off.ctx, extra={**off.ctx.extra, "prodavac": "Mira"})
    r = b2c(off, firm.store)
    live.start()
    # promena prava pravi lokalnu kopiju iznova – neposlata reklamacija ostaje
    firm.admin.users.set_scopes(firm.admin.ctx, firm.users["ana"], [Scope(store_id=firm.store)])
    c2 = firm.shop.login("ana")
    assert len(c2.mode.unsent()) == 1
    c2.mode.sync()
    assert firm.admin.complaints.get(firm.admin.ctx, r.complaint_id)["complaint"].seller_name == "Mira"


def test_big_attachments_are_refused_before_saving(live, firm):  # noqa: F811
    c = firm.shop.login("ana")
    c.mode.sync()
    live.stop()
    big = AttachmentInput("a.jpg", b"x" * (30 * 1024 * 1024))
    from reklamacije.core.services.complaints import B2CInput, ConsumerData, ItemInput

    d = B2CInput(store_id=firm.store, consumer=ConsumerData(name="P", phone="060"), items=[ItemInput(name="X")],
                 received_at=datetime(2026, 12, 9, 10), attachments=[big, big])
    with pytest.raises(ValidationError, match="50 MB"):
        c.complaints.create_b2c(c.ctx, d)
    assert c.mode.unsent() == []


def test_late_entry_for_previous_year(firm):
    """Reklamacija primljena krajem godine, a uneta posle prvih iz nove godine: nastavlja se stari niz."""
    from reklamacije.core.services.complaints import B2CInput, ConsumerData, ItemInput
    from reklamacije.core.complaints.enums import ConsumerRequest
    from datetime import date

    c = firm.shop.login("ana")
    c.mode.sync()

    def add(when: datetime) -> SaveResult:
        return c.complaints.create_b2c(c.ctx, B2CInput(
            store_id=firm.store, consumer=ConsumerData(name="P", phone="060"), items=[ItemInput(name="X")],
            received_at=when, purchase_date=date(2026, 11, 1), proof_of_purchase="R", defect_description="Ne radi",
            consumer_request=ConsumerRequest.OPRAVKA))

    assert add(datetime(2026, 12, 30)).number == "P1-1/2026"
    assert add(datetime(2027, 1, 3)).number == "P1-1/2027"
    assert add(datetime(2026, 12, 31)).number == "P1-2/2026"
    assert add(datetime(2027, 1, 4)).number == "P1-2/2027"
    c.mode.sync()
    assert c.replica_rows()[1] == 4


def test_older_program_on_the_shop_computer(live, server_db, firm):  # noqa: F811
    """Program bez ADR-045 šalje običan unos: server dodeljuje broj, a posle nadogradnje se niz nastavlja."""
    c = firm.shop.login("ana")
    c.mode.sync()
    from .test_desktop_server_mode import b2c as enter

    class Old:  # isti zahtev kao stariji program, mimo novog načina rada
        ctx, complaints = c.ctx, c.conn.services["complaints"]

    assert enter(Old, firm.store).number == "P1-1/2026"  # type: ignore[arg-type]
    assert b2c(c, firm.store).number == "P1-2/2026"
    c.mode.sync()
    assert c.replica_rows()[1] == 2 and total(server_db, firm.store) == 2


def test_revoked_computer_keeps_unsent(live, server_db, firm, tmp_path):  # noqa: F811
    """Opoziv briše lokalne kopije, ali ne i jedini primerak neposlate reklamacije; šalje se posle novog povezivanja."""
    from reklamacije.infrastructure.remote.config import forget_device

    c = firm.shop.login("ana")
    c.mode.sync()
    live.stop()
    r = b2c(c, firm.store)
    live.start()
    firm.admin.conn.revoke_device(firm.shop.device_id)
    with pytest.raises(Exception):  # noqa: B017 – server više ne prima zahteve ovog računara
        c.conn.services["complaints"].get(c.ctx, r.complaint_id)
    c.mode.outbox.close()
    c.replica.close()
    forget_device(AppPaths(firm.shop.root), firm.shop.keystore, None)
    assert not list((firm.shop.root / "ServerKopija").rglob("*.db"))
    again = ServerConnection(HttpTransport(live.url)).register_device(firm.admin.conn.create_device_code(), "Centar-1")
    firm.shop.device_id, firm.shop.token = again.device_id, again.device_token
    firm.admin.conn.assign_store_device(firm.store, again.device_id)
    c2 = firm.shop.login("ana")
    assert [x.id for x in c2.mode.unsent()] == [r.complaint_id]
    c2.mode.sync()
    assert c2.mode.unsent() == [] and total(server_db, firm.store) == 1
    assert firm.admin.complaints.get(firm.admin.ctx, r.complaint_id)["complaint"].number_display == r.number


def test_copy_is_kept_when_user_returns_and_rights_did_not_change(live, firm):  # noqa: F811
    """Povratak korisnika na isti računar i ponovo sačuvana ista prava (drugi red) ne prave kopiju iznova."""
    from reklamacije.infrastructure.remote.replica import RIGHTS, _fingerprint

    a, bora = firm.admin, firm.users["bora"]
    stores = [firm.store] + [a.org.create_store(a.ctx, firm.entity, StoreData(name=f"P{i}", code=f"X{i}"))
                             for i in range(3)]
    scopes = [Scope(business_entity_id=firm.entity, store_id=x, module="B2C") for x in stores]
    a.users.set_scopes(a.ctx, bora, scopes)

    def first_time(username: str) -> bool:
        c = firm.shop.login(username)
        first = c.mode.last_sync is None
        c.mode.sync()
        c.replica.close()
        return first

    assert [first_time(u) for u in ("ana", "bora", "ana", "bora")] == [True, True, False, False]
    a.users.set_scopes(a.ctx, bora, scopes[::-1])
    assert not first_time("bora")
    c = firm.shop.login("bora")  # kopija iz programa pre izmene 11 (otisak po redosledu) se zadržava
    c.replica.set_meta(**{RIGHTS: _fingerprint(c.ctx, c.ctx.scopes)})
    c.replica.close()
    assert not first_time("bora")
    a.users.set_scopes(a.ctx, bora, scopes[:2])  # stvarno manja prava: kopija mora iznova
    assert first_time("bora")


def test_admin_on_shop_computer_works_before_first_copy(live, firm):  # noqa: F811
    """Prodavac je radio, pa se prijavi administrator: ulazi odmah, a broj se ne dodeljuje dok kopija nije gotova."""
    from types import SimpleNamespace
    from typing import Any

    from reklamacije.apps.desktop.server_ui import first_sync
    from reklamacije.core.services.maintenance import MaintenanceService

    ana = firm.shop.login("ana")
    ana.mode.sync()
    c = firm.shop.login("admin")
    state: Any = SimpleNamespace(server=c.mode)
    cfg: Any = SimpleNamespace(users={"ana": "1", "admin": "2"})
    first_sync(None, state, cfg)  # bez prozora i čekanja
    assert c.mode.copy_pending and c.mode.last_sync is None
    assert [s.id for s in c.org.list_stores(c.ctx, firm.entity)] == [firm.store]  # čita se sa servera
    with pytest.raises(ValidationError, match="još preuzimaju"):
        b2c(c, firm.store)
    MaintenanceService(c.replica.store).authorize_update(c.ctx, "10", "11")  # ni nadogradnja ne čeka
    c.mode.sync()  # pozadinska sinhronizacija
    assert not c.mode.copy_pending and b2c(c, firm.store).number == "P1-1/2026"


def web_entry(live, firm) -> str:  # noqa: ANN001, F811
    """Nova reklamacija preko adresa za veb (ADR-051), sa tokenom umesto kolačića; vraća dodeljeni broj."""
    code, _ = firm.admin.conn.create_phone_code(DeviceKind.APLIKACIJA)
    with httpx.Client(base_url=f"{live.url}/api/v1/telefon", headers={"X-Dnevnik-Telefon": "1"}) as c:
        reg = c.post("/registracija", json={"kod": code, "naziv": "Telefon"})
        assert reg.status_code == 200, reg.text
        device = reg.json()["token_uredjaja"]
        token = c.post("/prijava", json={"korisnicko_ime": "bora", "lozinka": PASSWORD},
                       headers={"X-Dnevnik-Uredjaj": device}).json()["token"]
        r = c.post("/reklamacije", headers={"Authorization": f"Bearer {token}"}, json={
            "oznaka": str(uuid.uuid4()), "prodavnica": str(firm.store), "primljena": "2026-12-09T11:00", "ime": "Ana Anić",
            "telefon": "060333444", "racun": "R 2", "kupljeno": "2026-12-01", "zahtev": "opravka", "opis": "Ne radi.",
            "artikli": [{"naziv": "Bušilica"}]})
    assert r.status_code == 200, r.text
    return r.json()["broj"]


def test_web_entry_for_shop_with_its_own_computer(live, server_db, firm):  # noqa: F811
    c = firm.shop.login("ana")
    c.mode.sync()
    assert b2c(c, firm.store).number == "P1-1/2026"
    # računar ne radi: veb dobija sledeći broj, a računar posle nastavlja iza njega bez pitanja
    assert web_entry(live, firm) == "P1-2/2026"
    assert b2c(c, firm.store).number == "P1-3/2026"
    c.mode.sync()
    # redak slučaj: računar bez veze izda 4, 5 i 6, a veb u isto vreme 4 i 5
    live.stop()
    told = [b2c(c, firm.store) for _ in range(3)]
    assert [r.number for r in told] == ["P1-4/2026", "P1-5/2026", "P1-6/2026"]
    live.start()
    assert [web_entry(live, firm) for _ in range(2)] == ["P1-4/2026", "P1-5/2026"]
    assert c.mode.try_reconnect()
    c.mode.sync()
    assert c.mode.unsent() == []
    rows = [firm.admin.complaints.get(firm.admin.ctx, r.complaint_id)["complaint"] for r in told]
    assert [x.number_display for x in rows] == ["P1-4/2026-A", "P1-5/2026-A", "P1-6/2026"]
    assert "P1-4/2026" in rows[0].employee_note and not rows[2].employee_note
    # i kopija na računaru ima obe, a sledeći broj ide dalje
    assert c.replica_rows()[1] == 8 and total(server_db, firm.store) == 8
    assert c.complaints.get(c.ctx, told[0].complaint_id)["complaint"].number_display == "P1-4/2026-A"
    assert b2c(c, firm.store).number == "P1-7/2026"


def test_lock_minutes_reach_other_computers(live, firm):  # noqa: F811
    """Izmena 29: vreme zaključavanja važi odmah posle sinhronizacije, a pamti se i za rad bez veze."""
    from reklamacije.apps.desktop.state import AppState
    from reklamacije.core.services.settings import SESSION_TIMEOUT_KEY

    shop = firm.shop.login("ana")
    shop.mode.sync()
    state = AppState(shop.replica.store)
    state.enter_server_mode(shop.mode, "ana", "")
    assert state.session is not None and state.session.timeout == timedelta(minutes=10)
    firm.admin.mode.proxies["settings"].set_int(firm.admin.ctx, SESSION_TIMEOUT_KEY, 3)
    state.refresh_lock_timeout()
    assert state.session.timeout == timedelta(minutes=10)  # do sinhronizacije
    shop.mode.sync()
    state.refresh_lock_timeout()
    assert state.session.timeout == timedelta(minutes=3)
    with pytest.raises(PermissionDenied):  # samo administrator
        shop.mode.proxies["settings"].set_int(shop.ctx, SESSION_TIMEOUT_KEY, 60)
    shop.replica.close()
    live.stop()
    offline = firm.shop.login_offline(firm.users["ana"])
    assert offline.mode.lock_minutes == 3


def test_offline_entry_is_checked_as_on_server(live, server_db, firm):  # noqa: F811
    """Računar bez veze ne sme da sačuva ono što server posle ne može da primi (ADR-074)."""
    c = firm.shop.login("ana")
    c.mode.sync()

    def enter(phone: str = "064123", price: Decimal | None = None, text: str = "Opis") -> SaveResult:
        return c.complaints.create_b2c(c.ctx, B2CInput(
            store_id=firm.store, consumer=ConsumerData(name="Petar Petrović", phone=phone), received_at=datetime(2026, 12, 9, 10),
            purchase_date=date(2026, 11, 20), proof_of_purchase="Račun 1", consumer_request=ConsumerRequest.OPRAVKA,
            defect_description=text, items=[ItemInput(name="Usisivač", price=price)]))

    def refused() -> None:
        with pytest.raises(ValidationError, match="Telefon: najviše 50 znakova, a upisano je 51"):
            enter(phone="0" * 51)
        with pytest.raises(ValidationError, match="Cena: broj je prevelik"):
            enter(price=Decimal("8600123456789"))

    refused()
    live.stop()
    refused()
    assert c.mode.unsent() == []
    assert enter(phone="0" * 50, price=Decimal("999999999999.99"), text="a\0b").number == "P1-1/2026"  # broj nije potrošen
    live.start()
    assert c.mode.try_reconnect()
    c.mode.sync()
    assert c.mode.unsent() == [] and total(server_db, firm.store) == 1


def test_one_bad_attachment_does_not_stop_others(live, server_db, firm, tmp_path, monkeypatch):  # noqa: F811
    from reklamacije.infrastructure.database.attachments import AttachmentError

    c = firm.shop.login("ana")
    c.mode.sync()
    docs = [c.complaints.get(c.ctx, b2c(c, firm.store, data=b"%PDF-1.4 " + x).complaint_id)["documents"][0] for x in (b"1", b"2")]
    server = type(server_db.system.attachments)  # samo skladište servera; računar ima svoje
    real = server.get

    def get(self, blob_id: uuid.UUID) -> bytes:  # noqa: ANN001
        if blob_id == docs[0].blob_id:
            raise AttachmentError("oštećen")
        return real(self, blob_id)

    monkeypatch.setattr(server, "get", get)
    new = pc(live, firm.admin, tmp_path, "Centar-2").login("ana")
    result = new.mode.sync()
    assert result is not None and result.attachments == 1 and not new.mode.sync_failed
    assert new.replica.store.attachments is not None and new.replica.store.attachments.ids() == {docs[1].blob_id}
