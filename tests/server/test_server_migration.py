# pyright: reportMissingImports=false
# (serverski paketi su u posebnoj grupi – CI za desktop ih ne instalira; vidi ADR-028)
"""Podfaza 7.5: prelazak firme lokalno → server, opoziv računara, ograničen rad bez veze.

Pravi HTTP (uvicorn na ovom računaru, urllib u programu) i prava lokalna baza (SQLCipher)."""

from __future__ import annotations

import os
import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select, update

from reklamacije.apps.server import app as server_app
from reklamacije.core.complaints.enums import ConsumerRequest
from reklamacije.core.errors import AuthenticationError, ConflictError, DeviceRevoked, ValidationError
from reklamacije.core.security.permissions import Role
from reklamacije.core.services.auth import AuthService
from reklamacije.core.services.complaints import AttachmentInput, B2CInput, ComplaintService, ConsumerData, ItemInput
from reklamacije.core.services.org import EntityData, OrgService, StoreData
from reklamacije.core.services.setup import SetupService
from reklamacije.core.services.transfer import DataTransferService
from reklamacije.infrastructure.database.datastore import DataStore
from reklamacije.infrastructure.database.models import Complaint, User
from reklamacije.infrastructure.paths import AppPaths, ensure_layout
from reklamacije.infrastructure.remote import config as remote_config
from reklamacije.infrastructure.remote.config import ServerConfig
from reklamacije.infrastructure.remote.connection import ServerConnection
from reklamacije.infrastructure.remote.http import HttpTransport
from reklamacije.infrastructure.remote.mode import OFFLINE_WRITE, Status
from reklamacije.infrastructure.remote.replica import LAST_CONTACT, OFFLINE_EXPIRED
from reklamacije.infrastructure.security.keystore import MemoryKeyStore

from .conftest import PASSWORD
from .test_desktop_server_mode import b2c, computer, first_admin, live  # noqa: F401 – fixture

PDF = b"%PDF-1.4 racun " + os.urandom(150_000)  # ne sažima se – izvoz u više delova pri malom delu slanja


def _local_firm(tmp_path):
    """Firma koja radi lokalno (kao danas): administrator, prodavac, 3 reklamacije, prilog."""
    paths = ensure_layout(AppPaths(tmp_path / "lokalno"))
    store = DataStore(paths, MemoryKeyStore())
    store.create_new()
    tid, admin_id = SetupService(store).create_local_installation("Lokalna firma d.o.o.", "sef", "Šef", PASSWORD)
    auth = AuthService(store)
    ctx = auth.context(admin_id, tid)
    org = OrgService(store)
    entity = org.create_business_entity(ctx, EntityData(name="Trgovina d.o.o.", pib="123456789",
                                                        maticni_broj="12345678", city="Beograd"))
    shop = org.create_store(ctx, entity, StoreData(name="Prodavnica Centar", code="P1"))
    from reklamacije.core.services.users import UserService

    UserService(store).create_user(ctx, "kasir", "Kasir", PASSWORD, Role.OPERATOR)
    complaints = ComplaintService(store)
    for i in range(3):
        complaints.create_b2c(ctx, B2CInput(
            store_id=shop, consumer=ConsumerData(name=f"Kupac {i}", phone="060111222"),
            received_at=datetime(2026, 12, 1, 10), purchase_date=date(2026, 11, 20), proof_of_purchase="Račun",
            consumer_request=ConsumerRequest.OPRAVKA, defect_description="Ne radi.", items=[ItemInput(name="Usisivač")],
            attachments=[AttachmentInput(filename="racun.pdf", data=PDF)] if i == 0 else []))
    export = tmp_path / "izvoz.zip"
    DataTransferService(store).export_tenant(ctx, export)
    return store, ctx, shop, export


def _owner(url: str) -> ServerConnection:
    owner = ServerConnection(HttpTransport(url))
    owner.login("vlasnik", PASSWORD, "")
    return owner


def _migration_code(url: str) -> str:
    owner = _owner(url)
    status, body = owner.transport.request("POST", "/api/v1/platforma/prelazak/kod", None, owner.token)
    assert status == 200 and isinstance(body, dict)
    return body["kod"]


def test_local_firm_moves_to_server(live, tmp_path, monkeypatch):
    monkeypatch.setattr(server_app, "UPLOAD_PART", 64 * 1024)  # slanje u više delova
    store, ctx, shop, export = _local_firm(tmp_path)
    code = _migration_code(live.url)
    conn = ServerConnection(HttpTransport(live.url))
    progress: list[int] = []
    # pogrešna lozinka administratora: ništa se ne upisuje, kod ostaje važeći
    with pytest.raises(AuthenticationError):
        conn.migrate(export, code, "sef", "pogresna", "Kancelarija")
    with pytest.raises(AuthenticationError):  # prodavac nije administrator firme
        conn.migrate(export, code, "kasir", PASSWORD, "Kancelarija")
    reg = conn.migrate(export, code, "sef", PASSWORD, "Kancelarija", progress=lambda s, t: progress.append(s))
    assert reg.tenant_id == ctx.tenant_id and reg.user_id == ctx.user_id
    assert len(progress) > 2 and progress[-1] == export.stat().st_size
    # isti kod drugi put ne važi; nov kod za istu firmu – firma već postoji
    with pytest.raises(AuthenticationError):
        conn.migrate(export, code, "sef", PASSWORD, "Kancelarija")
    with pytest.raises(ConflictError, match="već postoji"):
        conn.migrate(export, _migration_code(live.url), "sef", PASSWORD, "Kancelarija")
    # rad sa servera: ista firma, isti korisnici i lozinke, prilog, numeracija se nastavlja
    pc = computer(live.url, tmp_path, reg.device_token, "sef")
    assert pc.ctx.tenant_id == ctx.tenant_id and pc.ctx.role is Role.TENANT_ADMIN
    rows, total = pc.complaints.rows(pc.ctx, __import__("reklamacije.core.services.complaints",
                                                         fromlist=["SearchFilter"]).SearchFilter())
    assert total == 3
    later = datetime.now(UTC).date() + timedelta(days=400)
    assert pc.settings.notifications(pc.ctx, later)  # podsetnici nisu deo izvoza (ADR-082)
    first = min(rows, key=lambda r: r.number)
    full = pc.complaints.get(pc.ctx, first.id)
    docs = full["documents"]
    assert docs and pc.complaints.open_attachment(pc.ctx, docs[0].id)[1] == PDF
    assert b2c(pc, shop).number == "4"
    # drugi korisnik iz lokalne baze: novi računar (kod od administratora), stara lozinka
    reg2 = ServerConnection(HttpTransport(live.url)).register_device(pc.conn.create_device_code(), "Kasa")
    kasir = computer(live.url, tmp_path, reg2.device_token, "kasir")
    assert kasir.ctx.role is Role.OPERATOR
    # lokalna baza: označena kao prebačena (arhiva), podaci ostaju
    DataTransferService(store).record_moved_to_server(ctx, live.url)
    moved = DataTransferService(store).moved_to_server()
    assert moved is not None and moved[0] == live.url
    with store.session() as s:
        assert len(s.scalars(select(Complaint)).all()) == 3


def test_migration_refuses_taken_usernames_and_platform_owner(live, tmp_path):
    first_admin(live, tmp_path)  # druga firma na serveru već ima korisnika "admin"
    store, ctx, _shop, _export = _local_firm(tmp_path)
    with store.session() as s, s.begin():
        s.execute(update(User).where(User.username == "kasir").values(username="admin"))
    export = tmp_path / "izvoz2.zip"
    DataTransferService(store).export_tenant(ctx, export)
    conn = ServerConnection(HttpTransport(live.url))
    code = _migration_code(live.url)
    with pytest.raises(ConflictError, match="admin"):
        conn.migrate(export, code, "sef", PASSWORD, "Kancelarija")
    # izvoz koji bi napravio vlasnika platforme se ne prima
    with store.session() as s, s.begin():
        s.execute(update(User).where(User.username == "admin").values(username="kasir2", is_platform_owner=True))
    DataTransferService(store).export_tenant(ctx, export)
    with pytest.raises(ValidationError, match="vlasnika platforme"):
        conn.migrate(export, code, "sef", PASSWORD, "Kancelarija")
    # ništa nije upisano – firma ne postoji, kod i dalje važi
    with store.session() as s, s.begin():
        s.execute(update(User).where(User.username == "kasir2").values(is_platform_owner=False))
    DataTransferService(store).export_tenant(ctx, export)
    assert conn.migrate(export, code, "sef", PASSWORD, "Kancelarija").tenant_id == ctx.tenant_id


def test_damaged_upload_and_code_rules(live, tmp_path):
    _store, _ctx, _shop, export = _local_firm(tmp_path)
    conn = ServerConnection(HttpTransport(live.url))
    with pytest.raises(AuthenticationError):
        conn.migrate(export, "AAAA-BBBB-CCCC", "sef", PASSWORD, "Kancelarija")
    # kod za prelazak izdaje samo vlasnik platforme
    admin = first_admin(live, tmp_path)
    status, _ = admin.conn.transport.request("POST", "/api/v1/platforma/prelazak/kod", None, admin.conn.token)
    assert status == 403
    # oštećen fajl (drugi sadržaj od najavljenog) se odbija
    code = _migration_code(live.url)
    t = conn.transport
    _s, start = t.request("POST", "/api/v1/prelazak/pocetak", {"kod": code, "velicina": 4, "sha256": "0" * 64})
    assert isinstance(start, dict)
    st, _ = t.request("PUT", f"/api/v1/prelazak/{start['id']}/deo?od=0", token="pogresna-tajna", raw=b"abcd")
    assert st == 401
    st, _ = t.request("PUT", f"/api/v1/prelazak/{start['id']}/deo?od=0", token=start["tajna"], raw=b"abcd")
    assert st == 200
    st, body = t.request("POST", f"/api/v1/prelazak/{start['id']}/kraj",
                         {"korisnicko_ime": "sef", "lozinka": PASSWORD, "uredjaj": {"naziv": "X"}}, token=start["tajna"])
    assert st == 400 and isinstance(body, dict) and "oštećen" in body["greska"]


def test_revoked_device_loses_its_copy(live, tmp_path):
    a = first_admin(live, tmp_path)
    reg = ServerConnection(HttpTransport(live.url)).register_device(a.conn.create_device_code(), "Kasa")
    paths = ensure_layout(AppPaths(tmp_path / "racunar-b"))
    ks = MemoryKeyStore()
    cfg = ServerConfig(url=live.url, device_id=reg.device_id, tenant_id=reg.tenant_id, device_name="Kasa")
    remote_config.save(paths, cfg, ks, reg.device_token)
    b = computer(live.url, tmp_path, reg.device_token, "admin")
    b.replica.close()  # kopija ovog „računara“ pod njegovim folderom podataka
    from reklamacije.infrastructure.remote.replica import Replica

    b.replica = Replica(cfg.replica_paths(paths, b.ctx.user_id), ks)
    b.replica.open()
    b.mode.replica = b.replica
    b.mode.sync()
    assert b.mode.status is Status.ONLINE
    a.conn.revoke_device(reg.device_id)
    # sledeći poziv: server odbija računar; program prestaje da radi sa kopijom
    with pytest.raises(DeviceRevoked):
        b.org.list_business_entities(b.ctx)
    assert b.mode.revoked and b.mode.status is Status.REVOKED
    with pytest.raises(DeviceRevoked):
        b.org.list_business_entities(b.ctx)  # ni iz kopije
    with pytest.raises(DeviceRevoked):
        ServerConnection(HttpTransport(live.url)).login("admin", PASSWORD, reg.device_token)
    b.replica.close()
    key_name = DataStore(b.replica.paths, ks).key_name
    assert ks.get(key_name) is not None
    remote_config.forget_device(paths, ks, cfg)
    assert not (paths.root / remote_config.REPLICA_DIR).exists()
    assert ks.get(key_name) is None and cfg.device_token(ks) is None and remote_config.load(paths) is None


def test_offline_view_is_limited_and_relogin_needed(live, tmp_path):
    a = first_admin(live, tmp_path)
    a.mode.sync()
    # rad bez veze, prijava bez veze: dozvoljen pregled
    ctx = a.replica.offline_context(PASSWORD)
    assert ctx is not None
    a.conn.token = None  # kao prijava bez veze (nema prijave na serveru)
    a.mode.online = False
    assert a.org.list_business_entities(a.ctx) == []
    with pytest.raises(ValidationError, match="NIJE sačuvana"):
        a.org.create_business_entity(a.ctx, EntityData(name="X", pib="123456789", maticni_broj="12345678"))
    assert OFFLINE_WRITE
    # server je dostupan, ali nema prijave → „prijavite se ponovo“, i dalje samo pregled
    assert a.mode.try_reconnect() is False
    assert a.mode.needs_login and a.mode.status is Status.RELOGIN
    # posle 7 dana bez veze: pregled zaključan, prijava bez veze odbijena
    old = (datetime.now(UTC) - timedelta(days=8)).isoformat()
    a.replica.set_meta(**{LAST_CONTACT: old})
    a.mode.needs_login = False
    assert a.mode.status is Status.LOCKED
    with pytest.raises(ValidationError, match="zaključan"):
        a.org.list_business_entities(a.ctx)
    with pytest.raises(AuthenticationError, match=OFFLINE_EXPIRED[:30]):
        a.replica.offline_context(PASSWORD)
    # nova prijava uz vezu otključava
    a.conn.login("admin", PASSWORD, a.device_token)
    a.replica.remember_login(PASSWORD, a.conn.context())
    assert not a.replica.offline_expired()
    assert uuid.UUID(int=0) != a.ctx.user_id


def test_migration_blob_with_existing_id_must_match(server_db, live, tmp_path):
    """Prilog čiji ID već postoji na serveru prihvata se samo sa istim sadržajem (ponovljen pokušaj) –
    inače bi nova firma dobila zapis koji pokazuje na tuđi prilog."""
    import json
    import zipfile

    _store, ctx, _shop, export = _local_firm(tmp_path)
    with zipfile.ZipFile(export) as z:
        bids = list(json.loads(z.read("manifest.json"))["blobs"])
        content = {b: z.read(f"blobs/{b}") for b in bids}
    attachments = server_db.system.attachments
    assert attachments is not None and bids
    first = uuid.UUID(bids[0])
    attachments.put_with_id(first, b"tudji sadrzaj")
    conn = ServerConnection(HttpTransport(live.url))
    code = _migration_code(live.url)
    with pytest.raises(ConflictError, match="drugim sadržajem"):
        conn.migrate(export, code, "sef", PASSWORD, "Kancelarija")
    with server_db.system.session() as s:  # ništa nije upisano
        assert s.scalar(select(Complaint.id).where(Complaint.tenant_id == ctx.tenant_id)) is None
    # isti sadržaj (npr. ostao od ranijeg neuspelog pokušaja) – prelazak uspeva
    with server_db.system.engine.begin() as c:
        from sqlalchemy import text

        c.execute(text("DELETE FROM blob_chunks WHERE blob_id = :b"), {"b": first})
        c.execute(text("DELETE FROM blobs WHERE id = :b"), {"b": first})
    attachments.put_with_id(first, content[bids[0]])
    assert conn.migrate(export, code, "sef", PASSWORD, "Kancelarija").tenant_id == ctx.tenant_id


def test_stale_uploads_are_removed_on_start(tmp_path):
    """Nedovršen izvoz firme iz ranijeg rada servera ne ostaje na disku (lični podaci)."""
    folder = tmp_path / "prelazak"
    folder.mkdir()
    stale = folder / f"{uuid.uuid4().hex}-abc.zip"
    stale.write_bytes(b"stari izvoz")
    other = folder / "napomena.txt"
    other.write_text("ostaje")
    uploads = server_app.Uploads(folder, lambda: datetime.now(UTC))
    assert not stale.exists() and other.exists()
    upload_id, _secret = uploads.start("KOD", 10, "0" * 64)
    assert len(list(folder.glob(f"{upload_id}-*.zip"))) == 1
