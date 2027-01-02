# pyright: reportMissingImports=false
# (serverski paketi su u posebnoj grupi – CI za desktop ih ne instalira; vidi ADR-028)
"""Podfaza 7.6 (ADR-030): HTTPS sa sertifikatom firme i otiskom, rezervne kopije servera, podešavanja."""

from __future__ import annotations

import json
import os
import shutil
import socket
import stat
import sys
import threading
import uuid
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import uvicorn
from sqlalchemy import select

from reklamacije.apps.server import cli
from reklamacije.apps.server.app import create_app
from reklamacije.core.services.platform import PlatformService
from reklamacije.infrastructure.database.models import Tenant
from reklamacije.infrastructure.remote.connection import ServerConnection
from reklamacije.infrastructure.remote.http import ConnectionLost, HttpTransport, UntrustedCertificate, fetch_ca
from reklamacije.infrastructure.server_db import backup, certificates

from .conftest import PASSWORD


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_certificate_folder_and_renewal(tmp_path):
    folder = tmp_path / "sert"
    fp = certificates.create(folder, ["server.firma.rs", "192.168.1.10"], "Probna firma")
    assert fp == certificates.ca_fingerprint(folder) and len(fp) == 95
    if os.name != "nt":
        assert stat.S_IMODE((folder / "ca.key").stat().st_mode) == 0o600
        assert stat.S_IMODE((folder / "server.key").stat().st_mode) == 0o600
    # obnova (nova adresa): isti CA → isti otisak, nov sertifikat servera
    old = (folder / "server.crt").read_bytes()
    assert certificates.create(folder, ["server.firma.rs", "10.0.0.5"]) == fp
    assert (folder / "server.crt").read_bytes() != old
    with pytest.raises(certificates.CertificateError):
        certificates.create(tmp_path / "x", ["  "])
    with pytest.raises(certificates.CertificateError):
        certificates.create(tmp_path / "y", ["https://server/putanja"])
    for bad in ("server_firma", "-server.rs", "server..rs", "šef.rs"):
        with pytest.raises(certificates.CertificateError):
            certificates.create(tmp_path / "z", [bad])
    # adrese zajedno (zarez/razmak, npr. „-Adrese a,b“ iz PowerShell-a) postaju posebna imena
    from cryptography import x509

    certificates.create(folder, ["Server.Firma.rs,10.0.0.5", "lokal  server.firma.rs"])
    cert = x509.load_pem_x509_certificates((folder / "server.crt").read_bytes())[0]
    san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    assert san.get_values_for_type(x509.DNSName) == ["server.firma.rs", "lokal"]
    assert [str(i) for i in san.get_values_for_type(x509.IPAddress)] == ["10.0.0.5"]


def test_https_with_firm_certificate_and_fingerprint(server_db, tmp_path):
    folder = tmp_path / "sert"
    fp = certificates.create(folder, ["localhost", "127.0.0.1"], "Probna firma")
    PlatformService(server_db.system).create_owner("vlasnik", "Vlasnik", PASSWORD)
    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(create_app(server_db.system, server_db.data), host="127.0.0.1",
                                           port=port, log_level="warning", ssl_certfile=str(folder / "server.crt"),
                                           ssl_keyfile=str(folder / "server.key")))
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(200):
        if server.started:
            break
        time.sleep(0.05)
    try:
        url = f"https://localhost:{port}"
        # sistem ne poznaje sertifikat firme → program traži potvrdu otiska
        with pytest.raises(UntrustedCertificate):
            ServerConnection(HttpTransport(url)).health()
        pem, got = fetch_ca(url)
        assert got == fp
        conn = ServerConnection(HttpTransport(url, ca_pem=pem))
        assert conn.health()["status"] == "ok"
        conn.login("vlasnik", PASSWORD, "")  # šifrovana veza do kraja
        # potvrđen sertifikat se čuva u podešavanjima računara i koristi pri sledećem pokretanju
        from reklamacije.infrastructure.paths import AppPaths, ensure_layout
        from reklamacije.infrastructure.remote import config as remote_config
        from reklamacije.infrastructure.remote.config import ServerConfig
        from reklamacije.infrastructure.security.keystore import MemoryKeyStore

        paths = ensure_layout(AppPaths(tmp_path / "racunar"))
        remote_config.save(paths, ServerConfig(url=url, device_id=uuid.uuid4(), tenant_id=uuid.uuid4(), ca_pem=pem),
                           MemoryKeyStore(), "token")
        loaded = remote_config.load(paths)
        assert loaded is not None and loaded.ca_pem == pem
        assert ServerConnection(loaded.transport()).health()["status"] == "ok"
        # drugi CA (lažni server) se ne prihvata ni sa sačuvanim sertifikatom
        other = certificates.create(tmp_path / "drugi", ["localhost"])
        assert other != fp
        foreign = (tmp_path / "drugi" / "ca.crt").read_text()
        with pytest.raises(UntrustedCertificate):
            ServerConnection(HttpTransport(url, ca_pem=foreign)).health()
    finally:
        server.should_exit = True
        time.sleep(0.3)


def test_hostname_must_match_certificate(server_db, tmp_path):
    folder = tmp_path / "sert"
    certificates.create(folder, ["server.firma.rs"])
    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(create_app(server_db.system, server_db.data), host="127.0.0.1",
                                           port=port, log_level="warning", ssl_certfile=str(folder / "server.crt"),
                                           ssl_keyfile=str(folder / "server.key")))
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(200):
        if server.started:
            break
        time.sleep(0.05)
    try:
        pem, _fp = fetch_ca(f"https://127.0.0.1:{port}")
        with pytest.raises(UntrustedCertificate):
            ServerConnection(HttpTransport(f"https://127.0.0.1:{port}", ca_pem=pem)).health()
    finally:
        server.should_exit = True
        time.sleep(0.3)


@pytest.fixture
def pg_bin(monkeypatch, tmp_path_factory):
    import pgembed

    folder = Path(str(pgembed.__file__)).parent / "pginstall" / "bin"
    if sys.platform == "linux":  # psql iz pgembed-a 0.2.0 za Linux je neispravan (ruši se i na --version)
        psql = shutil.which("psql")
        assert psql, "za testove vraćanja na Linux-u potreban je psql iz sistema"
        tools = tmp_path_factory.mktemp("pg_bin")
        for name, source in (("pg_dump", folder / "pg_dump"), ("pg_restore", folder / "pg_restore"), ("psql", psql)):
            (tools / name).symlink_to(source)
        folder = tools
    monkeypatch.setenv(backup.ENV_PG_BIN, str(folder))
    return folder


def _tenants(store) -> list[str]:
    with store.session() as s:
        return sorted(t.name for t in s.scalars(select(Tenant)))


def _security(store) -> tuple:
    from sqlalchemy import text

    with store.session() as s:
        policies = s.execute(text("SELECT tablename, policyname, qual FROM pg_policies ORDER BY 1, 2")).all()
        rls = s.execute(text("SELECT relname FROM pg_class WHERE relrowsecurity ORDER BY 1")).all()
        grants = s.execute(text("SELECT table_name, privilege_type FROM information_schema.role_table_grants "
                                "WHERE grantee = 'dnevnik_app' ORDER BY 1, 2")).all()
        triggers = s.execute(text("SELECT tgname FROM pg_trigger WHERE NOT tgisinternal ORDER BY 1")).all()
    assert policies and rls and grants and triggers
    return policies, rls, grants, triggers


def test_backup_verify_and_restore(server_db, tmp_path, pg_bin):
    from reklamacije.core.services.auth import AuthService

    owner_id = PlatformService(server_db.system).create_owner("vlasnik", "Vlasnik", PASSWORD)
    ctx = AuthService(server_db.system).context(owner_id, None)
    PlatformService(server_db.system).create_tenant(ctx, "Firma A")
    folder = tmp_path / "kopije"
    security = _security(server_db.system)
    b = backup.create(server_db.url, folder)
    assert b.path.exists() and not b.automatic and b.size > 0
    backup.verify(b.path)
    # posle kopije: nova firma; vraćanje → stanje iz kopije
    PlatformService(server_db.system).create_tenant(ctx, "Firma B")
    assert _tenants(server_db.system) == ["Firma A", "Firma B"]
    server_db.system.engine.dispose()
    server_db.data.engine.dispose()
    backup.restore(server_db.url, b.path)
    assert _tenants(server_db.system) == ["Firma A"]
    # posle vraćanja: ista pravila RLS-a, ista prava uloge aplikacije, okidači
    assert _security(server_db.system) == security
    # izmenjena kopija se ne vraća
    with b.path.open("r+b") as f:
        f.seek(100)
        f.write(b"\x00\x01\x02")
    with pytest.raises(backup.BackupError, match="kontrolni zbir"):
        backup.restore(server_db.url, b.path)


def test_restore_of_backup_from_before_schema_upgrade(pg_uri, tmp_path, pg_bin, monkeypatch):
    """ADR-085: tabele iz novije šeme ne ostaju posle vraćanja, pa nadogradnja ponovo uspeva; neuspeh ne menja bazu."""
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url

    from reklamacije.infrastructure.server_db.migrate import current_revision, head_revision, upgrade

    name = f"t_{uuid.uuid4().hex[:12]}"
    admin = create_engine(make_url(pg_uri).set(drivername="postgresql+psycopg"), isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}"'))
    url = make_url(pg_uri).set(database=name)
    engine = create_engine(url.set(drivername="postgresql+psycopg"))
    plain = url.render_as_string(hide_password=False)
    upgrade(engine, "s0009")
    old = backup.create(plain, tmp_path / "kopije")
    upgrade(engine)
    run = backup._run  # noqa: SLF001

    def broken(args, env):
        out = run(args, env)
        if "--file" in args and "--no-owner" in args and "--format=custom" not in args:
            with Path(args[args.index("--file") + 1]).open("a") as f:
                f.write("\nSELECT 1/0;\n")
        return out

    monkeypatch.setattr(backup, "_run", broken)
    with pytest.raises(backup.BackupError, match="psql"):
        backup.restore(plain, old.path)
    assert current_revision(engine) == head_revision()
    monkeypatch.setattr(backup, "_run", run)
    for _ in range(2):  # i kopija već vraćene baze mora da može da se vrati
        backup.restore(plain, old.path)
        assert current_revision(engine) == "s0009"
        old = backup.create(plain, tmp_path / "kopije", now=datetime.now(UTC) + timedelta(minutes=1))
        upgrade(engine)
        assert current_revision(engine) == head_revision()
    assert not list((tmp_path / "kopije").glob("*.baza-provera"))
    engine.dispose()
    admin.dispose()


def test_backup_one_file_each_attachments_once_merged_on_prune(server_db, tmp_path, pg_bin, monkeypatch, capsys):
    """ADR-034: kopija = jedan fajl (baza + samo novi prilozi); brisanjem najstarije prilozi prelaze u
    preostalu; vraćanje uzima priloge iz ranijih kopija u istom folderu."""
    import zipfile

    att = server_db.system.attachments
    assert att is not None
    big = os.urandom(3 * 1024 * 1024 + 5)  # 4 bloka
    first, _sha, _n = att.put(big)
    folder = tmp_path / "kopije"
    t0 = datetime(2026, 12, 1, 2, 0, tzinfo=UTC)
    b1 = backup.create(server_db.url, folder, automatic=True, now=t0, keep=14)
    assert b1.path.suffix == ".kopija" and b1.size > len(big)
    assert backup._held(b1.path) == {str(first)}  # noqa: SLF001
    second, _sha, _n = att.put(b"drugi prilog")
    b2 = backup.create(server_db.url, folder, automatic=True, now=t0 + timedelta(days=1), keep=14)
    assert backup._held(b2.path) == {str(second)} and b2.size < len(big) / 2  # noqa: SLF001
    assert sorted(p.name for p in folder.iterdir() if not p.name.endswith(".sha256")) == sorted(
        [b1.path.name, b2.path.name])  # bez foldera sa hiljadama fajlova
    backup.verify(b2.path)
    # brisanje najstarije (čuva se 1): prvi prilog prelazi u drugu kopiju, pa ona sama sve sadrži
    assert backup.prune(folder, keep=1) == 1 and not b1.path.exists()
    assert backup._held(b2.path) == {str(first), str(second)}  # noqa: SLF001
    backup.verify(b2.path)
    # vraćanje: prilog dodat posle kopije nestaje, ostali su celi
    att.put(b"posle kopije")
    server_db.system.engine.dispose()
    server_db.data.engine.dispose()
    backup.restore(server_db.url, b2.path)
    assert att.get(first) == big and att.get(second) == b"drugi prilog" and att.ids() == {first, second}
    # treća kopija ne ponavlja priloge; bez ranije kopije u folderu nije potpuna
    b3 = backup.create(server_db.url, folder, now=t0 + timedelta(days=2))
    assert backup._held(b3.path) == set()  # noqa: SLF001
    aside = tmp_path / "skloni"
    aside.mkdir()
    b2.path.rename(aside / b2.path.name)
    with pytest.raises(backup.BackupError, match="Nedostaje 2 priloga"):
        backup.verify(b3.path)
    (aside / b2.path.name).rename(b2.path)
    # provera celog niza (ADR-034): sve ispravno, ishod se pamti
    assert backup.check_due(folder)
    ok = backup.check_all(folder)
    assert ok.ok and ok.checked == 2 and not backup.check_due(folder)
    monkeypatch.setenv("DNEVNIK_SERVER_KOPIJE", str(folder))
    assert cli.main(["proveri-kopije"]) == 0 and "svih 2 kopija je ispravno" in capsys.readouterr().out
    # izmenjen fajl se otkriva
    with b2.path.open("r+b") as f:
        f.seek(200)
        f.write(b"\x00\x01\x02")
    with pytest.raises(backup.BackupError, match="kontrolni zbir"):
        backup.verify(b3.path)
    with pytest.raises(backup.BackupError, match="kontrolni zbir"):
        backup.restore(server_db.url, b3.path)
    (folder / "dnevnik-auto-x.kopija.u-izradi").write_bytes(b"x")
    bad = backup.check_all(folder)
    assert not bad.ok and any(b2.path.name in p and "kontrolni zbir" in p for p in bad.problems)
    assert any("nedovršen fajl" in p for p in bad.problems) and backup.last_check(folder) == bad
    assert cli.main(["proveri-kopije"]) == 1 and "PROVERA KOPIJA – PROBLEMI" in capsys.readouterr().out
    assert zipfile.is_zipfile(b3.path)


def test_backup_schedule(tmp_path, monkeypatch, capsys):
    folder = tmp_path / "kopije"
    assert backup.load_schedule(folder) == backup.Schedule(1, 14)
    assert backup.next_due(folder, backup.Schedule(7, 8)) is None  # nema kopija – odmah
    with pytest.raises(backup.BackupError):
        backup.save_schedule(folder, 0, 5)
    s = backup.save_schedule(folder, 7, 8)
    assert backup.load_schedule(folder) == s
    now = datetime.now(UTC)
    (folder / f"dnevnik-auto-{now.astimezone():%Y%m%d-%H%M%S}.kopija").write_bytes(b"x")
    due = backup.next_due(folder, s)
    assert due is not None and timedelta(days=6) < due - now < timedelta(days=7)
    monkeypatch.setenv("DNEVNIK_SERVER_KOPIJE", str(folder))
    monkeypatch.setenv("DNEVNIK_SERVER_BAZA", "postgresql://x@localhost/nema")
    # nije na redu – ne dira bazu; nedeljna provera ipak radi i otkriva lažnu „kopiju“
    assert cli.main(["kopija", "--auto"]) == 1
    out = capsys.readouterr().out
    assert "još nije na redu" in out and "PROVERA KOPIJA – PROBLEMI (1)" in out
    assert cli.main(["kopija", "--auto"]) == 1  # dok problem traje, proverava se svaki dan
    capsys.readouterr()
    for p in folder.glob("dnevnik-*"):
        p.unlink()
    (folder / f"dnevnik-auto-{now.astimezone():%Y%m%d-%H%M%S}.kopija").write_bytes(b"x")
    (folder / backup.CHECK_FILE).write_text(json.dumps({"vreme": now.isoformat(), "kopija": 1, "greske": []}))
    assert cli.main(["kopija", "--auto"]) == 0  # ispravna provera ove nedelje – ne ponavlja se
    assert "PROVERA" not in capsys.readouterr().out
    assert cli.main(["podesi-kopije"]) == 0 and "na svakih 7 dana; čuva se 8" in capsys.readouterr().out
    assert cli.main(["podesi-kopije", "--cuvaj", "30"]) == 0
    assert backup.load_schedule(folder) == backup.Schedule(7, 30)
    # nedeljna provera: posle 7 dana ponovo na redu
    capsys.readouterr()
    empty = tmp_path / "prazno"
    monkeypatch.setenv("DNEVNIK_SERVER_KOPIJE", str(empty))
    assert cli.main(["proveri-kopije"]) == 1 and "nema kopija" in capsys.readouterr().out
    empty.mkdir()
    first = backup.check_all(empty, now=now)
    assert first.ok and not backup.check_due(empty, now + timedelta(days=6))
    assert backup.check_due(empty, now + timedelta(days=7))


def test_usage_command(server_db, tmp_path, pg_bin, monkeypatch, capsys):
    att = server_db.system.attachments
    assert att is not None
    att.put(os.urandom(2 * 1024 * 1024))
    folder = tmp_path / "kopije"
    backup.create(server_db.url, folder)
    monkeypatch.setenv("DNEVNIK_SERVER_BAZA", server_db.url)
    monkeypatch.setenv("DNEVNIK_SERVER_KOPIJE", str(folder))
    assert cli.main(["zauzece"]) == 0
    out = capsys.readouterr().out
    assert "Baza servera:" in out and "reklamacija: 0" in out
    assert "Rezervne kopije: 1 kopija, ukupno 2." in out and "na svakih 1 dana" in out and "slobodno" in out
    assert "Procena do punog diska: još nema dovoljno podataka" in out  # nema reklamacija
    assert "Poslednja provera svih kopija: još nije rađena" in out


def test_automatic_backups_keep_last_14(tmp_path):
    folder = tmp_path / "kopije"
    folder.mkdir()
    start = datetime(2026, 12, 1, 2, 0, tzinfo=UTC)
    for i in range(16):
        when = (start + timedelta(days=i)).astimezone()
        (folder / f"dnevnik-auto-{when:%Y%m%d-%H%M%S}.dump").write_bytes(b"x")
    (folder / "dnevnik-rucno-20250101-120000.dump").write_bytes(b"x")
    assert backup.prune(folder) == 2
    left = backup.list_backups(folder)
    assert len([b for b in left if b.automatic]) == 14 and any(not b.automatic for b in left)
    assert min(b.created for b in left if b.automatic) == start + timedelta(days=2)


def test_settings_file(tmp_path, monkeypatch):
    f = tmp_path / "dnevnik-server.env"
    f.write_text("# komentar\nDNEVNIK_SERVER_BAZA=postgresql://a:tajna@localhost/b\n"
                 'DNEVNIK_SERVER_PORT="9443"\nPRAZNO\n', encoding="utf-8")
    monkeypatch.delenv("DNEVNIK_SERVER_BAZA", raising=False)
    monkeypatch.setenv("DNEVNIK_SERVER_PORT", "8000")  # već postavljeno ima prednost
    cli.load_settings(str(f))
    assert os.environ["DNEVNIK_SERVER_BAZA"] == "postgresql://a:tajna@localhost/b"
    assert os.environ["DNEVNIK_SERVER_PORT"] == "8000"
    monkeypatch.delenv("DNEVNIK_SERVER_BAZA")


def test_schema_upgrade_requires_backup(pg_uri, tmp_path, monkeypatch, pg_bin, capsys):

    from alembic import command
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url

    from reklamacije.infrastructure.server_db import migrate
    from reklamacije.infrastructure.server_db.store import PostgresStore

    name = f"t_{uuid.uuid4().hex[:12]}"
    admin = create_engine("postgresql+psycopg://" + pg_uri.removeprefix("postgresql://"),
                          isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}"'))
    url = make_url(pg_uri).set(database=name).render_as_string(hide_password=False)
    store = PostgresStore(url, rls=False)
    try:
        cfg = migrate._config()
        with store.engine.begin() as conn:  # baza na starijoj šemi (kao pre nadogradnje servera)
            cfg.attributes["connection"] = conn
            command.upgrade(cfg, "s0003")
        monkeypatch.setenv(cli.ENV_DB, url)
        monkeypatch.delenv(cli.ENV_APP_PASSWORD, raising=False)
        monkeypatch.delenv("DNEVNIK_SERVER_KOPIJE", raising=False)
        assert cli.main(["migriraj"]) == 1  # bez foldera kopija nema nadogradnje
        assert migrate.current_revision(store.engine) == "s0003"
        monkeypatch.setenv("DNEVNIK_SERVER_KOPIJE", str(tmp_path / "kopije"))
        assert cli.main(["migriraj"]) == 0
        assert migrate.current_revision(store.engine) == migrate.head_revision()
        made = backup.list_backups(tmp_path / "kopije")
        assert len(made) == 1 and not made[0].automatic
        assert "Rezervna kopija pre nadogradnje" in capsys.readouterr().out
    finally:
        store.dispose()
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
        admin.dispose()


def test_log_file_and_rotation(tmp_path, monkeypatch):
    import sys

    log = tmp_path / "logovi" / "server.log"
    log.parent.mkdir()
    log.write_bytes(b"x" * (cli.LOG_MAX + 1))
    monkeypatch.setattr(sys, "stdout", sys.stdout)
    monkeypatch.setattr(sys, "stderr", sys.stderr)
    monkeypatch.setenv(cli.ENV_CERTS, str(tmp_path / "nema"))
    assert cli.main(["--log", str(log), "sertifikat", "--otisak"]) == 1
    sys.stdout.close()
    assert (tmp_path / "logovi" / "server.log.1").stat().st_size == cli.LOG_MAX + 1
    text = log.read_text(encoding="utf-8")
    assert text.startswith("=== ")
    assert "Sertifikaciono telo" in text


def test_server_requires_newer_program(server_db):
    """ADR-031: server javlja najstariju podržanu verziju i odbija stariji program (426, UpdateRequired)."""
    from fastapi.testclient import TestClient

    from reklamacije.core.errors import UpdateRequired
    from reklamacije.infrastructure.remote.client import raise_for

    PlatformService(server_db.system).create_owner("vlasnik", "Vlasnik", PASSWORD)
    c = TestClient(create_app(server_db.system, server_db.data, min_client_version="0.2.0"), client=("127.0.0.1", 50000))
    health = c.get("/api/v1/zdravlje").json()
    assert health["min_verzija_programa"] == "0.2.0"
    body = {"korisnicko_ime": "vlasnik", "lozinka": PASSWORD, "token_uredjaja": ""}
    r = c.post("/api/v1/prijava", json=body)  # program bez zaglavlja = 0.1.0 (pre ADR-031)
    assert r.status_code == 426 and r.json()["vrsta"] == "UpdateRequired"
    with pytest.raises(UpdateRequired, match="najmanje 0.2.0"):
        raise_for(r.status_code, r.json())
    r = c.post("/api/v1/prijava", json=body, headers={"X-Dnevnik-Verzija": "0.1.9"})
    assert r.status_code == 426
    r = c.post("/api/v1/prijava", json=body, headers={"X-Dnevnik-Verzija": "0.2.0"})
    assert r.status_code == 200 and r.json()["token"]
    # podrazumevano (0.1.0) i program bez zaglavlja radi
    c2 = TestClient(create_app(server_db.system, server_db.data), client=("127.0.0.1", 50000))
    assert c2.post("/api/v1/prijava", json=body).status_code == 200


def test_program_sends_its_version(server_db, tmp_path):
    """Pravi HTTP klijent programa šalje svoju verziju; stariji od zahtevanog dobija UpdateRequired."""
    from reklamacije import __version__
    from reklamacije.core.errors import UpdateRequired
    from reklamacije.infrastructure.update import _version_tuple

    PlatformService(server_db.system).create_owner("vlasnik", "Vlasnik", PASSWORD)
    newer = ".".join(str(x) for x in (_version_tuple(__version__)[0] + 1, 0, 0))
    for minimum, ok in ((__version__, True), (newer, False)):
        port = _free_port()
        server = uvicorn.Server(uvicorn.Config(create_app(server_db.system, server_db.data, min_client_version=minimum),
                                               host="127.0.0.1", port=port, log_level="warning"))
        threading.Thread(target=server.run, daemon=True).start()
        for _ in range(200):
            if server.started:
                break
            time.sleep(0.05)
        try:
            conn = ServerConnection(HttpTransport(f"http://127.0.0.1:{port}"))
            assert conn.health()["min_verzija_programa"] == minimum
            if ok:
                conn.login("vlasnik", PASSWORD, "")
            else:
                with pytest.raises(UpdateRequired):
                    conn.login("vlasnik", PASSWORD, "")
        finally:
            server.should_exit = True
            time.sleep(0.3)


def test_fsync_uses_writable_handle(tmp_path, monkeypatch):
    """Na Windows-u fsync na ručki samo za čitanje javlja „Bad file descriptor“ (CI 13.12.2026)."""
    if sys.platform == "win32":  # pyright tada ne proverava ostatak (fcntl postoji samo na POSIX-u)
        pytest.skip("provera zastavica ručke postoji samo na POSIX sistemima")
    import fcntl

    get_flags, f_getfl, accmode = fcntl.fcntl, fcntl.F_GETFL, os.O_ACCMODE
    modes = []
    real = os.fsync

    def check(fd: int) -> None:
        modes.append(get_flags(fd, f_getfl) & accmode)
        real(fd)

    monkeypatch.setattr(backup.os, "fsync", check)
    tmp, final = tmp_path / "a.u-izradi", tmp_path / "a.kopija"
    tmp.write_bytes(b"sadrzaj")
    backup._fsync_replace(tmp, final)  # noqa: SLF001
    assert modes and all(m != os.O_RDONLY for m in modes)
    assert final.read_bytes() == b"sadrzaj" and not tmp.exists()


def test_alternate_server_addresses(server_db, tmp_path):
    """ADR-035: više adresa istog servera – prelazak samo kad server na adresi ne odgovara."""
    folder = tmp_path / "sert"
    certificates.create(folder, ["localhost"], "Probna firma")  # 127.0.0.1 NIJE u sertifikatu
    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(create_app(server_db.system, server_db.data), host="127.0.0.1",
                                           port=port, log_level="warning", ssl_certfile=str(folder / "server.crt"),
                                           ssl_keyfile=str(folder / "server.key")))
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(200):
        if server.started:
            break
        time.sleep(0.05)
    try:
        good = f"https://localhost:{port}"
        closed = f"https://localhost:{_free_port()}"  # niko ne sluša
        not_in_cert = f"https://127.0.0.1:{port}"
        pem = (folder / "ca.crt").read_text()
        switched: list[str] = []
        # glavna ne odgovara → rezervna; zapamti se
        t = HttpTransport(closed, ca_pem=pem, alternates=[good], on_switch=switched.append)
        assert ServerConnection(t).health()["status"] == "ok"
        assert t.base_url == good and switched == [good]
        assert ServerConnection(t).health()["status"] == "ok" and switched == [good]  # bez novog prelaska
        # adresa koja nije u sertifikatu se ne prihvata; rezervna radi
        t = HttpTransport(not_in_cert, ca_pem=pem, alternates=[good])
        assert ServerConnection(t).health()["status"] == "ok" and t.base_url == good
        with pytest.raises(UntrustedCertificate):
            ServerConnection(HttpTransport(not_in_cert, ca_pem=pem)).health()
        with pytest.raises(UntrustedCertificate):  # nijedna adresa nije u sertifikatu
            ServerConnection(HttpTransport(not_in_cert, ca_pem=pem, alternates=[not_in_cert + "/"])).health()
        # odgovor servera (i greška) se ne ponavlja na drugoj adresi
        t = HttpTransport(good, ca_pem=pem, alternates=[closed], on_switch=switched.append)
        status, _payload = t.request("GET", "/api/v1/ne-postoji")
        assert status == 404 and t.base_url == good and switched == [good]
        # počinje od poslednje adrese koja je radila
        t = HttpTransport(closed, ca_pem=pem, alternates=[good], current=good)
        assert t.base_url == good and ServerConnection(t).health()["status"] == "ok"
        # nijedna ne odgovara
        with pytest.raises(ConnectionLost, match="ni na jednoj adresi"):
            ServerConnection(HttpTransport(closed, ca_pem=pem,
                                           alternates=[f"https://localhost:{_free_port()}"])).health()
        # sačuvano podešavanje računara
        from reklamacije.infrastructure.paths import AppPaths, ensure_layout
        from reklamacije.infrastructure.remote import config as remote_config
        from reklamacije.infrastructure.remote.config import ServerConfig

        paths = ensure_layout(AppPaths(tmp_path / "racunar"))
        cfg = ServerConfig(url=closed, device_id=uuid.uuid4(), tenant_id=uuid.uuid4(), ca_pem=pem,
                           alternates=[good])
        token_key = cfg.token_key
        remote_config.save(paths, cfg)
        loaded = remote_config.load(paths)
        assert loaded is not None and loaded.alternates == [good] and loaded.token_key == token_key
        tr = loaded.transport(on_switch=lambda u: setattr(loaded, "last_url", u))
        assert ServerConnection(tr).health()["status"] == "ok" and loaded.last_url == good
    finally:
        server.should_exit = True
        time.sleep(0.3)


def test_upgrade_gives_catalog_to_the_only_firm(pg_uri):
    """ADR-042: s0010 sa podacima → s0011; firma sa jednim pravnim licem dobija svoje, ostale zajedničko."""
    from alembic import command
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url

    from reklamacije.infrastructure.server_db import migrate
    from reklamacije.infrastructure.server_db.store import PostgresStore

    name = f"t_{uuid.uuid4().hex[:12]}"
    admin = create_engine("postgresql+psycopg://" + pg_uri.removeprefix("postgresql://"), isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}"'))
    store = PostgresStore(make_url(pg_uri).set(database=name).render_as_string(hide_password=False), rls=False)

    def add(conn, table: str, **values) -> uuid.UUID:  # noqa: ANN001, ANN003
        """Red sa praznim obaveznim poljima (šema pre nadogradnje, bez modela)."""
        row: dict = {"id": uuid.uuid4(), **values}
        for col, kind in conn.execute(text("SELECT column_name, data_type FROM information_schema.columns WHERE "
                                           "table_name = :t AND is_nullable = 'NO' AND column_default IS NULL"), {"t": table}):
            row.setdefault(col, 1 if kind in ("integer", "bigint") else "2026-12-01" if "timestamp" in kind else
                           False if kind == "boolean" else "{}" if kind.startswith("json") else "")
        conn.execute(text(f"INSERT INTO {table} ({', '.join(row)}) VALUES ({', '.join(':' + k for k in row)})"), row)
        return row["id"]

    try:
        cfg = migrate._config()
        want = {}
        with store.engine.begin() as conn:
            cfg.attributes["connection"] = conn
            command.upgrade(cfg, "s0010")
            for firms in (1, 2):
                tid = add(conn, "tenants", name=f"Firma {firms}", status="active")
                ids = [add(conn, "business_entities", tenant_id=tid, name=f"PL {i}") for i in range(firms)]
                owner = ids[0] if firms == 1 else None
                want[add(conn, "products", tenant_id=tid, name="Artikal")] = owner
                want[add(conn, "customers", tenant_id=tid, name="Partner", kind="company")] = owner
                want[add(conn, "customers", tenant_id=tid, name="Potrošač", kind="person")] = None
            before = conn.execute(text("SELECT max(seq) FROM sync_changes")).scalar_one()
        with store.engine.begin() as conn:
            cfg.attributes["connection"] = conn
            command.upgrade(cfg, "head")
        with store.engine.connect() as conn:
            got = dict(conn.execute(text("SELECT id, business_entity_id FROM products UNION ALL "
                                         "SELECT id, business_entity_id FROM customers")).tuples().all())
            changed = conn.execute(text("SELECT count(*) FROM sync_changes WHERE seq > :n"), {"n": before}).scalar_one()
        assert got == want and changed == 2  # dodeljeni zapisi stižu i računarima
    finally:
        store.dispose()
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
        admin.dispose()


def test_warning_when_backups_are_late_or_broken(tmp_path, monkeypatch):
    """ADR-068: administrator vidi da kopija kasni ili da provera ima grešku; provera svaki fajl čita jednom."""
    from datetime import UTC, datetime, timedelta

    from reklamacije.infrastructure.remote.info import parse
    from reklamacije.infrastructure.server_db import backup

    now = datetime(2027, 1, 10, 12, tzinfo=UTC)
    assert "nijednu" in backup.warning(tmp_path, now)

    def copy(when: datetime) -> None:
        (tmp_path / f"dnevnik-auto-{when.astimezone():%Y%m%d-%H%M%S}.kopija").write_bytes(b"x")

    copy(now - timedelta(days=3))
    assert "na vreme" in backup.warning(tmp_path, now)
    backup.save_schedule(tmp_path, 7, 5)  # kopija na svakih 7 dana još ne kasni
    assert backup.warning(tmp_path, now) == ""
    monkeypatch.setattr(backup, "verify", lambda *a, **k: (_ for _ in ()).throw(backup.BackupError("oštećena")))
    backup.check_all(tmp_path, now)
    assert "grešku" in backup.warning(tmp_path, now)
    assert parse({"upozorenje_kopije": "Kasni."}).backup_warning == "Kasni." and parse({}).backup_warning == ""

    f = tmp_path / "a.kopija"
    f.write_bytes(b"1")
    backup._write_sha(f)
    read: list[int] = []
    real = backup._sha
    monkeypatch.setattr(backup, "_sha", lambda p: (read.append(1), real(p))[1])
    sums: dict = {}
    for _ in range(3):
        backup._check_sha(f, sums)
    assert len(read) == 1


def test_warning_before_certificate_expires(tmp_path):
    """ADR-070: 60 dana pre isteka administrator dobija upozorenje; posle obnove ga nema."""
    from datetime import UTC, datetime, timedelta

    made = datetime(2026, 12, 20, 12, tzinfo=UTC)
    end = made + timedelta(days=certificates.SERVER_DAYS)
    folder = tmp_path / "s"
    certificates.create(folder, ["localhost"], now=made)
    cert = folder / "server.crt"
    pem = cert.read_bytes()
    assert certificates.warning(pem, end - timedelta(days=61)) == ""
    assert "važi do 24.03.2029" in certificates.warning(pem, end - timedelta(days=59))
    assert "Sertifikat firme" in certificates.warning(pem, made + timedelta(days=certificates.CA_DAYS - 59))
    certificates.create(folder, ["localhost"], now=end)
    assert "važi do" in certificates.warning(pem, end)  # dok se server ne pokrene ponovo, koristi stari
    assert certificates.warning(cert.read_bytes(), end) == ""
