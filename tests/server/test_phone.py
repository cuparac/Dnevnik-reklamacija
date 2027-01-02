# pyright: reportMissingImports=false
"""Reklamacije na telefonu (ADR-048): odobravanje, prijava, opseg prava, pregled i izmene, zaštita stranice."""

from __future__ import annotations

import base64
import re
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from reklamacije.apps.server import phone
from reklamacije.apps.server.app import API, create_app
from reklamacije.core.devices import DeviceKind
from reklamacije.core.security.permissions import AuthContext, Role, Scope
from reklamacije.core.services.auth import MAX_FAILED, AuthService
from reklamacije.core.services.complaints import ItemInput
from reklamacije.core.services.org import StoreData
from reklamacije.core.services.platform import PlatformService
from reklamacije.core.services.server_access import DeviceInfo, ServerAccessService
from reklamacije.core.services.users import UserService
from reklamacije.infrastructure.database.models import AuditLog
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

    def code(self, kind: DeviceKind = DeviceKind.VEB) -> str:
        return self.access.create_device_code(self.ctx, kind)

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


def test_app_session_lasts_a_shift(env):
    """ADR-054: aplikaciju zaključava telefon, pa se na serveru ne odjavljuje zbog mirovanja – ali prijava ističe."""
    p = env.phone()
    d = p.post(f"{T}/registracija", json={"kod": env.code(DeviceKind.APLIKACIJA), "naziv": "A"}).json()["token_uredjaja"]
    t = p.post(f"{T}/prijava", json={"korisnicko_ime": "admin", "lozinka": PASSWORD}, headers={"X-Dnevnik-Uredjaj": d}).json()["token"]
    h = {"Authorization": f"Bearer {t}"}
    env.clock.now += timedelta(hours=11)
    assert p.get(f"{T}/ja", headers=h).status_code == 200
    env.clock.now += timedelta(hours=1, minutes=1)
    assert p.get(f"{T}/ja", headers=h).json()["vrsta"] == "SessionExpired"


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
    assert me["uredjaj"] == "Marko" and me["firma"] == "Firma A" and {x["naziv"] for x in me["prodavnice"]} == {"Prodavnica Centar", "Prodavnica Jug"}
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
    device = next(d for d in env.access.list_devices(env.ctx) if d.name == "Marko")
    assert device.os == "Android" and device.kind == "veb"
    env.access.revoke_device(env.ctx, device.id)
    assert p.get(f"{T}/ja").json()["vrsta"] == "DeviceRevoked"
    assert p.get(f"{T}/stanje").json() == {"odobren": False}


def test_token_mode_for_android_app(env):
    p = env.phone()
    device = p.post(f"{T}/registracija", json={"kod": env.code(DeviceKind.APLIKACIJA), "naziv": "A"}).json()["token_uredjaja"]
    token = p.post(f"{T}/prijava", json={"korisnicko_ime": "admin", "lozinka": PASSWORD},
                   headers={"X-Dnevnik-Uredjaj": device}).json()["token"]
    assert not p.cookies
    assert p.get(f"{T}/ja", headers={"Authorization": f"Bearer {token}"}).status_code == 200


def test_most_urgent_come_first(env):
    """„Istekao rok“: najstariji rok je prvi, iako je reklamacija primljena poslednja."""
    from sqlalchemy import update

    from reklamacije.infrastructure.database.models import ComplaintDeadline

    first, second = (new_complaint(env.svc, env.store).complaint_id for _ in range(2))
    p = env.signed_in()
    for urgent, other in ((first, second), (second, first)):
        with env.db.system.session() as s, s.begin():
            for cid, due in ((urgent, date(2026, 1, 5)), (other, date(2026, 1, 9))):
                s.execute(update(ComplaintDeadline).where(ComplaintDeadline.complaint_id == cid).values(due_date=due))
        rows = p.post(f"{T}/pretraga", json={"grupa": "istekao"}).json()["redovi"]
        assert [r["id"] for r in rows] == [str(urgent), str(other)]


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
    assert d["sme"] == {"izmena": False, "vracanje": False, "statusi": []}
    assert g.post(f"{T}/reklamacije/{mine}/napomena", json={"tekst": "x", "verzija": d["verzija"]}).status_code == 403


def test_other_firm_sees_nothing(env):
    cid = new_complaint(env.svc, env.store).complaint_id
    other = env.access.authenticate(firm(env.pc, "Firma B", "admin_b"))
    device = env.access.register_device(env.access.create_device_code(other, DeviceKind.APLIKACIJA), DeviceInfo("Telefon B"),
                                      DeviceKind.APLIKACIJA)
    p = env.phone()
    token = p.post(f"{T}/prijava", json={"korisnicko_ime": "admin_b", "lozinka": PASSWORD},
                   headers={"X-Dnevnik-Uredjaj": device.device_token}).json()["token"]
    h = {"Authorization": f"Bearer {token}"}
    assert p.get(f"{T}/reklamacije/{cid}", headers=h).status_code == 404
    assert p.get(f"{T}/pregled", headers=h).json()["sve"] == 0


def test_only_real_images_and_pdf_are_shown(env):
    from reklamacije.core.services.complaints import AttachmentInput

    cid = new_complaint(env.svc, env.store).complaint_id
    ids = [env.svc["complaints"].add_attachment(None, cid, AttachmentInput(filename=n, data=d))
           for n, d in (("slika.png", PNG), ("lažna.png", b"<script>alert(1)</script>"), ("racun.pdf", b"%PDF-1.4"))]
    p = env.signed_in()
    r = p.get(f"{T}/prilozi/{ids[0]}")
    assert r.content == PNG and r.headers["content-type"] == "image/png"
    assert "sandbox" in r.headers["content-security-policy"] and r.headers["cache-control"] == "no-store"
    # lažna slika se nikad ne prikazuje, samo preuzima; PDF se prikazuje (ADR-052)
    fake, pdf = (p.get(f"{T}/prilozi/{i}") for i in ids[1:])
    assert fake.headers["content-type"] == "application/octet-stream" and fake.headers["content-disposition"].startswith("attachment")
    assert pdf.headers["content-type"] == "application/pdf"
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


def test_codes_and_devices_are_separate_for_computers_and_phones(env, monkeypatch):
    """ADR-050: tri grupe uređaja, poseban kod za svaku, naziv sastavlja program."""
    monkeypatch.setenv("DNEVNIK_TELEFON_DOMEN", "telefon.example")
    h = {"Authorization": f"Bearer {env.token}"}

    def code(body: dict | None = None) -> dict:
        return env.pc.post(f"{API}/uredjaji/kod", json=body, headers=h).json()

    def pc_register(c: str) -> dict:
        r = env.pc.post(f"{API}/uredjaji/registracija", json={"kod": c, "uredjaj": {"naziv": "Prodavnica 1", "os": "Windows"}})
        return {**r.json(), "status": r.status_code}

    computer, web = code(), code({"vrsta": "veb"})  # stariji program ne šalje vrstu – to je računar
    assert computer["adresa"] == "" and web["adresa"] == "https://telefon.example"
    assert env.pc.post(f"{API}/uredjaji/kod", json={"vrsta": "nešto"}, headers=h).status_code == 422
    p = env.phone()
    body = {"naziv": "Prodavnica 1", "sistem": "Android", "kolacic": True}
    wrong = p.post(f"{T}/registracija", json={**body, "kod": computer["kod"]})
    assert wrong.status_code == 401 and "kod je za program na računaru" in wrong.json()["greska"]
    assert "veb (pregledač)" in pc_register(web["kod"])["greska"]
    assert p.post(f"{T}/registracija", json={**body, "kod": web["kod"], "kolacic": False}).status_code == 401  # aplikacija
    # pogrešan pokušaj ne troši kod
    assert p.post(f"{T}/registracija", json={**body, "kod": web["kod"]}).json()["naziv"] == "Prodavnica 1"
    pc = pc_register(computer["kod"])
    assert pc["naziv"] == "Prodavnica 1" and pc_register(code()["kod"])["naziv"] == "Prodavnica 1 (2)"

    devices = {(d["vrsta"], d["ime"]): d for d in env.pc.get(f"{API}/uredjaji", headers=h).json()}
    assert set(devices) == {("racunar", "Kancelarija"), ("racunar", "Prodavnica 1"), ("racunar", "Prodavnica 1 (2)"),
                            ("veb", "Prodavnica 1")}
    phone_row = devices["veb", "Prodavnica 1"]
    assert phone_row["naziv"] == "Veb – Prodavnica 1"  # razlikuje se i u starijem programu
    # telefon ne može da bude računar za unos reklamacija prodavnice
    url = f"{API}/prodavnice/{env.store}/racunar"
    assert env.pc.post(url, json={"uredjaj_id": phone_row["id"]}, headers=h).status_code == 404
    assert env.pc.post(url, json={"uredjaj_id": pc["uredjaj_id"]}, headers=h).status_code == 200


def test_phone_sign_in_is_not_valid_for_computer_addresses(env):
    p = env.phone()
    device = p.post(f"{T}/registracija", json={"kod": env.code(DeviceKind.APLIKACIJA), "naziv": "A"}).json()["token_uredjaja"]
    sign_in = {"korisnicko_ime": "admin", "lozinka": PASSWORD}
    token = p.post(f"{T}/prijava", json=sign_in, headers={"X-Dnevnik-Uredjaj": device}).json()["token"]
    assert env.pc.get(f"{API}/uredjaji", headers={"Authorization": f"Bearer {token}"}).status_code == 401
    assert env.pc.post(f"{API}/prijava", json={**sign_in, "token_uredjaja": device}).status_code == 401
    assert p.get(f"{T}/ja", headers={"Authorization": f"Bearer {env.token}"}).status_code == 401
    env.user("prodavac", Role.OPERATOR, env.store)
    q = env.signed_in("prodavac")  # spisak uređaja je samo za administratora; prodavac vidi samo naziv svog telefona
    assert q.get(f"{T}/ja").json()["uredjaj"] == "Marko"


def test_phones_from_revision_13_move_to_their_group(pg_uri):
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url
    from sqlalchemy.orm import Session

    from reklamacije.infrastructure.database.models import Tenant
    from reklamacije.infrastructure.server_db import migrate

    name = f"t_{uuid.uuid4().hex[:12]}"
    admin = create_engine("postgresql+psycopg://" + pg_uri.removeprefix("postgresql://"), isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}"'))
    engine = create_engine(make_url(pg_uri).set(drivername="postgresql+psycopg", database=name))
    try:
        migrate.upgrade(engine, "s0013")
        with Session(engine) as s, s.begin():
            t = Tenant(name="F")
            s.add(t)
            s.flush()
            tid = t.id
        with engine.begin() as c:
            for n, os in (("Telefon – Marko", "Android (pregledač)"), ("Kasa", "Windows 11"), ("Telefon – kasa", "Windows 11")):
                c.execute(text("INSERT INTO server_devices (id, tenant_id, name, os, app_version, secret_hash, status, registered_at) "
                               "VALUES (:i, :t, :n, :o, '', :h, 'active', now())"),
                          {"i": uuid.uuid4(), "t": tid, "n": n, "o": os, "h": uuid.uuid4().hex})
        migrate.upgrade(engine)
        with engine.connect() as c:
            rows = {tuple(r) for r in c.execute(text("SELECT name, kind FROM server_devices"))}
        assert rows == {("Marko", "veb"), ("Kasa", "racunar"), ("Telefon – kasa", "racunar")}
    finally:
        engine.dispose()
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
        admin.dispose()


def web_body(store, **kw) -> dict:  # noqa: ANN001
    return {"oznaka": str(uuid.uuid4()), "prodavnica": str(store), "primljena": "2026-12-10T09:30", "ime": "Đorđe Ilić",
            "telefon": "060111222", "racun": "Račun 5", "kupljeno": "2026-12-01", "zahtev": "opravka", "opis": "Ne radi.",
            "artikli": [{"naziv": "Šporet", "kolicina": "1,5", "cena": "12.500"}], **kw}


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


def test_new_complaint_with_pictures_and_receipt(env):
    p = env.signed_in()
    form = p.get(f"{T}/unos").json()
    assert {x["naziv"] for x in form["prodavnice"]} == {"Prodavnica Centar", "Prodavnica Jug"} and form["zahtevi"]
    assert form["sada"] == "2026-12-10T10:00"  # vreme u Srbiji, a ne UTC
    body = web_body(env.store, slike=[b64(PNG), b64(PNG)])
    r = p.post(f"{T}/reklamacije", json=body)
    assert r.status_code == 200, r.text
    # izgubljen odgovor pa ponovljeno slanje: ista reklamacija, isti broj
    again = p.post(f"{T}/reklamacije", json={**body, "telefon": "0641234567"}).json()
    assert again["broj"] == r.json()["broj"] and "pri prvom slanju" in again["napomene"][0]  # izmena nije upisana – to se i kaže
    assert not any("pri prvom slanju" in n for n in r.json()["napomene"])
    assert p.get(f"{T}/pregled").json()["sve"] == 1
    url = f"{T}/reklamacije/{r.json()['id']}"
    d = p.get(url).json()
    assert d["primljena"] == "2026-12-10T09:30:00" and d["artikli"][0]["kolicina"] == "1,5"
    assert [x["slika"] for x in d["prilozi"]] == [True, True]
    assert p.post(f"{url}/slike", json={"slike": [b64(PNG)]}).json() == {"dodato": 1}
    assert len(p.get(url).json()["prilozi"]) == 3
    doc = p.post(f"{url}/dokument", json={"vrsta": "potvrda_prijema"})
    pdf = p.get(f"{T}/prilozi/{doc.json()['id']}")
    assert pdf.headers["content-type"] == "application/pdf" and pdf.content.startswith(b"%PDF")
    assert p.get(url).json()["potvrda"]
    assert p.post(f"{url}/dokument", json={"vrsta": "interni"}).status_code == 400  # ne izdaje se kupcu
    assert p.get(f"{url}/interni").content.startswith(b"%PDF") and len(p.get(url).json()["prilozi"]) == 4


def test_new_complaint_is_checked(env):
    p = env.signed_in()
    for change, text in (({"primljena": "2026-12-10T10:30"}, "budućnosti"), ({"telefon": ""}, ""), ({"zahtev": None}, ""),
                         ({"artikli": []}, ""), ({"slike": [b64(b"<svg onload=x>")]}, "Slika 1"), ({"slike": ["%%"]}, "Slika 1"),
                         ({"artikli": [{"naziv": "A", "kolicina": "dva"}]}, "Količina"),
                         ({"slike": [b64(PNG + b"0" * phone.MAX_PHOTO)]}, "prevelika")):
        r = p.post(f"{T}/reklamacije", json=web_body(env.store, **change))
        assert r.status_code == 400 and text in r.json()["greska"], (change.keys(), r.text)
    assert p.get(f"{T}/pregled").json()["sve"] == 0
    # veliki zahtev: samo za prijavljene i samo za unos
    big = {"x": "0" * (phone.MAX_BODY + 1)}
    assert env.phone().post(f"{T}/reklamacije", json=big).status_code == 401
    assert p.post(f"{T}/pretraga", json=big).status_code == 413
    # unos preko veba nije radnja koju program može da pozove
    r = env.pc.post(f"{API}/servis/complaints/create_from_web", json={"args": [], "kwargs": {}},
                    headers={"Authorization": f"Bearer {env.token}"})
    assert r.status_code >= 400


def test_new_complaint_follows_rights(env):
    env.user("ana", Role.OPERATOR, env.store)
    env.user("gost", Role.READ_ONLY, env.store)
    ana, guest = env.signed_in("ana"), env.signed_in("gost")
    assert ana.get(f"{T}/ja").json()["unos"] and not guest.get(f"{T}/ja").json()["unos"]
    assert [x["naziv"] for x in ana.get(f"{T}/unos").json()["prodavnice"]] == ["Prodavnica Centar"]
    assert ana.post(f"{T}/reklamacije", json=web_body(env.other)).status_code in (403, 404)
    assert ana.post(f"{T}/artikli", json={"prodavnica": str(env.other), "tekst": "gu"}).status_code == 404
    assert guest.post(f"{T}/reklamacije", json=web_body(env.store)).status_code == 403
    body = web_body(env.store)
    cid = ana.post(f"{T}/reklamacije", json=body).json()["id"]
    assert guest.post(f"{T}/reklamacije/{cid}/slike", json={"slike": [b64(PNG)]}).status_code == 403
    assert guest.post(f"{T}/reklamacije/{cid}/dokument", json={"vrsta": "potvrda_prijema"}).status_code == 403
    # tuđa oznaka ne otkriva i ne menja reklamaciju
    assert env.signed_in().post(f"{T}/reklamacije", json=body).status_code == 409


def test_pictures_from_phone_for_complaint_entered_on_computer(env):
    """Reklamacija uneta u programu, slike dodate telefonom: program ih vidi i otvara."""
    cid = new_complaint(env.svc, env.store).complaint_id
    before = len(env.svc["complaints"].get(None, cid)["documents"])
    p = env.signed_in()
    found = p.post(f"{T}/pretraga", json={}).json()["redovi"][0]["id"]
    assert p.post(f"{T}/reklamacije/{found}/slike", json={"slike": [b64(PNG), b64(PNG)]}).json() == {"dodato": 2}
    docs = env.svc["complaints"].get(None, cid)["documents"]
    assert len(docs) == before + 2
    assert env.svc["complaints"].open_attachment(None, docs[-1].id)[1] == PNG


def test_business_complaint_from_browser(env):
    p = env.signed_in()
    firm_id = p.get(f"{T}/unos").json()["firme"][0]["id"]
    new = {"firma": firm_id, "naziv": "Metal Trade", "pib": "100200300", "rok_odgovor": 5}
    assert p.post(f"{T}/partneri/novi", json={**new, "pib": "12"}).status_code == 400
    partner = p.post(f"{T}/partneri/novi", json=new).json()["id"]
    found = p.post(f"{T}/partneri", json={"firma": firm_id, "tekst": "metal"}).json()
    assert [(x["id"], x["odgovor"]) for x in found] == [(partner, 5)]
    body = {"oznaka": str(uuid.uuid4()), "firma": firm_id, "partner": partner, "primljena": "2026-12-10T09:00", "faktura": "F-1",
            "opis": "Oštećeno", "artikli": [{"naziv": "Lim", "kolicina": "3", "nabavna": "1.200,50"}],
            "fajlovi": [{"naziv": "..\\..\\zapisnik.PDF", "sadrzaj": b64(b"%PDF-1.4 x")}]}
    r = p.post(f"{T}/reklamacije/b2b", json=body)
    assert r.status_code == 200, r.text
    assert p.post(f"{T}/reklamacije/b2b", json=body).json()["id"] == r.json()["id"]
    d = p.get(f"{T}/reklamacije/{r.json()['id']}").json()
    assert d["modul"] == "B2B" and d["artikli"][0]["nabavna"] == "1200,50" and d["prilozi"][0]["naziv"] == "zapisnik.PDF"
    assert p.get(f"{T}/pregled").json()["sve"] == 1
    # prodavac prodavnice nema B2B
    env.user("ana", Role.OPERATOR, env.store)
    ana = env.signed_in("ana")
    assert not ana.get(f"{T}/ja").json()["unos_b2b"] and ana.get(f"{T}/unos").json()["firme"] == []
    assert ana.post(f"{T}/reklamacije/b2b", json={**body, "oznaka": str(uuid.uuid4())}).status_code == 403
    assert ana.post(f"{T}/partneri", json={"firma": firm_id}).status_code == 404
    assert ana.get(f"{T}/reklamacije/{r.json()['id']}").status_code in (403, 404)


def test_files_are_checked_and_only_shown_or_downloaded(env):
    cid = new_complaint(env.svc, env.store).complaint_id
    p, url = env.signed_in(), f"{T}/reklamacije/{cid}"

    def add(name: str, data: bytes):  # noqa: ANN202
        return p.post(f"{url}/prilozi", json={"fajlovi": [{"naziv": name, "sadrzaj": b64(data)}]})

    for name in ("virus.exe", "strana.html", "slika.svg", "bez-nastavka"):
        assert add(name, b"x").status_code == 400, name
    assert add("veliki.pdf", b"%PDF" + b"0" * phone.MAX_FILE).status_code == 400
    assert add("racun.pdf", b"%PDF-1.4 racun").json() == {"dodato": 1}
    assert add("podaci.csv", b"<script>alert(1)</script>").json() == {"dodato": 1}
    docs = {x["naziv"]: x["id"] for x in p.get(url).json()["prilozi"]}
    pdf, other = (p.get(f"{T}/prilozi/{docs[n]}") for n in ("racun.pdf", "podaci.csv"))
    assert pdf.headers["content-type"] == "application/pdf" and pdf.headers["content-disposition"].startswith("inline")
    assert other.headers["content-type"] == "application/octet-stream"
    assert other.headers["content-disposition"].startswith("attachment") and "sandbox" in other.headers["content-security-policy"]
    assert p.post(f"{url}/prilozi/uklanjanje", json={"prilog": docs["racun.pdf"], "razlog": " "}).status_code == 400
    # prilog druge reklamacije ne može da se ukloni preko ove
    second = new_complaint(env.svc, env.store).complaint_id
    bad = p.post(f"{T}/reklamacije/{second}/prilozi/uklanjanje", json={"prilog": docs["racun.pdf"], "razlog": "x"})
    assert bad.status_code == 400
    assert p.post(f"{url}/prilozi/uklanjanje", json={"prilog": docs["racun.pdf"], "razlog": "Pogrešan"}).status_code == 200
    assert "racun.pdf" not in {x["naziv"] for x in p.get(url).json()["prilozi"]}


def test_corrections_and_events(env):
    cid = new_complaint(env.svc, env.store).complaint_id
    p, url = env.signed_in(), f"{T}/reklamacije/{cid}"

    def do(path: str, **body):  # noqa: ANN003, ANN202
        return p.post(f"{url}/{path}", json={"verzija": p.get(url).json()["verzija"], **body})

    old = p.get(url).json()["verzija"]
    assert do("ispravka", opis="Ne greje.", racun="Račun 9", napomena="n").status_code == 200
    d = p.get(url).json()
    assert (d["opis"], d["racun"], d["napomena"]) == ("Ne greje.", "Račun 9", "n")
    assert do("ispravka", opis="x", racun=" ").status_code == 400
    # nabavna cena koju je upisao program ostaje i kada se artikal menja u pregledaču
    item = env.svc["complaints"].get(None, cid)["items"][0]
    env.svc["complaints"].save_item(None, cid, ItemInput(name=item.name, purchase_price=Decimal("700.00")), item.id)
    assert do("artikal", stavka=str(item.id), naziv="Usisivač X", kolicina="2", cena="1.000,00").status_code == 200
    row = env.svc["complaints"].get(None, cid)["items"][0]
    assert (row.name, row.quantity, row.price, row.purchase_price) == ("Usisivač X", 2, 1000, 700)
    # spisak serijskih brojeva sme da bude dug kao u programu, a ne kraći
    serials = "\n".join(f"DOT-4B9X-2322-{n:03d}" for n in range(40))
    assert do("artikal", stavka=str(item.id), naziv="Usisivač X", kolicina="40", serijski=serials).status_code == 200
    assert p.get(url).json()["artikli"][0]["serijski"] == serials
    extra = do("artikal", naziv="Crevo").json()["id"]
    assert do("artikal/brisanje", stavka=extra, razlog="").status_code == 400
    assert do("artikal/brisanje", stavka=extra, razlog="Greška").status_code == 200
    assert [x["naziv"] for x in p.get(url).json()["obrisani"]] == ["Crevo"]
    assert do("artikal/vracanje", stavka=extra).status_code == 200 and len(p.get(url).json()["artikli"]) == 2

    assert do("pregled", kuda="Servis", datum="2026-12-10").status_code == 200
    assert p.get(url).json()["pregled"]["vraceno"] is None
    assert do("pregled", datum="2026-12-10").status_code == 200 and p.get(url).json()["pregled"]["vraceno"] == "2026-12-10"
    assert do("izjasnjenje", primljeno="2026-12-10", saglasan=True).status_code == 400  # nema odgovora
    assert do("odgovor", poslat="2026-12-10", primljen="2026-12-10", odluka="prihvacena", predlog="Zamena").status_code == 200
    assert do("izjasnjenje", primljeno="2026-12-10", saglasan=True).status_code == 200
    assert do("produzenje", rok="2027-02-01", saglasnost="2026-12-10", razlog="Deo").status_code == 200
    assert do("produzenje", rok="2027-03-01", saglasnost="2026-12-10", razlog="Deo").status_code == 400
    assert do("resavanje", datum="2026-12-10", nacin="Zamena", refundacija="R-5").status_code == 200
    d = p.get(url).json()
    assert d["izjasnjenje"]["saglasan"] and d["produzenje"]["rok"] == "2027-02-01" and "R-5" in d["nacin_resavanja"]
    for kind in ("odgovor", "produzenje", "realizacija", "dodatna_dokumentacija"):
        r = p.post(f"{url}/dokument", json={"vrsta": kind, "tekst": "Fotografija", "do": "2026-12-20"})
        assert r.status_code == 200, (kind, r.text)
    # zastareo prikaz ne menja ništa
    for path, body in (("ispravka", {"opis": "x", "racun": "y"}), ("artikal", {"naziv": "x"}), ("pregled", {"kuda": "x", "datum": "2026-12-10"}),
                       ("produzenje", {"rok": "2027-04-01", "saglasnost": "2026-12-10", "razlog": "x"}),
                       ("resavanje", {"datum": "2026-12-10", "nacin": "x"}), ("izjasnjenje", {"primljeno": "2026-12-10", "saglasan": False})):
        assert p.post(f"{url}/{path}", json={**body, "verzija": old}).status_code == 409, path
    # samo pregled: ništa od toga
    env.user("gost", Role.READ_ONLY, env.store)
    guest, v = env.signed_in("gost"), d["verzija"]
    assert guest.post(f"{url}/ispravka", json={"verzija": v, "opis": "x", "racun": "y"}).status_code == 403
    assert guest.post(f"{url}/artikal", json={"verzija": v, "naziv": "x"}).status_code == 403
    assert guest.post(f"{url}/prilozi", json={"fajlovi": [{"naziv": "a.pdf", "sadrzaj": b64(b"%PDF")}]}).status_code == 403


def test_reports_follow_rights_and_are_logged(env):
    new_complaint(env.svc, env.store)
    new_complaint(env.svc, env.other)
    p = env.signed_in()
    form = p.get(f"{T}/izvestaji").json()["firme"][0]
    base = {"vrsta": "prodavnica", "firma": form["id"], "modul": "B2C", "od": "2026-01-01", "do": "2026-12-31"}
    assert {r[0] for r in p.post(f"{T}/izvestaji", json=base).json()["redovi"]} == {"Prodavnica Centar", "Prodavnica Jug"}
    one = {**base, "prodavnice": [str(env.other)]}
    assert [r[0] for r in p.post(f"{T}/izvestaji", json=one).json()["redovi"]] == ["Prodavnica Jug"]
    for kind in ("period", "artikal", "kupac", "status", "odluke", "rokovi", "vreme", "zaposleni", "godine", "evidencija"):
        assert p.post(f"{T}/izvestaji", json={**base, "vrsta": kind}).status_code == 200, kind
    pdf, xlsx = (p.get(f"{T}/izvestaji/{k}", params=one) for k in ("pdf", "excel"))
    assert pdf.content.startswith(b"%PDF") and xlsx.content.startswith(b"PK") and ".xlsx" in xlsx.headers["content-disposition"]
    assert p.get(f"{T}/izvestaji/csv", params=one).status_code == 400
    with env.db.system.session() as s:
        logged = [x.details for x in s.scalars(select(AuditLog).where(AuditLog.action == "izvestaj.izvezen").order_by(AuditLog.seq))]
    assert [(x["format"], x["prodavnice"]) for x in logged] == [("pdf", [str(env.other)]), ("xlsx", [str(env.other)])]
    # prodavac: samo svoja prodavnica; samo pregled: ništa
    env.user("ana", Role.OPERATOR, env.store)
    env.user("gost", Role.READ_ONLY, env.store)
    ana, guest = env.signed_in("ana"), env.signed_in("gost")
    assert [x["naziv"] for x in ana.get(f"{T}/izvestaji").json()["firme"][0]["prodavnice"]] == ["Prodavnica Centar"]
    assert [r[0] for r in ana.post(f"{T}/izvestaji", json=base).json()["redovi"]] == ["Prodavnica Centar"]
    assert ana.post(f"{T}/izvestaji", json=one).status_code == 403 and ana.get(f"{T}/izvestaji/pdf", params=one).status_code == 403
    assert not guest.get(f"{T}/ja").json()["izvestaji"] and guest.post(f"{T}/izvestaji", json=base).status_code == 403


def test_address_behind_caddy(env, monkeypatch):
    """ADR-053: prava adresa iz X-Forwarded-For važi samo kada zahtev stiže od Caddy-ja."""
    from reklamacije.apps.server import client_ip as module
    from reklamacije.core.services.audit import AuditFilter, AuditService

    service = AuditService(env.db.data, env.clock)
    service.chain_store = env.db.system

    def last_ip(forwarded: str) -> str:
        env.clock.now += timedelta(minutes=1)
        p = env.phone()
        p.post(f"{T}/prijava", json={"korisnicko_ime": forwarded, "lozinka": "x"}, headers={"X-Forwarded-For": forwarded})
        with request_context(env.ctx.tenant_id, env.ctx.user_id):
            row = service.access_log(env.ctx, env.ctx.tenant_id, AuditFilter())[0]
        assert (row.event, row.reason) == ("prijava_odbijena", "uredjaj")
        return row.ip

    assert last_ip("198.51.100.1") == "203.0.113.7"  # nije od Caddy-ja: zaglavlje se ne uzima
    monkeypatch.setattr(module, "_proxy_addresses", lambda: frozenset({"203.0.113.7"}))
    assert last_ip("10.0.0.1, 198.51.100.2") == "198.51.100.2"  # poslednju dopisuje Caddy, prvu šalje posetilac
    assert last_ip("::ffff:198.51.100.3") == "198.51.100.3"
    assert last_ip("nije adresa") == "203.0.113.7"


def test_customer_message(env):
    """ADR-059: server sastavi poruku, a u istoriju ide tek kada zaposleni potvrdi da ju je poslao."""
    cid = new_complaint(env.svc, env.store).complaint_id
    env.clock.now += timedelta(days=20)  # rok za odgovor je istekao
    p = env.signed_in()
    d = p.get(f"{T}/reklamacije/{cid}/poruke").json()
    assert len(d["poruke"]) == 6 and d["poruke"][0]["upozorenje"] and len(d["tela"]) == 36
    chosen = p.get(f"{T}/reklamacije/{cid}/poruke", params={"telo": "Tamara Dojčinović"}).json()
    assert chosen["telo"] == "Tamara Dojčinović" and any("Partizanski put 7, Vranje" in x["tekst"] for x in chosen["poruke"])
    assert "Leskovac" in p.get(f"{T}/unos").json()["mesta"]
    longer = p.get(f"{T}/reklamacije/{cid}/poruke", params={"telo": "", "rok": "2099-01-15"}).json()["poruke"]
    assert any(x["novi_rok"] and "15.01.2099" in x["tekst"] for x in longer)
    service = next(x for x in longer if x["vrsta"] == "servis")  # probna reklamacija je stara: istekao rok se ne obećava
    assert "Rok za odgovor je istekao" in service["upozorenje"] and "najkasnije" not in service["tekst"]
    ready = p.get(f"{T}/reklamacije/{cid}/gotovi-tekstovi").json()  # ADR-066
    assert ready["rok"] and ready["obrazlozenja"] and any("{rok}" in x["tekst"] for x in ready["predlozi"])
    before = p.get(f"{T}/reklamacije/{cid}").json()
    assert ready["raniji_zakon"] == "" and "odgovor kupcu" in before["upozorenje_resavanja"]  # ADR-067
    send = {"verzija": before["verzija"], "tekst": "Roba je u servisu."}
    assert p.post(f"{T}/reklamacije/{cid}/poruka", json={**send, "tekst": " "}).status_code >= 400
    assert p.post(f"{T}/reklamacije/{cid}/poruka", json=send).status_code == 200
    after = p.get(f"{T}/reklamacije/{cid}").json()
    assert after["istorija"][0]["napomena"] == "Poruka poslata kupcu: Roba je u servisu."
    assert after["status"] == before["status"] and after["odgovor"] == before["odgovor"]  # nije zakonski odgovor
    assert p.post(f"{T}/reklamacije/{cid}/poruka", json=send).status_code == 409  # zastareo prikaz


def test_only_admin_is_warned_about_backups(env):
    """ADR-068: upozorenje o rezervnim kopijama dobija administrator, u programu i u pregledaču."""
    env.user("jug", Role.OPERATOR, env.other)
    env.app = create_app(env.db.system, env.db.data, env.clock, backup_warning=lambda: "Kopija kasni.")
    for user, text in (("admin", "Kopija kasni."), ("jug", "")):
        p = env.signed_in(user)
        assert p.get(f"{T}/ja").json()["upozorenje"] == text
    pc = TestClient(env.app, client=("127.0.0.1", 50000))
    assert pc.get(f"{API}/mogucnosti", headers={"Authorization": f"Bearer {env.token}"}).json()["upozorenje_kopije"] == "Kopija kasni."
