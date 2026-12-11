# pyright: reportMissingImports=false
# (serverski paketi su u posebnoj grupi – CI za desktop ih ne instalira; vidi ADR-028)
"""Servisi firme preko API-ja (7.3): kodiranje, zaštita, izolacija firmi, prilozi, podešavanja.

Ponašanje samih servisa proveravaju postojeći integracioni testovi, pokrenuti preko API-ja:
``pytest --api tests/integration``.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from reklamacije.apps.server.app import API, create_app
from reklamacije.core.complaints.enums import ConsumerRequest
from reklamacije.core.errors import NotFound, PermissionDenied, ValidationError
from reklamacije.core.services.complaints import AttachmentInput, B2CInput, ConsumerData, ItemInput
from reklamacije.core.services.org import EntityData, StoreData
from reklamacije.core.services.platform import PlatformService
from reklamacije.core.services.settings import SESSION_TIMEOUT_KEY
from reklamacije.infrastructure.remote.client import RemoteService
from reklamacije.infrastructure.server_db.models import ApiSession

from .conftest import PASSWORD

PC = {"naziv": "Kancelarija", "os": "Windows 11", "verzija": "0.1.0"}


@pytest.fixture
def api(server_db) -> TestClient:
    clock = lambda: datetime(2026, 12, 10, 9, 0, tzinfo=UTC)  # noqa: E731
    PlatformService(server_db.system, clock).create_owner("vlasnik", "Vlasnik Platforme", PASSWORD)
    return TestClient(create_app(server_db.system, server_db.data, clock), client=("127.0.0.1", 50000), raise_server_exceptions=False)


def _post(api: TestClient, path: str, body: dict | None = None, token: str | None = None) -> dict:
    r = api.post(f"{API}{path}", json=body, headers={"Authorization": f"Bearer {token}"} if token else {})
    assert r.status_code == 200, r.json()
    return r.json()


def firm(api: TestClient, name: str, admin: str) -> str:
    """Nova firma sa administratorom prijavljenim sa računara firme; vraća token prijave."""
    owner = _post(api, "/prijava", {"korisnicko_ime": "vlasnik", "lozinka": PASSWORD})["token"]
    fid = _post(api, "/platforma/firme", {"naziv": name}, owner)["id"]
    code = _post(api, f"/platforma/firme/{fid}/poziv", token=owner)["kod"]
    reg = _post(api, "/pozivi/prihvati", {"kod": code, "korisnicko_ime": admin, "lozinka": PASSWORD, "uredjaj": PC})
    return _post(api, "/prijava", {"korisnicko_ime": admin, "lozinka": PASSWORD,
                                   "token_uredjaja": reg["token_uredjaja"]})["token"]


def services(api: TestClient, login_token: str) -> dict[str, RemoteService]:
    def transport(path: str, body: dict, token: str) -> tuple[int, dict]:
        r = api.post(path, json=body, headers={"Authorization": f"Bearer {token}"})
        return r.status_code, r.json()

    return {n: RemoteService(n, transport, lambda _ctx: login_token, lambda: login_token)
            for n in ("org", "complaints", "settings")}


def setup_store(svc: dict) -> tuple:
    """Pravno lice i prodavnica preko API-ja (ctx se ne šalje – server ga zna iz tokena)."""
    entity = svc["org"].create_business_entity(None, EntityData(name="Trgovina d.o.o.", pib="123456789",
                                                                maticni_broj="12345678", city="Beograd"))
    store = svc["org"].create_store(None, entity, StoreData(name="Prodavnica Centar", code="P1"))
    return entity, store


def new_complaint(svc: dict, store, attachment: bytes | None = None):
    d = B2CInput(store_id=store, consumer=ConsumerData(name="Petar Petrović", phone="060111222"),
                 received_at=datetime(2026, 12, 9, 10), purchase_date=datetime(2026, 11, 20).date(),
                 proof_of_purchase="Račun 1", consumer_request=ConsumerRequest.OPRAVKA, defect_description="Ne radi.",
                 items=[ItemInput(name="Usisivač")],
                 attachments=[AttachmentInput(filename="racun.pdf", data=attachment)] if attachment else [])
    return svc["complaints"].create_b2c(None, d)


def test_firm_services_over_api_and_isolation_between_firms(api):
    a = services(api, firm(api, "Firma A", "admin_a"))
    b = services(api, firm(api, "Firma B", "admin_b"))
    _entity, store = setup_store(a)
    r = new_complaint(a, store, attachment=b"%PDF-1.4 racun")
    got = a["complaints"].get(None, r.complaint_id)
    assert r.number == "1" and got["complaint"].store_snapshot["name"] == "Prodavnica Centar"
    doc = got["documents"][0]
    assert a["complaints"].open_attachment(None, doc.id) == ("racun.pdf", b"%PDF-1.4 racun")
    # druga firma ne vidi ni reklamaciju, ni prilog, ni prodavnicu (RLS), niti može da je koristi
    with pytest.raises(NotFound):
        b["complaints"].get(None, r.complaint_id)
    with pytest.raises(NotFound):
        b["complaints"].open_attachment(None, doc.id)
    assert b["org"].list_business_entities(None) == []
    with pytest.raises(NotFound):
        b["org"].get_store(None, store)
    with pytest.raises((NotFound, PermissionDenied, ValidationError)):
        new_complaint(b, store)
    # numeracija je po prodavnici, dodeljuje je server
    _e, store_b = setup_store(b)
    assert new_complaint(b, store_b).number == "1"
    assert new_complaint(a, store).number == "2"


def test_attachments_unreachable_for_app_role(api, server_db):
    a = services(api, firm(api, "Firma A", "admin_a"))
    _e, store = setup_store(a)
    new_complaint(a, store, attachment=b"podaci")
    with server_db.system.session() as s:
        assert s.scalar(text("SELECT count(*) FROM blobs")) == 1
    with server_db.data.session() as s, pytest.raises(Exception, match="permission denied"):
        s.execute(text("SELECT count(*) FROM blob_chunks"))


def test_settings_are_per_firm(api):
    a = services(api, firm(api, "Firma A", "admin_a"))
    b = services(api, firm(api, "Firma B", "admin_b"))
    a["settings"].set_int(None, SESSION_TIMEOUT_KEY, 15)
    assert a["settings"].get_int(SESSION_TIMEOUT_KEY) == 15
    assert b["settings"].get_int(SESSION_TIMEOUT_KEY) == 10
    with pytest.raises(PermissionDenied):  # na serveru praznike vodi vlasnik platforme (ADR-029)
        a["settings"].add_holiday(None, datetime(2027, 1, 7).date(), "Božić")


def test_request_validation_and_forbidden_payloads(api, server_db):
    token = firm(api, "Firma A", "admin_a")
    h = {"Authorization": f"Bearer {token}"}

    def call(path: str, body: dict) -> tuple[int, dict]:
        r = api.post(f"{API}/servis/{path}", json=body, headers=h)
        return r.status_code, r.json()

    assert call("org/list_business_entities", {})[0] == 200
    assert api.post(f"{API}/servis/org/list_business_entities", json={}).status_code == 401
    # nepoznat servis/metoda, interna metoda, metoda bez prava za program
    assert call("nepostoji/x", {})[0] == 404
    assert call("complaints/scoped", {})[0] == 404
    assert call("complaints/referenced_blob_ids", {})[0] == 404
    assert call("complaints/_store_blobs", {})[0] == 404
    assert call("transfer/export_tenant", {"args": ["/tmp/x.zip"]})[0] == 404  # putanje na serveru – nikad
    # ctx se ne prima od programa – ni kao argument, ni kao AuthContext
    assert call("org/list_business_entities", {"kwargs": {"ctx": None}})[0] == 400
    fake = {"$dc": "reklamacije.core.security.permissions.AuthContext", "f": {}}
    assert call("org/get_store", {"args": [fake]})[0] == 400
    # zapisi baze (ORM) i nepoznate klase se ne primaju od programa
    assert call("org/get_store", {"args": [{"$orm": "reklamacije.infrastructure.database.models.Store",
                                            "f": {}}]})[0] == 400
    assert call("org/get_store", {"args": [{"$dc": "os.system", "f": {}}]})[0] == 400
    # pogrešan broj argumenata → 400, ne greška servera
    assert call("org/get_store", {"args": []})[0] == 400
    # neočekivana greška ne otkriva detalje
    status, body = call("org/get_store", {"args": ["nije-uuid"]})
    assert status in (400, 404, 500) and "Traceback" not in str(body) and "nije-uuid" not in str(body)
    # prevelik zahtev se odbija pre čitanja; zahtev bez dužine se ne prima
    r = api.post(f"{API}/servis/org/list_business_entities", content=b"{}",
                 headers={**h, "Content-Type": "application/json", "Content-Length": str(73 * 1024 * 1024)})
    assert r.status_code == 413
    with server_db.system.session() as s:
        assert s.query(ApiSession).count() == 2  # vlasnik + administrator


def test_platform_owner_manages_holidays_for_all_firms(api, server_db):
    from reklamacije.core.services import deadlines
    from reklamacije.infrastructure.database.models import AuditLog

    admin_token = firm(api, "Firma A", "admin_a")
    a = services(api, admin_token)
    _e, store = setup_store(a)
    new_complaint(a, store)
    a["settings"].set_int(None, deadlines.REMINDER_KEY, 7)
    owner = _post(api, "/prijava", {"korisnicko_ime": "vlasnik", "lozinka": PASSWORD})["token"]
    _post(api, "/platforma/praznici", {"dan": "2027-01-07", "naziv": "Božić"}, owner)
    r = api.post(f"{API}/platforma/praznici", json={"dan": "2027-01-07", "naziv": "Duplikat"},
                 headers={"Authorization": f"Bearer {owner}"})
    assert r.status_code == 400
    # firma vidi praznik (radnja bez ctx preko servisa), ali ne može da ga menja
    assert [h.name for h in a["settings"].list_holidays(2027)] == ["Božić"]
    r = api.post(f"{API}/platforma/praznici", json={"dan": "2027-01-08", "naziv": "X"},
                 headers={"Authorization": f"Bearer {admin_token}"})
    assert r.status_code == 403
    assert api.get(f"{API}/platforma/praznici", headers={"Authorization": f"Bearer {admin_token}"}).status_code == 403
    assert [p["naziv"] for p in api.get(f"{API}/platforma/praznici?godina=2027",
                                        headers={"Authorization": f"Bearer {owner}"}).json()] == ["Božić"]
    _post(api, "/platforma/praznici/2027-01-07/uklanjanje", token=owner)
    assert a["settings"].list_holidays(2027) == []
    with server_db.system.session() as s:
        acts = sorted(x.action for x in s.query(AuditLog).filter(AuditLog.object_type == "holiday"))
        assert acts == ["praznik.dodat", "praznik.uklonjen"]  # sat u testu stoji – redosled po nazivu
        # preračun rokova za sve firme (sistemska veza, bez konteksta firme) koristi podešavanje te firme
        tenant = s.scalar(text("SELECT tenant_id FROM complaints LIMIT 1"))
        assert deadlines.reminder_days(s, tenant) == 7
        assert deadlines.reminder_days(s) == deadlines.DEFAULT_DAYS_BEFORE
