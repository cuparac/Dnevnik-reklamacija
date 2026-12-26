# pyright: reportMissingImports=false
"""Reklamacije na telefonu (ADR-048): odobravanje, prijava, opseg prava, pregled i izmene, zaštita stranice."""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from reklamacije.apps.server import phone
from reklamacije.apps.server.app import API, create_app
from reklamacije.core.security.permissions import AuthContext, Role, Scope
from reklamacije.core.services.auth import MAX_FAILED, AuthService
from reklamacije.core.services.org import StoreData
from reklamacije.core.services.platform import PlatformService
from reklamacije.core.services.server_access import DeviceInfo, ServerAccessService
from reklamacije.core.services.users import UserService
from reklamacije.infrastructure.server_db.store import request_context

from .conftest import PASSWORD
from .test_server_services import firm, new_complaint, services, setup_store

T = f"{API}/telefon"
H = {"X-Dnevnik-Telefon": "1"}
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 40


class Clock:
    now = datetime(2026, 12, 10, 9, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


class Env:
    def __init__(self, db) -> None:  # noqa: ANN001
        self.db, self.clock = db, Clock()
        PlatformService(db.system, self.clock).create_owner("vlasnik", "Vlasnik", PASSWORD)
        self.app = create_app(db.system, db.data, self.clock)
        self.pc = TestClient(self.app, client=("127.0.0.1", 50000))
        self.token = firm(self.pc, "Firma A", "admin")
        self.svc = services(self.pc, self.token)
        self.entity, self.store = setup_store(self.svc)
        self.other = self.svc["org"].create_store(None, self.entity, StoreData(name="Prodavnica Jug", code="P2"))
        self.access = ServerAccessService(db.system, self.clock)
        self.ctx: AuthContext = self.access.authenticate(self.token)

    def code(self) -> str:
        return self.access.create_device_code(self.ctx)

    def phone(self) -> TestClient:
        """Pregledač telefona: adresa van servera, HTTPS (kolačići su samo za HTTPS)."""
        return TestClient(self.app, base_url="https://telefon.example", client=("203.0.113.7", 40000), headers=H)

    def approved(self) -> TestClient:
        p = self.phone()
        r = p.post(f"{T}/registracija", json={"kod": self.code(), "naziv": "Marko", "sistem": "Android", "kolacic": True})
        assert r.status_code == 200 and "token_uredjaja" not in r.json(), r.text
        return p

    def signed_in(self, user: str = "admin") -> TestClient:
        p = self.approved()
        r = p.post(f"{T}/prijava", json={"korisnicko_ime": user, "lozinka": PASSWORD, "kolacic": True})
        assert r.status_code == 200 and "token" not in r.json(), r.text
        return p

    def user(self, name: str, role: Role, store: uuid.UUID, sellers: tuple[str, ...] = ()) -> None:
        with request_context(self.ctx.tenant_id, self.ctx.user_id):
            users = UserService(self.db.system, self.clock)
            uid = users.create_user(self.ctx, name, name.title(), PASSWORD, role)
            users.set_scopes(self.ctx, uid, [Scope(business_entity_id=self.entity, store_id=store, module="B2C")])
            if sellers:
                users.set_sellers(self.ctx, uid, list(sellers))


@pytest.fixture
def env(server_db) -> Env:
    return Env(server_db)


def test_unapproved_phone_cannot_guess_passwords_or_lock_accounts(env):
    p = env.phone()
    assert p.get(f"{T}/stanje").json() == {"odobren": False}
    for _ in range(MAX_FAILED + 2):
        r = p.post(f"{T}/prijava", json={"korisnicko_ime": "admin", "lozinka": "pogresna", "kolacic": True})
        assert r.status_code == 401 and r.json()["vrsta"] == "DeviceRevoked"
    AuthService(env.db.system, env.clock).login("admin", PASSWORD)  # nalog nije zaključan
    assert p.post(f"{T}/registracija", json={"kod": "AAAA-BBBB-CCCC", "naziv": "X"}).status_code == 401


def test_approval_sign_in_idle_and_sign_out(env):
    p = env.approved()
    assert p.get(f"{T}/stanje").json() == {"odobren": True}
    assert p.get(f"{T}/ja").json()["vrsta"] == "SessionExpired"
    r = p.post(f"{T}/prijava", json={"korisnicko_ime": "admin", "lozinka": PASSWORD, "kolacic": True})
    cookies = r.headers.get_list("set-cookie")
    assert len(cookies) == 2
    for c in cookies:
        assert "HttpOnly" in c and "Secure" in c and "samesite=strict" in c.lower() and f"Path={T}" in c
    me = p.get(f"{T}/ja").json()
    assert me["firma"] == "Firma A" and {x["naziv"] for x in me["prodavnice"]} == {"Prodavnica Centar", "Prodavnica Jug"}
    env.clock.now += timedelta(minutes=14)
    assert p.get(f"{T}/ja").status_code == 200
    env.clock.now += timedelta(minutes=16)
    assert p.get(f"{T}/ja").json()["vrsta"] == "SessionExpired"
    # računar se zbog toga ne odjavljuje – za njega važi samo rok prijave
    assert env.pc.get(f"{API}/ja", headers={"Authorization": f"Bearer {env.token}"}).status_code == 200
    p.post(f"{T}/prijava", json={"korisnicko_ime": "admin", "lozinka": PASSWORD, "kolacic": True})
    old = p.cookies[phone.SESSION_COOKIE]
    assert p.post(f"{T}/odjava", json={}).status_code == 200
    assert env.phone().get(f"{T}/ja", headers={"Authorization": f"Bearer {old}"}).status_code == 401
    assert p.get(f"{T}/stanje").json() == {"odobren": True}  # telefon ostaje odobren


def test_revoked_phone_and_platform_owner(env):
    p = env.signed_in()
    r = p.post(f"{T}/prijava", json={"korisnicko_ime": "vlasnik", "lozinka": PASSWORD})
    assert r.status_code == 401 and r.json()["vrsta"] == "AuthenticationError"
    device = next(d for d in env.access.list_devices(env.ctx) if d.name == "Telefon – Marko")
    assert device.os == "Android (pregledač)"
    env.access.revoke_device(env.ctx, device.id)
    assert p.get(f"{T}/ja").json()["vrsta"] == "DeviceRevoked"
    assert p.get(f"{T}/stanje").json() == {"odobren": False}


def test_token_mode_for_android_app(env):
    p = env.phone()
    device = p.post(f"{T}/registracija", json={"kod": env.code(), "naziv": "A"}).json()["token_uredjaja"]
    token = p.post(f"{T}/prijava", json={"korisnicko_ime": "admin", "lozinka": PASSWORD},
                   headers={"X-Dnevnik-Uredjaj": device}).json()["token"]
    assert not p.cookies
    assert p.get(f"{T}/ja", headers={"Authorization": f"Bearer {token}"}).status_code == 200


def test_list_detail_and_changes(env):
    cid = new_complaint(env.svc, env.store).complaint_id
    p = env.signed_in()
    assert p.get(f"{T}/pregled").json() == {"otvorene": 1, "istekao": 0, "uskoro": 0, "sve": 1}
    r = p.post(f"{T}/pretraga", json={"tekst": "usisivač"}).json()
    assert r["ukupno"] == 1 and not r["ima_jos"]
    row = r["redovi"][0]
    assert row["kupac"] == "Petar Petrović" and row["artikal"] == "Usisivač" and row["rok"]["dana"] > 0
    assert p.post(f"{T}/pretraga", json={"prodavnica": str(env.other)}).json()["ukupno"] == 0
    assert p.post(f"{T}/pretraga", json={"grupa": "nešto"}).status_code == 400

    d = p.get(f"{T}/reklamacije/{cid}").json()
    assert d["prodavnica"] == "Prodavnica Centar" and d["artikli"][0]["kolicina"] == "1" and d["sme"]["izmena"]
    assert "zatvorena" not in d["sme"]["statusi"] and "u_obradi" in d["sme"]["statusi"]
    url = f"{T}/reklamacije/{cid}"
    assert p.post(f"{url}/status", json={"status": "zatvorena", "verzija": d["verzija"]}).status_code == 400
    assert p.post(f"{url}/status", json={"status": "u_obradi", "verzija": d["verzija"]}).status_code == 200
    # drugi telefon sa starim prikazom ne prepisuje noviju izmenu
    for path, body in (("status", {"status": "odbijena"}), ("napomena", {"tekst": "x"}),
                       ("odgovor", {"poslat": "2026-12-10", "odluka": "prihvacena", "predlog": "Zamena"})):
        assert p.post(f"{url}/{path}", json={**body, "verzija": d["verzija"]}).status_code == 409, path

    d = p.get(url).json()
    bad = p.post(f"{url}/odgovor", json={"poslat": "2026-12-10", "odluka": "odbijena", "verzija": d["verzija"]})
    assert bad.status_code == 400 and "obrazloženje" in bad.json()["greska"]
    assert p.post(f"{url}/odgovor", json={"poslat": "2026-12-10", "odluka": "prihvacena", "dostava": "posta",
                                          "predlog": "Zamena do 20.12.", "verzija": d["verzija"]}).status_code == 200
    d = p.get(url).json()
    assert d["odgovor"]["odluka"] == "prihvacena" and d["odgovor"]["predlog"] == "Zamena do 20.12."
    for text in ("Zvao kupca", "Dolazi sutra"):
        assert p.post(f"{url}/napomena", json={"tekst": text, "verzija": d["verzija"]}).status_code == 200
        d = p.get(url).json()
    first, second = d["napomena"].split("\n")
    assert first.endswith("] Zvao kupca") and second.endswith("] Dolazi sutra") and "admin" in first
    assert d["opis"] == "Ne radi." and d["racun"] == "Račun 1"


def test_rights_follow_the_account(env):
    mine, theirs = (new_complaint(env.svc, s).complaint_id for s in (env.store, env.other))
    env.user("prodavac", Role.OPERATOR, env.store, sellers=("Ana", "Mira"))
    env.user("gledalac", Role.READ_ONLY, env.store)
    p = env.signed_in("prodavac")
    me = p.get(f"{T}/ja").json()
    assert [x["naziv"] for x in me["prodavnice"]] == ["Prodavnica Centar"] and me["prodavci"] == ["Ana", "Mira"]
    assert [r["id"] for r in p.post(f"{T}/pretraga", json={"grupa": "sve"}).json()["redovi"]] == [str(mine)]
    assert p.get(f"{T}/reklamacije/{theirs}").status_code == 403
    d = p.get(f"{T}/reklamacije/{mine}").json()
    assert not {"prihvacena", "odbijena", "stornirana"} & set(d["sme"]["statusi"])
    body = {"status": "u_obradi", "verzija": d["verzija"]}
    assert p.post(f"{T}/reklamacije/{mine}/status", json=body).status_code == 400  # prvo ko radi
    assert p.post(f"{T}/prodavac", json={"ime": "Neko"}).status_code == 400
    assert p.post(f"{T}/prodavac", json={"ime": "Ana"}).status_code == 200
    assert p.post(f"{T}/reklamacije/{mine}/status", json=body).status_code == 200
    assert p.get(f"{T}/reklamacije/{mine}").json()["istorija"][0]["ko"].endswith("Ana")

    g = env.signed_in("gledalac")
    d = g.get(f"{T}/reklamacije/{mine}").json()
    assert d["sme"] == {"izmena": False, "statusi": []}
    assert g.post(f"{T}/reklamacije/{mine}/napomena", json={"tekst": "x", "verzija": d["verzija"]}).status_code == 403


def test_other_firm_sees_nothing(env):
    cid = new_complaint(env.svc, env.store).complaint_id
    other = env.access.authenticate(firm(env.pc, "Firma B", "admin_b"))
    device = env.access.register_device(env.access.create_device_code(other), DeviceInfo("Telefon B"))
    p = env.phone()
    token = p.post(f"{T}/prijava", json={"korisnicko_ime": "admin_b", "lozinka": PASSWORD},
                   headers={"X-Dnevnik-Uredjaj": device.device_token}).json()["token"]
    h = {"Authorization": f"Bearer {token}"}
    assert p.get(f"{T}/reklamacije/{cid}", headers=h).status_code == 404
    assert p.get(f"{T}/pregled", headers=h).json()["sve"] == 0


def test_only_real_images_open(env):
    from reklamacije.core.services.complaints import AttachmentInput

    cid = new_complaint(env.svc, env.store).complaint_id
    ids = [env.svc["complaints"].add_attachment(None, cid, AttachmentInput(filename=n, data=d))
           for n, d in (("slika.png", PNG), ("lažna.png", b"<script>alert(1)</script>"), ("racun.pdf", b"%PDF-1.4"))]
    p = env.signed_in()
    r = p.get(f"{T}/prilozi/{ids[0]}")
    assert r.content == PNG and r.headers["content-type"] == "image/png"
    assert "sandbox" in r.headers["content-security-policy"] and r.headers["cache-control"] == "no-store"
    assert [p.get(f"{T}/prilozi/{i}").status_code for i in ids[1:]] == [400, 400]
    assert env.phone().get(f"{T}/prilozi/{ids[0]}").status_code == 401


def test_page_headers_csrf_and_paths(env):
    p = env.phone()
    for name in ("", "aplikacija.js", "stil.css", "manifest.webmanifest", "ikonica-192.png"):
        r = p.get(f"/telefon/{name}")
        assert r.status_code == 200, name
        assert r.headers["x-content-type-options"] == "nosniff" and r.headers["cache-control"] == "no-cache"
        assert "script-src 'self'" in r.headers["content-security-policy"]
    assert p.get("/telefon", follow_redirects=False).headers["location"] == "/telefon/"
    assert p.get("/telefon/../phone.py").status_code == 404 and p.get("/telefon/%2e%2e/phone.py").status_code == 404
    plain = TestClient(env.app, base_url="https://telefon.example")
    assert plain.post(f"{T}/odjava", json={}).status_code == 403  # bez zaglavlja: zahtev sa drugog sajta
    # stranica ne sme da ima ništa što CSP zabranjuje niti upis podataka kao HTML
    html = (phone.PAGES / "index.html").read_text("utf-8")
    js = (phone.PAGES / "aplikacija.js").read_text("utf-8")
    assert not re.search(r"\son\w+=|style=|https?://", html)
    assert not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval\(|localStorage|sessionStorage|indexedDB", js)
