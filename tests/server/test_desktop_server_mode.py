# pyright: reportMissingImports=false
# (serverski paketi su u posebnoj grupi – CI za desktop ih ne instalira; vidi ADR-028)
"""Program u serverskom režimu (7.4): dva računara iste firme preko prave HTTP veze (uvicorn na
ovom računaru, urllib u programu), lokalna kopija, prekid veze → samo pregled."""

from __future__ import annotations

import os
import socket
import threading
import time
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime

import pytest
import uvicorn
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from reklamacije.apps.server.app import create_app
from reklamacije.core.complaints.enums import ConsumerRequest
from reklamacije.core.complaints.status import Status as Status_
from reklamacije.core.errors import DomainError, PermissionDenied, ValidationError
from reklamacije.core.security.permissions import AuthContext, Role, Scope
from reklamacije.core.services.complaints import AttachmentInput, B2CInput, ConsumerData, ItemInput, SearchFilter
from reklamacije.core.services.org import EntityData, StoreData
from reklamacije.core.services.platform import PlatformService
from reklamacije.infrastructure.paths import AppPaths
from reklamacije.infrastructure.remote.connection import ServerConnection
from reklamacije.infrastructure.remote.http import ConnectionLost, HttpTransport
from reklamacije.infrastructure.remote.mode import OFFLINE_WRITE, ServerMode, Status
from reklamacije.infrastructure.remote.replica import Replica
from reklamacije.infrastructure.remote.services import SERVICES
from reklamacije.infrastructure.security.keystore import MemoryKeyStore

from .conftest import PASSWORD


class LiveServer:
    def __init__(self, app) -> None:  # noqa: ANN001
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            self.port = sock.getsockname()[1]
        self.app = app
        self.url = f"http://127.0.0.1:{self.port}"
        self._server: uvicorn.Server | None = None

    def start(self) -> None:
        server = uvicorn.Server(uvicorn.Config(self.app, host="127.0.0.1", port=self.port, log_level="warning",
                                               access_log=False))
        self._server = server
        threading.Thread(target=server.run, daemon=True).start()
        for _ in range(100):
            if server.started:
                return
            time.sleep(0.05)
        raise RuntimeError("Server nije pokrenut.")

    def stop(self) -> None:
        assert self._server is not None
        self._server.should_exit = True
        for _ in range(100):
            if not self._server.started:
                break
            time.sleep(0.05)
        time.sleep(0.2)


@pytest.fixture
def live(server_db, tmp_path) -> Iterator[LiveServer]:
    PlatformService(server_db.system).create_owner("vlasnik", "Vlasnik Platforme", PASSWORD)
    # svoj folder za prelazak: pri pokretanju se brišu nedovršena slanja, pa ga istovremene probe ne smeju deliti
    srv = LiveServer(create_app(server_db.system, server_db.data, upload_dir=tmp_path / "prelazak"))
    srv.start()
    try:
        yield srv
    finally:
        srv.stop()


@dataclass
class Computer:
    """Jedan računar firme: veza, lokalna kopija, servisi kao u programu."""
    conn: ServerConnection
    replica: Replica
    mode: ServerMode
    device_token: str

    @property
    def ctx(self) -> AuthContext:
        return self.mode.ctx

    def replica_rows(self):  # noqa: ANN201 – reklamacije iz lokalne kopije (bez servera)
        return self.mode.local["complaints"].rows(self.ctx, SearchFilter())

    def __getattr__(self, name: str):  # noqa: ANN204 – servisi programa (proxy)
        return self.mode.proxies[name]


def computer(url: str, tmp_path, token: str, username: str) -> Computer:
    conn = ServerConnection(HttpTransport(url))
    ctx = conn.login(username, PASSWORD, token)
    replica = Replica(AppPaths(tmp_path / uuid.uuid4().hex), MemoryKeyStore())
    replica.open()
    replica.remember_login(PASSWORD, ctx)
    local = {name: cls(replica.store) for name, cls in SERVICES.items()}
    return Computer(conn, replica, ServerMode(conn, replica, local, ctx, online=True), token)


def first_admin(live: LiveServer, tmp_path) -> Computer:
    owner = ServerConnection(HttpTransport(live.url))
    owner.login("vlasnik", PASSWORD, "")
    firm = owner.transport.request("POST", "/api/v1/platforma/firme", {"naziv": "Firma A"}, owner.token)[1]
    assert isinstance(firm, dict)
    code = owner.transport.request("POST", f"/api/v1/platforma/firme/{firm['id']}/poziv", None, owner.token)[1]
    assert isinstance(code, dict)
    reg = ServerConnection(HttpTransport(live.url)).accept_invite(code["kod"], "admin", "Admin", PASSWORD, "Kancelarija")
    return computer(live.url, tmp_path, reg.device_token, "admin")


def b2c(pc: Computer, store, data: bytes | None = None, received: datetime = datetime(2026, 12, 9, 10)):
    return pc.complaints.create_b2c(pc.ctx, B2CInput(
        store_id=store, consumer=ConsumerData(name="Petar Petrović", phone="060111222"),
        received_at=received, purchase_date=date(2026, 11, 20), proof_of_purchase="Račun 1",
        consumer_request=ConsumerRequest.OPRAVKA, defect_description="Ne radi.", items=[ItemInput(name="Usisivač")],
        attachments=[AttachmentInput(filename="racun.pdf", data=data)] if data else []))


def test_two_computers_same_firm_then_offline_view_only(live, tmp_path):
    a = first_admin(live, tmp_path)
    entity = a.org.create_business_entity(a.ctx, EntityData(name="Trgovina d.o.o.", pib="123456789",
                                                           maticni_broj="12345678", city="Beograd"))
    p1 = a.org.create_store(a.ctx, entity, StoreData(name="Prodavnica Centar", code="P1"))
    p2 = a.org.create_store(a.ctx, entity, StoreData(name="Prodavnica Novi Sad", code="P2"))
    r1 = b2c(a, p1, data=b"%PDF-1.4 racun")
    # drugi računar: kod izdaje administrator, prodavac sa opsegom jedne prodavnice
    code = a.conn.create_device_code()
    reg = ServerConnection(HttpTransport(live.url)).register_device(code, "Prodavnica Novi Sad – kasa")
    op_id = a.users.create_user(a.ctx, "prodavac", "Prodavac NS", PASSWORD, Role.OPERATOR)
    _set_store_scope(a, op_id, p2, entity)
    b = computer(live.url, tmp_path, reg.device_token, "prodavac")
    # isti podaci, broj dodeljuje server (po prodavnici)
    assert b2c(b, p2).number == "1"
    assert b2c(a, p1).number == "2"
    with pytest.raises(PermissionDenied):
        b2c(b, p1)  # van opsega prodavca – odbija server
    assert len(a.conn.devices()) == 2
    # lokalne kopije: administrator vidi sve, prodavac samo svoju prodavnicu
    assert a.mode.sync() is not None and b.mode.sync() is not None
    rows_a, total_a = a.replica_rows()
    assert total_a == 3
    _rows_b, total_b = b.replica_rows()
    assert total_b == 1
    assert a.replica.store.attachments is not None and len(a.replica.store.attachments.ids()) == 1
    assert b.replica.store.attachments is not None and len(b.replica.store.attachments.ids()) == 0
    # prekid veze: pregled iz kopije radi, izmena se odbija i ništa se ne upisuje
    live.stop()
    got = a.complaints.get(a.ctx, r1.complaint_id)
    assert a.mode.status is Status.OFFLINE and got["complaint"].number == 1
    assert a.complaints.open_attachment(a.ctx, got["documents"][0].id) == ("racun.pdf", b"%PDF-1.4 racun")
    with pytest.raises(ValidationError, match="NIJE sačuvana"):
        b2c(a, p1)
    assert a.replica_rows()[1] == 3
    # veza se vraća
    live.start()
    assert a.mode.try_reconnect() and a.mode.online
    assert b2c(a, p1).number == "3"
    a.mode.sync()
    assert a.replica_rows()[1] == 4 and a.mode.status is Status.ONLINE


def _set_store_scope(pc: Computer, user_id, store_id, entity_id) -> None:  # noqa: ANN001
    from reklamacije.core.security.permissions import Scope

    pc.users.set_scopes(pc.ctx, user_id, [Scope(business_entity_id=entity_id, store_id=store_id, module="B2C")])


def test_sync_resumes_after_interruption_and_offline_login(live, tmp_path):
    a = first_admin(live, tmp_path)
    entity = a.org.create_business_entity(a.ctx, EntityData(name="Trgovina d.o.o.", pib="123456789",
                                                           maticni_broj="12345678", city="Beograd"))
    store = a.org.create_store(a.ctx, entity, StoreData(name="Prodavnica Centar", code="P1"))
    for _ in range(3):
        b2c(a, store)
    calls = {"n": 0}
    real = a.conn.changes

    def flaky(since: int, limit: int = 500):  # noqa: ANN202
        calls["n"] += 1
        if calls["n"] == 3:
            raise ConnectionLost("prekid")
        return real(since, limit)

    a.conn.changes = flaky  # type: ignore[method-assign]
    with pytest.raises(ConnectionLost):
        a.replica.sync(a.conn, a.ctx, page_size=5)
    kept = a.replica.cursor
    assert kept > 0  # primljeni delovi su sačuvani
    a.conn.changes = real  # type: ignore[method-assign]
    a.replica.sync(a.conn, a.ctx, page_size=5)
    assert a.replica.cursor > kept and a.replica_rows()[1] == 3
    # prijava bez veze: samo istom lozinkom; lozinka se ne čuva (samo heš)
    assert a.replica.offline_context("pogresna") is None
    ctx = a.replica.offline_context(PASSWORD)
    assert ctx is not None and ctx.user_id == a.ctx.user_id
    assert PASSWORD not in (a.replica.meta("server_provera_lozinke") or "")


def test_sync_writes_parents_before_children():
    """Proba opterećenja (11.12.2026): nadređeni zapisi se upisuju pre zavisnih, brisanja obrnuto – inače
    SQLite pri svakom upisu pretražuje zavisne tabele i prva sinhronizacija mnogo podataka traje satima."""
    from reklamacije.infrastructure.remote.replica import _parents_first

    page = [{"tabela": "complaint_items", "id": 1}, {"tabela": "complaints", "id": 2},
            {"tabela": "customers", "id": 3}, {"tabela": "complaints", "id": 4, "obrisano": True},
            {"tabela": "complaint_items", "id": 5, "obrisano": True}, {"tabela": "complaints", "id": 6}]
    assert [c["id"] for c in _parents_first(page)] == [5, 4, 3, 2, 6, 1]


def test_recomputed_deadlines_sync_to_second_computer(live, tmp_path):
    """Prijava vlasnika (14.12.2026): posle promene statusa server preračuna rokove (stari redovi obrisani,
    novi sa novim ID-jem) – drugi računar je upisivao nove pre brisanja starih i sinhronizacija je stala
    („UNIQUE constraint failed: complaint_deadlines“)."""
    a = first_admin(live, tmp_path)
    entity = a.org.create_business_entity(a.ctx, EntityData(name="Trgovina d.o.o.", city="Beograd"))
    store = a.org.create_store(a.ctx, entity, StoreData(name="Prodavnica Centar", code="P1"))
    r = b2c(a, store)
    code = a.conn.create_device_code()
    reg = ServerConnection(HttpTransport(live.url)).register_device(code, "Kasa")
    a.users.create_user(a.ctx, "prodavac", "Prodavac", PASSWORD, Role.OPERATOR)
    b = computer(live.url, tmp_path, reg.device_token, "prodavac")
    b.mode.sync()
    before = {d.id for d in b.mode.local["complaints"].get(b.ctx, r.complaint_id)["deadlines"].values()}
    b.mode.sync()
    seen = b.mode.change_count
    b.mode.sync()
    assert b.mode.change_count == seen  # ništa novo – kontrolna tabla se ne osvežava
    a.complaints.change_status(a.ctx, r.complaint_id, Status_.U_OBRADI)
    b.mode.sync()  # pre ispravke: IntegrityError
    assert b.mode.change_count == seen + 1
    after = b.mode.local["complaints"].get(b.ctx, r.complaint_id)["deadlines"]
    assert after and before.isdisjoint({d.id for d in after.values()})  # zaista novi redovi


def test_deleted_user_name_reused_syncs(live, tmp_path):
    """ADR-038: obrisan korisnik pa novi sa istim korisničkim imenom – kopija na računaru ne puca
    (korisničko ime je jedinstveno i u kopiji)."""
    a = first_admin(live, tmp_path)
    old = a.users.create_user(a.ctx, "prodavac", "Prodavac Stari", PASSWORD, Role.OPERATOR)
    a.mode.sync()
    a.users.delete_user(a.ctx, old)
    new = a.users.create_user(a.ctx, "prodavac", "Prodavac Novi", PASSWORD, Role.OPERATOR)
    a.users.update_user(a.ctx, new, "prodavac", "Prodavac Novi")
    a.mode.sync()
    assert [(u.username, u.display_name) for u in a.mode.local["users"].list_users(a.ctx)
            if u.username == "prodavac"] == [("prodavac", "Prodavac Novi")]


def test_deleted_store_disappears_from_other_computers(live, tmp_path):
    """ADR-069: brisanje prodavnice stiže i u kopiju drugog računara."""
    a = first_admin(live, tmp_path)
    entity = a.org.create_business_entity(a.ctx, EntityData(name="Trgovina d.o.o.", city="Beograd"))
    wrong = a.org.create_store(a.ctx, entity, StoreData(name="Greškom", code="X"))
    seller = a.users.create_user(a.ctx, "prodavac", "Prodavac", PASSWORD, Role.OPERATOR)
    a.users.set_scopes(a.ctx, seller, [Scope(business_entity_id=entity, store_id=wrong, module="B2C")])
    reg = ServerConnection(HttpTransport(live.url)).register_device(a.conn.create_device_code(), "Kasa")
    b = computer(live.url, tmp_path, reg.device_token, "admin")
    b.mode.sync()
    assert len(b.mode.local["org"].list_stores(b.ctx, entity)) == 1
    a.users.set_scopes(a.ctx, seller, [Scope(business_entity_id=entity, module="B2C")])  # nekadašnji opseg ostaje u bazi
    a.org.delete_store(a.ctx, wrong)
    b.mode.sync()
    assert b.mode.local["org"].list_stores(b.ctx, entity) == []


def test_store_account_seller_through_server(live, tmp_path):
    """ADR-038: prodavac se bira na serveru (za prijavu), ime mora biti sa spiska; posle ponovne prijave
    isti prodavac radi dalje; server ga upisuje uz reklamaciju."""
    a = first_admin(live, tmp_path)
    entity = a.org.create_business_entity(a.ctx, EntityData(name="Trgovina d.o.o.", city="Beograd"))
    store = a.org.create_store(a.ctx, entity, StoreData(name="Prodavnica Centar", code="P1"))
    code = a.conn.create_device_code()
    reg = ServerConnection(HttpTransport(live.url)).register_device(code, "Kasa")
    uid = a.users.create_user(a.ctx, "kasa1", "Prodavnica Centar", PASSWORD, Role.OPERATOR)
    a.users.set_sellers(a.ctx, uid, ["Marko Marković", "Ana Anić"])
    b = computer(live.url, tmp_path, reg.device_token, "kasa1")
    assert b.users.my_sellers(b.ctx) == ["Marko Marković", "Ana Anić"]
    with pytest.raises(ValidationError, match="prodavca"):
        b2c(b, store)
    with pytest.raises(ValidationError):
        b.conn.choose_seller("Neko Treći")
    ctx = b.conn.choose_seller("Ana Anić")
    assert ctx.seller == "Ana Anić"
    b.mode.ctx = b.conn.login("kasa1", PASSWORD, reg.device_token)  # npr. otključavanje posle isteka
    assert b.mode.ctx.seller == "Ana Anić"
    r = b2c(b, store)
    assert a.complaints.get(a.ctx, r.complaint_id)["complaint"].seller_name == "Ana Anić"


def test_notification_read_per_user_through_server(live, tmp_path):
    """ADR-039: svaki korisnik čita svoja obaveštenja; na računar stiže samo ono što je on pročitao."""
    from sqlalchemy import select

    from reklamacije.infrastructure.database.models import NotificationRead

    a = first_admin(live, tmp_path)
    entity = a.org.create_business_entity(a.ctx, EntityData(name="Trgovina d.o.o.", city="Beograd"))
    store = a.org.create_store(a.ctx, entity, StoreData(name="Prodavnica Centar", code="P1"))
    reg = ServerConnection(HttpTransport(live.url)).register_device(a.conn.create_device_code(), "Kasa")
    a.users.create_user(a.ctx, "prodavac", "Prodavac", PASSWORD, Role.OPERATOR)
    b = computer(live.url, tmp_path, reg.device_token, "prodavac")
    b2c(a, store)
    day = date(2026, 12, 9)
    a.settings.mark_read(a.ctx, a.settings.notifications(a.ctx, day)[0].id)
    assert a.settings.notifications(a.ctx, day) == []
    assert len(b.settings.notifications(b.ctx, day)) == 1
    assert a.mode.sync() is not None and b.mode.sync() is not None

    def reads(pc: Computer) -> int:
        with pc.replica.store.session() as s:
            return len(s.scalars(select(NotificationRead)).all())

    assert (reads(a), reads(b)) == (1, 0)
    live.stop()  # bez veze – isto stanje iz lokalne kopije
    assert a.settings.notifications(a.ctx, day) == []
    assert len(b.settings.notifications(b.ctx, day)) == 1


def test_individual_rights_apply_through_server(live, tmp_path):
    """ADR-032: pojedinačna prava koja administrator podesi važe na drugom računaru (proverava server)."""
    from reklamacije.core.security.permissions import Action

    a = first_admin(live, tmp_path)
    entity = a.org.create_business_entity(a.ctx, EntityData(name="Trgovina d.o.o.", city="Beograd"))
    store = a.org.create_store(a.ctx, entity, StoreData(name="Prodavnica Centar", code="P1"))
    r = b2c(a, store)
    code = a.conn.create_device_code()
    reg = ServerConnection(HttpTransport(live.url)).register_device(code, "Servis")
    uid = a.users.create_user(a.ctx, "servis", "Servis", PASSWORD, Role.OPERATOR,
                              frozenset({Action.EDIT, Action.APPROVE}))
    b = computer(live.url, tmp_path, reg.device_token, "servis")
    assert b.ctx.actions == {Action.EDIT, Action.APPROVE}
    with pytest.raises(PermissionDenied):  # unos novih reklamacija nije dat – odbija server
        b2c(b, store)
    b.complaints.change_status(b.ctx, r.complaint_id, Status_.U_OBRADI)
    b.complaints.change_status(b.ctx, r.complaint_id, Status_.PRIHVACENA)  # odluka je data
    row = next(u for u in a.users.list_users(a.ctx) if u.user_id == uid)
    assert row.actions == {Action.EDIT, Action.APPROVE}


def test_first_sync_reports_progress(live, tmp_path):
    """Prva sinhronizacija javlja napredak: izmene do 100 %, pa prilozi „n od ukupno“."""
    from reklamacije.infrastructure.remote.replica import SyncProgress

    a = first_admin(live, tmp_path)
    entity = a.org.create_business_entity(a.ctx, EntityData(name="Trgovina d.o.o.", city="Beograd"))
    store = a.org.create_store(a.ctx, entity, StoreData(name="Prodavnica Centar", code="P1"))
    for i in range(12):
        b2c(a, store, data=f"%PDF-1.4 racun {i}".encode() if i % 3 == 0 else None)
    a.replica.rebuild()
    seen: list[SyncProgress] = []
    statuses: list[str] = []
    a.mode.listeners.append(lambda: statuses.append(
        a.mode.progress.text if a.mode.syncing and a.mode.progress else ""))
    a.replica.sync(a.conn, a.ctx, page_size=10, progress=seen.append)
    changes = [p for p in seen if p.phase == "izmene"]
    files = [p for p in seen if p.phase == "prilozi"]
    assert len(changes) > 3 and changes[-1].percent == 100
    pcts = [p.percent or 0 for p in changes]
    assert pcts == sorted(pcts) and all(p.percent is not None for p in changes)
    assert [(p.done, p.total) for p in files] == [(1, 4), (2, 4), (3, 4), (4, 4)]
    assert files[-1].text == "prilozi 4 od 4" and changes[-1].text == "podaci 100 %"
    # kroz režim servera: statusna traka dobija napredak, a posle kraja ga više nema
    a.replica.rebuild()
    assert a.mode.sync() is not None
    assert any(s.startswith("podaci") for s in statuses) and "prilozi 4 od 4" in statuses
    assert a.mode.progress is None and not a.mode.syncing
    with a.replica.store.session() as s:  # nova kopija (servisi u testu drže staru vezu)
        assert s.execute(text("SELECT count(*) FROM complaints")).scalar() == 12
    # sledeća sinhronizacija (bez novih izmena) – ništa za preuzimanje
    seen.clear()
    a.replica.sync(a.conn, a.ctx, progress=seen.append)
    assert [p.phase for p in seen] == ["izmene"] and seen[0].total is None


def test_old_closed_attachments_are_fetched_on_demand(live, tmp_path, monkeypatch):
    """ADR-033: unapred se preuzimaju prilozi otvorenih i novijih reklamacija; stariji – sa servera kad zatreba."""
    from reklamacije.infrastructure.remote import replica as replica_mod

    a = first_admin(live, tmp_path)
    entity = a.org.create_business_entity(a.ctx, EntityData(name="Trgovina d.o.o.", city="Beograd"))
    store = a.org.create_store(a.ctx, entity, StoreData(name="Prodavnica Centar", code="P1"))
    r_open = b2c(a, store, data=b"%PDF-1.4 otvorena")
    r_old = b2c(a, store, data=b"%PDF-1.4 stara")
    a.complaints.change_status(a.ctx, r_old.complaint_id, Status_.STORNIRANA, "Greška u unosu.")
    r_removed = b2c(a, store, data=b"%PDF-1.4 uklonjena")  # uklonjen prilog se ne preuzima
    a.complaints.remove_attachment(a.ctx, a.complaints.get(a.ctx, r_removed.complaint_id)["documents"][0].id, "greška")
    monkeypatch.setattr(replica_mod, "RECENT_DAYS", 0)  # obe su „starije“ – presudi da li je zatvorena
    a.replica.rebuild()
    a.mode.local = {name: cls(a.replica.store) for name, cls in SERVICES.items()}
    result = a.replica.sync(a.conn, a.ctx)
    assert result.attachments == 1
    doc_open = a.complaints.get(a.ctx, r_open.complaint_id)["documents"][0].id
    doc_old = a.complaints.get(a.ctx, r_old.complaint_id)["documents"][0].id
    # uz vezu se stari prilog otvara sa servera
    assert a.complaints.open_attachment(a.ctx, doc_old)[1] == b"%PDF-1.4 stara"
    live.stop()
    assert a.complaints.open_attachment(a.ctx, doc_open)[1] == b"%PDF-1.4 otvorena"
    with pytest.raises(ValidationError, match="nije preuzet na ovaj računar"):
        a.complaints.open_attachment(a.ctx, doc_old)
    live.start()


def test_program_reads_lists_and_abilities_from_server(live, tmp_path, monkeypatch):
    """ADR-040: nova stavka na serveru stiže programu bez nadogradnje; radnja koju server ne ume se prepoznaje."""
    from reklamacije.core.complaints import lists
    from reklamacije.core.errors import NotSupported
    from reklamacije.infrastructure.remote import info

    a = first_admin(live, tmp_path)
    real = info.payload()
    try:
        a.mode.load_info()
        assert a.mode.info.supports("complaints", "send_to_inspection") and not a.mode.info.newer_program
        assert lists.current() == lists.BUILTIN
        # noviji server: nova vrsta robe, jedna radnja manje, noviji program
        newer = info.payload()
        newer["liste"]["vrste_robe"].append(["felna", "Felna"])
        newer["radnje"].remove("complaints.send_to_inspection")
        newer["revizija"] += 1
        monkeypatch.setattr(info, "payload", lambda: newer)
        a.mode.sync()  # stiže uz sinhronizaciju, bez ponovne prijave
        assert lists.category_name("felna") == "Felna" and a.mode.info.newer_program
        with pytest.raises(NotSupported, match="nadograditi server"):
            a.complaints.send_to_inspection(a.ctx, uuid.uuid4(), "Servis", date(2026, 12, 10), "")
        # bez veze: poslednje zapamćeno
        live.stop()
        lists.use(lists.BUILTIN)
        a.mode.online = False
        a.mode.load_info()
        assert lists.category_name("felna") == "Felna" and a.mode.info.newer_program
        live.start()
        a.mode.online = True
        # server pre ADR-040: nema adresu, nepoznata radnja ima jasnu poruku
        real_request = a.conn.transport.request

        def old(method, path, *args, **kwargs):  # noqa: ANN001, ANN202
            if path.endswith("/mogucnosti"):
                return 404, {"detail": "Not Found"}
            if path.endswith("/my_sellers"):
                return 404, {"greska": "Nepoznata radnja.", "vrsta": "NotFound"}
            return real_request(method, path, *args, **kwargs)

        monkeypatch.setattr(a.conn.transport, "request", old)
        a.mode.refresh_info()
        assert a.mode.info.actions is None and "akumulator" not in dict(lists.current().categories)
    finally:
        monkeypatch.setattr(info, "payload", lambda: real)
        lists.use(lists.BUILTIN)


def test_server_accepts_plain_text_from_list_and_rejects_unknown(live, tmp_path):
    from dataclasses import replace

    a = first_admin(live, tmp_path)
    entity = a.org.create_business_entity(a.ctx, EntityData(name="Trgovina d.o.o.", city="Beograd"))
    store = a.org.create_store(a.ctx, entity, StoreData(name="Prodavnica Centar", code="P1"))
    d = B2CInput(store_id=store, consumer=ConsumerData(name="Petar", phone="060111222"),
                 received_at=datetime(2026, 12, 9, 10), purchase_date=date(2026, 11, 20), proof_of_purchase="Račun 1",
                 consumer_request="opravka", receipt_method="licno", goods_category="akumulator",  # type: ignore[arg-type]
                 defect_description="Ne radi.", items=[ItemInput(name="Akumulator")])
    r = a.complaints.create_b2c(a.ctx, d)
    assert a.complaints.get(a.ctx, r.complaint_id)["complaint"].goods_category == "akumulator"
    with pytest.raises(ValidationError, match="Vrsta robe"):
        a.complaints.create_b2c(a.ctx, replace(d, goods_category="felna"))  # type: ignore[arg-type]


def test_activities_reach_second_computer_and_offline_copy(live, tmp_path):
    """ADR-041: administrator bira delatnost, drugi računar je dobija i vidi i bez veze."""
    a = first_admin(live, tmp_path)
    entity = a.org.create_business_entity(a.ctx, EntityData(name="Primer gume d.o.o.", city="Beograd"))
    reg = ServerConnection(HttpTransport(live.url)).register_device(a.conn.create_device_code(), "Kasa")
    a.users.create_user(a.ctx, "prodavac", "Prodavac", PASSWORD, Role.OPERATOR)
    b = computer(live.url, tmp_path, reg.device_token, "prodavac")
    a.org.set_activities(a.ctx, entity, ["gume"])
    assert b.org.get_business_entity(b.ctx, entity).activities == "gume"
    with pytest.raises(PermissionDenied):
        b.org.set_activities(b.ctx, entity, [])
    b.mode.sync()
    live.stop()
    assert b.org.get_business_entity(b.ctx, entity).activities == "gume" and b.mode.status is Status.OFFLINE


def test_audit_is_verified_through_server(live, server_db, tmp_path):
    """Izmena 17: „Proveri evidenciju aktivnosti“ i preko servera; lanac je zajednički, pa ga proverava sistemska veza."""
    a = first_admin(live, tmp_path)
    entity = a.org.create_business_entity(a.ctx, EntityData(name="Primer d.o.o.", city="Beograd"))
    assert a.audit.verify(a.ctx) == []
    reg = ServerConnection(HttpTransport(live.url)).register_device(a.conn.create_device_code(), "Kasa")
    a.users.create_user(a.ctx, "prodavac", "Prodavac", PASSWORD, Role.OPERATOR)
    b = computer(live.url, tmp_path, reg.device_token, "prodavac")
    with pytest.raises(PermissionDenied):
        b.audit.verify(b.ctx)
    with server_db.system.session() as s, s.begin():  # izmena van programa, zaobilaženjem zaštite baze
        assert s.scalar(text("SELECT count(*) FROM audit_logs WHERE tenant_id IS NULL"))  # tuđi zapisi postoje, a nisu greška
        s.execute(text("ALTER TABLE audit_logs DISABLE TRIGGER USER"))
        s.execute(text("UPDATE audit_logs SET action = 'x' WHERE object_id = :o"), {"o": str(entity)})
        s.execute(text("ALTER TABLE audit_logs ENABLE TRIGGER USER"))
    problems = a.audit.verify(a.ctx)
    assert problems and all(p.endswith("sadržaj je izmenjen") for p in problems)
    live.stop()
    for _ in range(2):  # prekid tokom radnje, pa rad bez veze
        with pytest.raises(ValidationError, match="samo uz vezu"):
            a.audit.verify(a.ctx)


def test_sign_ins_and_attempts_with_address(live, server_db, tmp_path):
    """ADR-053: administrator vidi prijave i pokušaje sa IP adresom; ukucano nepoznato ime se ne čuva celo."""
    from reklamacije.apps.desktop.presenters import access_row
    from reklamacije.core.services.audit import AuditFilter

    a = first_admin(live, tmp_path)
    tid = a.ctx.tenant_id
    conn = ServerConnection(HttpTransport(live.url))
    for user, password in (("admin", "pogresna-1"), ("admin", "pogresna-2"), ("tajna-lozinka", "x"), ("vlasnik", PASSWORD)):
        with pytest.raises(DomainError):
            conn.login(user, password, a.device_token)
    with pytest.raises(DomainError):
        conn.login("admin", PASSWORD, "nepoznat-uredjaj")
    with pytest.raises(DomainError):
        conn.register_device("AAAA-BBBB-CCCC", "Tuđi laptop")
    reg = conn.register_device(a.conn.create_device_code(), "Kasa")
    a.users.create_user(a.ctx, "prodavac", "Prodavac", PASSWORD, Role.OPERATOR)
    b = computer(live.url, tmp_path, reg.device_token, "prodavac")
    with pytest.raises(PermissionDenied):
        b.audit.access_log(b.ctx, tid, AuditFilter())

    log = a.audit.access_log(a.ctx, tid, AuditFilter())
    assert {e.ip for e in log} == {"127.0.0.1"}
    got = {(e.event, e.reason, e.user_name, e.name_hint, e.device_name): e.count for e in log}
    assert got[("prijava_odbijena", "lozinka", "Admin", "", "Kancelarija")] == 2  # isto u roku od sat – jedan red
    assert got[("prijava_odbijena", "nepoznat", "", "ta…", "Kancelarija")] == 1
    assert got[("prijava_odbijena", "uredjaj", "", "ad…", "")] == 1
    assert got[("kod_odbijen", "kod", "", "", "Tuđi laptop")] == 1
    assert got[("uredjaj_povezan", "", "", "", "Kasa")] == 1 and got[("prijava", "", "Prodavac", "", "Kasa")] == 1
    rows = [access_row(e) for e in log]
    wrong = next(r for r in rows if "pogrešna lozinka" in r[2])
    assert wrong[1] == "Admin" and wrong[2].startswith("Odbijena prijava – pogrešna lozinka (2 puta, od ")
    assert wrong[3:] == ["127.0.0.1 (sam server)", "Kancelarija (računar)"]
    assert ["Tuđi laptop (nije odobren)"] == [r[4] for r in rows if "Odbijen nov uređaj" in r[2]]

    with server_db.data.session() as s, pytest.raises(DBAPIError):  # uloga aplikacije ne čita tabelu direktno
        s.execute(text("SELECT 1 FROM access_log"))
    with server_db.system.session() as s, s.begin():
        s.execute(text("UPDATE access_log SET first_at = first_at - interval '91 days', last_at = last_at - interval '91 days'"))
    PlatformService(server_db.system).create_tenant(AuthContext(uuid.uuid4(), is_platform_owner=True), "Firma B")
    with pytest.raises(DomainError):
        conn.register_device("AAAA-BBBB-CCCC", "Laptop")  # novi red briše starije od 90 dana
    with server_db.system.session() as s:
        assert s.scalar(text("SELECT count(*) FROM access_log")) == 1
    assert a.audit.access_log(a.ctx, tid, AuditFilter()) == []  # dve firme: pokušaj bez uređaja nije ničiji


def test_catalog_per_firm_in_local_copy(live, tmp_path):
    """ADR-042: kopija prodavca sadrži artikle, partnere i potrošače samo njegove firme, odnosno prodavnice."""
    from reklamacije.core.services.catalog import PartnerData, ProductRow
    from reklamacije.infrastructure.database.models import Customer, Product

    a = first_admin(live, tmp_path)
    a.mode.load_info()  # kao pri prijavi u programu: bez toga se server smatra starijim
    cat = a.catalog
    cat.create_product(a.ctx, "Pre firme", "0")
    old = a.org.create_business_entity(a.ctx, EntityData(name="Firma A", city="Beograd"))
    cat.import_products(a.ctx, [ProductRow(f"A{i}", f"a{i}") for i in range(5)], entity_id=old)
    ours = a.org.create_business_entity(a.ctx, EntityData(name="Firma B", city="Beograd"))
    store_a = a.org.create_store(a.ctx, old, StoreData(name="PA", code="A1"))
    store_b = a.org.create_store(a.ctx, ours, StoreData(name="PB", code="B1"))
    b2c(a, store_a)
    b2c(a, store_b)
    cat.create_product(a.ctx, "B1", "b1", entity_id=ours)
    cat.create_partner(a.ctx, PartnerData(name="Partner A"), entity_id=old)
    cat.create_partner(a.ctx, PartnerData(name="Partner B"), entity_id=ours)
    reg = ServerConnection(HttpTransport(live.url)).register_device(a.conn.create_device_code(), "Kasa")
    uid = a.users.create_user(a.ctx, "prodavac", "Prodavac", PASSWORD, Role.OPERATOR)
    a.users.set_scopes(a.ctx, uid, [Scope(ours, store_b, None)])
    b = computer(live.url, tmp_path, reg.device_token, "prodavac")
    b.replica.sync(b.conn, b.ctx, page_size=2)  # mali delovi: firma stiže i uz ranije upisan artikal

    def copied(model) -> list[str]:  # noqa: ANN001
        with b.replica.store.session() as s:
            return sorted(s.scalars(select(model.name)))

    assert copied(Product) == ["B1", "Pre firme"] and copied(Customer) == ["Partner B", "Petar Petrović"]
    # zajednički artikal dodeljen drugoj firmi nestaje iz kopije; dodeljen ovoj ostaje
    assert cat.assign_to_entity(a.ctx, "products", old).assigned == 1
    b.mode.sync()
    assert copied(Product) == ["B1"]
    c = computer(live.url, tmp_path, a.device_token, "admin")
    c.replica.sync(c.conn, c.ctx, page_size=1)  # artikal je upisan pre firme kojoj je dodeljen
    live.stop()
    assert c.catalog.count_products(c.ctx, entity_id=old) == 6 and c.mode.status is Status.OFFLINE
    assert [p.name for p in b.catalog.search_partners(b.ctx, "", entity_id=ours)] == ["Partner B"]


@pytest.mark.parametrize("size", [1, 3])
def test_item_arrives_before_product_chosen_later(live, tmp_path, size):
    """ADR-080: u staroj reklamaciji izabran je kasnije dodat artikal; kopija od početka i kopija od ranije ne staju."""
    from reklamacije.core.services.complaints import ItemInput
    from reklamacije.infrastructure.database.models import ComplaintItem, Product

    a = first_admin(live, tmp_path)
    a.mode.load_info()
    entity = a.org.create_business_entity(a.ctx, EntityData(name="Firma A", city="Beograd"))
    store = a.org.create_store(a.ctx, entity, StoreData(name="PA", code="A1"))
    early = computer(live.url, tmp_path, a.device_token, "admin")
    early.replica.sync(early.conn, early.ctx)
    cid = b2c(a, store).complaint_id
    for i in range(5):
        a.catalog.create_product(a.ctx, f"Artikal {i}", f"x{i}", entity_id=entity)
    product = a.catalog.create_product(a.ctx, "Nov artikal", "novi", entity_id=entity)
    a.complaints.save_item(a.ctx, cid, ItemInput(name="Nov artikal", code="novi", product_id=product),
                           item_id=a.complaints.get(a.ctx, cid)["items"][0].id)
    for c in (early, computer(live.url, tmp_path, a.device_token, "admin")):
        c.replica.sync(c.conn, c.ctx, page_size=size)
        with c.replica.store.session() as s:
            assert s.scalar(select(ComplaintItem.product_id)) == product and len(s.scalars(select(Product)).all()) == 6


def test_older_server_gets_no_firm_for_catalog(live, tmp_path, monkeypatch):
    from dataclasses import replace

    a = first_admin(live, tmp_path)
    entity = a.org.create_business_entity(a.ctx, EntityData(name="Firma A", city="Beograd"))
    a.mode.load_info()
    seen: list[dict] = []
    real = a.conn.services["catalog"]

    class Spy:
        def __getattr__(self, name: str):  # noqa: ANN204
            def call(*args, **kwargs):  # noqa: ANN002, ANN003, ANN202
                seen.append(kwargs)
                return getattr(real, name)(*args, **kwargs)
            return call

    monkeypatch.setitem(a.conn.services, "catalog", Spy())
    for info, expected in ((replace(a.mode.info, actions=None), {}), (a.mode.info, {"entity_id": entity})):
        a.mode.info = info
        a.catalog.create_product(a.ctx, "X", "1", entity_id=entity)
        assert seen.pop() == expected


def test_report_for_selected_stores(live, tmp_path):
    """ADR-049: izbor prodavnica radi preko servera i iz kopije; stariji server odbija, ne vraća sve prodavnice."""
    from dataclasses import replace
    from datetime import date

    from reklamacije.core.complaints.enums import Module
    from reklamacije.core.errors import NotSupported
    from reklamacije.core.services.reports import ReportFilter

    a = first_admin(live, tmp_path)
    a.mode.load_info()
    entity = a.org.create_business_entity(a.ctx, EntityData(name="Firma A", city="Beograd"))
    stores = [a.org.create_store(a.ctx, entity, StoreData(name=f"P{i}", code=f"P{i}")) for i in (1, 2, 3)]
    for st in stores:
        b2c(a, st)
    f = ReportFilter(entity, Module.B2C, date(2020, 1, 1), date(2022, 12, 31))
    f = replace(f, date_from=date(datetime.now().year - 1, 1, 1), date_to=date(datetime.now().year + 1, 12, 31),
                store_ids=(stores[0], stores[2]))
    rep = a.reports.build_selected(a.ctx, "prodavnica", f)
    assert [r[0] for r in rep.rows] == ["P1", "P3"]
    a.reports.record_export(a.ctx, rep, f, "xlsx")
    info = a.mode.info
    assert info.actions is not None
    a.mode.info = replace(info, actions=frozenset(info.actions) - {"reports.build_selected"})
    with pytest.raises(NotSupported):
        a.reports.build_selected(a.ctx, "prodavnica", f)
    a.mode.info = info
    a.mode.sync()
    live.stop()
    assert [r[0] for r in a.reports.build_selected(a.ctx, "prodavnica", f).rows] == ["P1", "P3"]


def test_new_deadline_rules_reach_computers(live, server_db, tmp_path):
    """ADR-046: posle nadogradnje servera preračunati rokovi stižu i na računar koji je već sinhronizovan."""
    from reklamacije.core.services.settings import SettingsService
    from reklamacije.infrastructure.database.models import LegalRule
    from reklamacije.infrastructure.server_db.migrate import upgrade

    a = first_admin(live, tmp_path)
    entity = a.org.create_business_entity(a.ctx, EntityData(name="Trgovina d.o.o.", city="Beograd"))
    store = a.org.create_store(a.ctx, entity, StoreData(name="Prodavnica Centar", code="P1"))
    with server_db.system.session() as s, s.begin():  # stanje pre nadogradnje
        for rule in s.scalars(select(LegalRule)):
            rule.shift_if_nonworking = False
        s.execute(text("UPDATE alembic_version_server SET version_num = 's0012'"))
    r = a.complaints.create_b2c(a.ctx, B2CInput(
        store_id=store, consumer=ConsumerData(name="K", phone="060"), items=[ItemInput(name="X")],
        received_at=datetime(2026, 12, 5, 10), purchase_date=datetime(2026, 11, 1).date(), proof_of_purchase="R",
        defect_description="Ne radi", consumer_request=ConsumerRequest.OPRAVKA))
    a.mode.sync()

    def due() -> set[str]:
        return {str(d.due_date) for d in a.mode.local["complaints"].get(a.ctx, r.complaint_id)["deadlines"].values()}

    assert due() == {"2026-12-13", "2026-12-20"}
    upgrade(server_db.system.engine, "s0013")  # prava migracija s0013 nad bazom sa reklamacijom
    assert SettingsService(server_db.system).apply_changed_rules() == 1
    a.mode.sync()
    assert due() == {"2026-12-14", "2026-12-21"}


def test_program_survives_short_interruption(live, tmp_path, monkeypatch):
    """ADR-061: snimak se šalje i preuzima u delovima, a izgubljen odgovor ne kvari sadržaj."""
    from reklamacije.apps.server import video

    CHUNK = 1024 * 1024
    MP4 = b"\0\0\0\x18ftypisom" + os.urandom(3 * CHUNK)
    monkeypatch.setattr(video, "ffmpeg", lambda: None)
    monkeypatch.setattr(video, "PART", CHUNK)
    monkeypatch.setattr("reklamacije.apps.server.app.PART", CHUNK)
    monkeypatch.setattr("reklamacije.infrastructure.remote.connection.time.sleep", lambda _s: None)
    pc = first_admin(live, tmp_path)
    entity = pc.org.create_business_entity(pc.ctx, EntityData(name="Firma A d.o.o.", pib="100000001"))
    cid = b2c(pc, pc.org.create_store(pc.ctx, entity, StoreData(name="Centar", code="P1"))).complaint_id
    source = tmp_path / "snimak.mp4"
    source.write_bytes(MP4)
    transport, calls = pc.conn.transport, [0]
    real = {n: getattr(transport, n) for n in ("request", "download")}

    def shaky(name):  # noqa: ANN001, ANN202 – svaki treći zahtev stigne do servera, a odgovor se izgubi
        def call(*args, **kw):  # noqa: ANN002, ANN003, ANN202
            calls[0] += 1
            result = real[name](*args, **kw)
            if calls[0] % 3 == 0 and ("/deo" in args[0] or "/deo" in str(args[1]) or "/kraj" in str(args[1])):
                raise ConnectionLost("prekid")
            return result
        return call

    for n in real:
        monkeypatch.setattr(transport, n, shaky(n))
    seen: list[int] = []
    pc.conn.send_video(cid, source, lambda done, _total: seen.append(done))
    live.app.state.videos.wait_idle()
    doc = pc.complaints.get(pc.ctx, cid)["documents"][-1]
    pc.conn.fetch_video(doc.id, doc.size, tmp_path / "preuzet.mp4", lambda *_: None)
    assert (tmp_path / "preuzet.mp4").read_bytes() == MP4 and seen[-1] == len(MP4) and calls[0] > 9

    class Stop(Exception):
        pass

    def cancel(done: int, _total: int) -> None:
        if done:
            raise Stop

    with pytest.raises(Stop):
        pc.conn.send_video(cid, source, cancel)
    assert not list(live.app.state.videos.folder.iterdir())  # odustajanje briše i na serveru
    with pytest.raises(Stop):
        pc.conn.fetch_video(doc.id, doc.size, tmp_path / "pola.mp4", cancel)
    assert not (tmp_path / "pola.mp4").exists()
    pc.mode.sync()
    assert (local := pc.replica.store.attachments) and doc.blob_id not in local.ids()  # snimak se ne preuzima unapred
