# pyright: reportMissingImports=false
# (serverski paketi su u posebnoj grupi – CI za desktop ih ne instalira; vidi ADR-028)
"""API servera (7.2): vlasnik platforme, firma, poziv, uređaji, prijava tokenom, opoziv."""

from __future__ import annotations

import threading
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from reklamacije.apps.server.app import API, create_app
from reklamacije.core.services.audit import AuditService
from reklamacije.core.services.platform import PlatformService

from .conftest import PASSWORD

PC = {"naziv": "Prodavnica 1 – kasa", "os": "Windows 11", "verzija": "0.1.0"}


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 12, 10, 9, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def api(server_db, clock) -> TestClient:
    PlatformService(server_db.system, clock).create_owner("vlasnik", "Vlasnik Platforme", PASSWORD)
    return TestClient(create_app(server_db.system, server_db.data, clock), client=("127.0.0.1", 50000))


def login(api: TestClient, user: str, device_token: str | None = None, password: str = PASSWORD) -> dict:
    r = api.post(f"{API}/prijava", json={"korisnicko_ime": user, "lozinka": password, "token_uredjaja": device_token})
    assert r.status_code == 200, r.json()
    return r.json()


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def firm_with_admin(api: TestClient) -> tuple[str, str, dict]:
    """Vlasnik pravi firmu i poziv; administrator prihvata poziv sa prvog računara firme."""
    owner = login(api, "vlasnik")["token"]
    firm = api.post(f"{API}/platforma/firme", json={"naziv": "Gumapromet"}, headers=bearer(owner)).json()
    assert "id" in firm, firm
    code = api.post(f"{API}/platforma/firme/{firm['id']}/poziv", headers=bearer(owner)).json()["kod"]
    reg = api.post(f"{API}/pozivi/prihvati", json={"kod": code.lower().replace("-", " "), "korisnicko_ime": "admin",
                                                   "ime": "Admin Firme", "lozinka": PASSWORD,
                                                   "uredjaj": {**PC, "naziv": "Kancelarija"}})
    assert reg.status_code == 200, reg.json()
    return owner, firm["id"], reg.json()


def test_health(api):
    r = api.get(f"{API}/zdravlje")
    assert r.status_code == 200 and r.json()["status"] == "ok"


def test_owner_creates_firm_and_admin_joins_from_first_computer(api):
    owner, firm_id, reg = firm_with_admin(api)
    assert reg["firma_id"] == firm_id and reg["token_uredjaja"]
    assert [f["naziv"] for f in api.get(f"{API}/platforma/firme", headers=bearer(owner)).json()] == ["Gumapromet"]
    s = login(api, "admin", reg["token_uredjaja"])
    assert s["firma_id"] == firm_id
    me = api.get(f"{API}/ja", headers=bearer(s["token"])).json()
    assert me["uloga"] == "tenant_admin" and me["vlasnik_platforme"] is False
    # poziv je jednokratan
    code = api.post(f"{API}/platforma/firme/{firm_id}/poziv", headers=bearer(owner)).json()["kod"]
    body = {"kod": code, "korisnicko_ime": "drugi", "lozinka": PASSWORD, "uredjaj": PC}
    assert api.post(f"{API}/pozivi/prihvati", json=body).status_code == 200
    assert api.post(f"{API}/pozivi/prihvati", json={**body, "korisnicko_ime": "treci"}).status_code == 401


def test_firm_user_needs_registered_device(api):
    _owner, _firm, _reg = firm_with_admin(api)
    r = api.post(f"{API}/prijava", json={"korisnicko_ime": "admin", "lozinka": PASSWORD})
    assert r.status_code == 401 and "registrovan" in r.json()["greska"]
    r = api.post(f"{API}/prijava", json={"korisnicko_ime": "admin", "lozinka": PASSWORD, "token_uredjaja": "lazni"})
    assert r.status_code == 401


def test_device_code_registration_and_revocation(api):
    _owner, _firm, reg = firm_with_admin(api)
    admin = login(api, "admin", reg["token_uredjaja"])["token"]
    code = api.post(f"{API}/uredjaji/kod", headers=bearer(admin)).json()["kod"]
    pc2 = api.post(f"{API}/uredjaji/registracija", json={"kod": code, "uredjaj": PC}).json()
    assert api.post(f"{API}/uredjaji/registracija", json={"kod": code, "uredjaj": PC}).status_code == 401
    on_pc2 = login(api, "admin", pc2["token_uredjaja"])["token"]
    names = {d["naziv"]: d["status"] for d in api.get(f"{API}/uredjaji", headers=bearer(admin)).json()}
    assert names == {"Kancelarija": "active", "Prodavnica 1 – kasa": "active"}
    assert api.post(f"{API}/uredjaji/{pc2['uredjaj_id']}/opoziv", headers=bearer(admin)).status_code == 200
    r = api.get(f"{API}/ja", headers=bearer(on_pc2))  # sesija opozvanog računara odmah prestaje
    # vrsta greške kaže programu da je računar opozvan (briše lokalnu kopiju, 7.5)
    assert r.status_code == 401 and r.json()["vrsta"] == "DeviceRevoked" and "opozvan" in r.json()["greska"]
    r = api.post(f"{API}/prijava", json={"korisnicko_ime": "admin", "lozinka": PASSWORD,
                                         "token_uredjaja": pc2["token_uredjaja"]})
    assert r.status_code == 401 and r.json()["vrsta"] == "DeviceRevoked"
    assert api.get(f"{API}/ja", headers=bearer(admin)).status_code == 200  # ostali rade


def test_device_code_typed_loosely(api):
    """Kod nalepljen ili otkucan malim slovima, bez crtica, sa razmacima – prihvata se."""
    _owner, _firm, reg = firm_with_admin(api)
    admin = login(api, "admin", reg["token_uredjaja"])["token"]
    code = api.post(f"{API}/uredjaji/kod", headers=bearer(admin)).json()["kod"]
    loose = " " + code.replace("-", "").lower()[:6] + " " + code.replace("-", "").lower()[6:] + "\n"
    r = api.post(f"{API}/uredjaji/registracija", json={"kod": loose, "uredjaj": PC})
    assert r.status_code == 200 and r.json()["token_uredjaja"]


def test_device_code_expires(api, clock):
    _owner, _firm, reg = firm_with_admin(api)
    admin = login(api, "admin", reg["token_uredjaja"])["token"]
    code = api.post(f"{API}/uredjaji/kod", headers=bearer(admin)).json()["kod"]
    clock.now = clock.now.replace(day=12)
    assert api.post(f"{API}/uredjaji/registracija", json={"kod": code, "uredjaj": PC}).status_code == 401


def test_session_expiry_logout_and_permissions(api, clock):
    owner, firm_id, reg = firm_with_admin(api)
    admin = login(api, "admin", reg["token_uredjaja"])["token"]
    assert api.post(f"{API}/platforma/firme", json={"naziv": "X"}, headers=bearer(admin)).status_code == 403
    assert api.post(f"{API}/uredjaji/kod", headers=bearer(owner)).status_code == 403  # vlasnik nije u firmi
    assert api.post(f"{API}/odjava", headers=bearer(admin)).status_code == 200
    assert api.get(f"{API}/ja", headers=bearer(admin)).status_code == 401
    clock.now = clock.now.replace(hour=22)  # posle 12 sati
    assert api.get(f"{API}/ja", headers=bearer(owner)).status_code == 401
    assert api.get(f"{API}/ja").status_code == 401


def test_suspended_firm_cannot_log_in(api):
    owner, firm_id, reg = firm_with_admin(api)
    assert api.post(f"{API}/platforma/firme/{firm_id}/status", json={"status": "suspended"},
                    headers=bearer(owner)).status_code == 200
    r = api.post(f"{API}/prijava", json={"korisnicko_ime": "admin", "lozinka": PASSWORD,
                                         "token_uredjaja": reg["token_uredjaja"]})
    assert r.status_code == 403 and "nije aktivna" in r.json()["greska"]


def test_wrong_password_lockout_via_api(api):
    for _ in range(5):
        assert api.post(f"{API}/prijava", json={"korisnicko_ime": "vlasnik", "lozinka": "pogresna"}).status_code == 401
    r = api.post(f"{API}/prijava", json={"korisnicko_ime": "vlasnik", "lozinka": PASSWORD})
    assert r.status_code == 401 and "zaključan" in r.json()["greska"]


def test_concurrent_writes_keep_single_audit_chain(api, server_db):
    """Više računara istovremeno – lanac evidencije ostaje neprekinut (savetodavno zaključavanje)."""
    _owner, _firm, reg = firm_with_admin(api)
    errors: list[BaseException] = []

    def work() -> None:
        try:
            for _ in range(5):
                login(api, "admin", reg["token_uredjaja"])
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=work) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    assert AuditService(server_db.system).verify_chain() == []


def test_platform_owner_signs_in_only_on_the_server(api, server_db, clock):
    """Bezbednosni pregled Faze 7: vlasnik platforme se prijavljuje samo sa samog servera. Spolja –
    ista poruka kao pogrešna lozinka, bez provere lozinke i bez brojača (nalog se ne može zaključati)."""
    from sqlalchemy import select

    from reklamacije.infrastructure.database.models import User

    _owner, _firm, reg = firm_with_admin(api)
    remote = TestClient(create_app(server_db.system, server_db.data, clock), client=("192.168.1.50", 50000))
    for password in [PASSWORD] + ["pogresna"] * 6:
        r = remote.post(f"{API}/prijava", json={"korisnicko_ime": "vlasnik", "lozinka": password})
        assert r.status_code == 401 and r.json()["greska"] == "Pogrešno korisničko ime ili lozinka."
    with server_db.system.session() as s:
        owner = s.scalar(select(User).where(User.username == "vlasnik"))
        assert owner is not None and owner.failed_logins == 0 and owner.locked_until is None
    assert login(api, "vlasnik")["token"]  # sa servera i dalje radi (nije zaključan)
    # korisnik firme sa svog računara i dalje može spolja
    r = remote.post(f"{API}/prijava", json={"korisnicko_ime": "admin", "lozinka": PASSWORD,
                                           "token_uredjaja": reg["token_uredjaja"]})
    assert r.status_code == 200
    from reklamacije.infrastructure.database.models import AuditLog

    with server_db.system.session() as s:  # odbijeni pokušaji su u evidenciji
        assert len(s.scalars(select(AuditLog).where(AuditLog.action == "prijava.vlasnik_spolja_odbijena")).all()) == 7


def test_platform_owner_from_approved_addresses(server_db, clock):
    from reklamacije.apps.server.app import owner_networks

    PlatformService(server_db.system, clock).create_owner("vlasnik", "Vlasnik Platforme", PASSWORD)
    nets = owner_networks("192.168.1.10; 10.0.0.0/24, ")
    with pytest.raises(ValueError, match="10.0.0.300"):
        owner_networks("10.0.0.300")
    body = {"korisnicko_ime": "vlasnik", "lozinka": PASSWORD}
    for host, ok in (("192.168.1.10", True), ("10.0.0.77", True), ("192.168.1.11", False), ("10.0.1.1", False),
                     ("::1", True), ("fe80::1", False), ("testclient", False)):
        c = TestClient(create_app(server_db.system, server_db.data, clock, owner_from=nets), client=(host, 50000))
        assert (c.post(f"{API}/prijava", json=body).status_code == 200) is ok, host


def test_program_version_is_refreshed_after_upgrade(api):
    """Spisak računara pokazuje sadašnju verziju programa, a ne onu od dana kada je računar odobren."""
    _owner, _firm, reg = firm_with_admin(api)
    admin = login(api, "admin", reg["token_uredjaja"])["token"]

    def seen(**headers: str) -> str:
        r = api.get(f"{API}/uredjaji", headers=bearer(admin) | {k.replace("_", "-"): v for k, v in headers.items()})
        return next(d["verzija"] for d in r.json())

    first = seen()
    assert seen(X_Dnevnik_Verzija="0.9.0") == "0.9.0" != first
    assert seen(X_Dnevnik_Verzija="0.9.0", X_Dnevnik_Izmena="25") == "0.9.0 (izmena 25)"
    # bez zaglavlja ili sa neispravnim sadržajem ostaje poslednja poznata
    assert seen() == seen(X_Dnevnik_Verzija="<b>1.0</b>") == "0.9.0 (izmena 25)"
    assert seen(X_Dnevnik_Verzija="0.9.0", X_Dnevnik_Izmena="x") == "0.9.0"
