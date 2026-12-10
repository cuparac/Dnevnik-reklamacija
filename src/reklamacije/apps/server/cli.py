# pyright: reportMissingImports=false
# (serverski paketi su u posebnoj grupi – CI za desktop ih ne instalira; vidi ADR-028)
"""Komande serverskog programa (ADR-028).

Adresa baze se zadaje promenljivom okruženja (ne u komandnoj liniji – lozinka bi se videla u spisku
procesa):

* ``DNEVNIK_SERVER_BAZA`` – adresa PostgreSQL baze za vlasnika šeme, npr.
  ``postgresql://dnevnik:<lozinka>@localhost/dnevnik``;
* ``DNEVNIK_SERVER_APP_LOZINKA`` – lozinka uloge ``dnevnik_app`` (ako baza traži lozinku);
* ``DNEVNIK_SERVER_KLJUC_PRILOGA`` – putanja fajla sa ključem za šifrovanje priloga (van baze; čuvati
  i posebnu kopiju ključa – bez njega se prilozi iz rezervne kopije ne mogu pročitati, ADR-029).

Komande::

    dnevnik-server kljuc-priloga     # jednom: pravi fajl ključa priloga (nikad ne prepisuje postojeći)
    dnevnik-server migriraj          # pravi ili nadograđuje šemu
    dnevnik-server vlasnik           # jednom: nalog vlasnika platforme (lozinku kuca vlasnik)
    dnevnik-server kod-prelaska      # kod za prelazak firme sa lokalnog rada na server (7.5)
    dnevnik-server pokreni [--adresa 127.0.0.1] [--port 8443] [--sertifikat F --kljuc F]

Bez HTTPS sertifikata server sluša samo na ovom računaru (127.0.0.1) – za probe.
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys

from reklamacije.core.errors import DomainError

ENV_DB = "DNEVNIK_SERVER_BAZA"
ENV_APP_PASSWORD = "DNEVNIK_SERVER_APP_LOZINKA"
ENV_ATTACHMENT_KEY = "DNEVNIK_SERVER_KLJUC_PRILOGA"


def _key_path():
    from pathlib import Path

    raw = os.environ.get(ENV_ATTACHMENT_KEY, "").strip()
    if not raw:
        raise SystemExit(f"Postavite promenljivu okruženja {ENV_ATTACHMENT_KEY} (putanja fajla ključa priloga).")
    return Path(raw)


def cmd_new_key() -> int:
    from reklamacije.infrastructure.server_db.attachments import AttachmentKeyError, create_key_file

    path = _key_path()
    try:
        create_key_file(path)
    except AttachmentKeyError as exc:
        print(exc)
        return 1
    print(f"Ključ priloga je napravljen: {path}\n"
          "Sačuvajte kopiju ključa odvojeno od rezervnih kopija baze (bez ključa prilozi se ne mogu pročitati).")
    return 0


def _db_url() -> str:
    url = os.environ.get(ENV_DB, "").strip()
    if not url:
        raise SystemExit(f"Postavite promenljivu okruženja {ENV_DB} (adresa PostgreSQL baze).")
    return url


def cmd_migrate() -> int:
    from reklamacije.infrastructure.server_db.migrate import current_revision, head_revision, upgrade
    from reklamacije.infrastructure.server_db.store import PostgresStore

    store = PostgresStore(_db_url(), rls=False)
    before = current_revision(store.engine)
    upgrade(store.engine)
    print(f"Šema servera: {before or 'prazna baza'} → {head_revision()}")
    password = os.environ.get(ENV_APP_PASSWORD)
    if password:
        from sqlalchemy import text

        with store.engine.begin() as conn:  # lozinka uloge aplikacije – nikad u migraciji/kodu
            quoted = conn.execute(text("SELECT quote_literal(:p)"), {"p": password}).scalar_one()
            conn.execute(text(f"ALTER ROLE dnevnik_app PASSWORD {quoted}"))
        print("Lozinka uloge dnevnik_app je postavljena.")
    store.dispose()
    return 0


def cmd_owner() -> int:
    from reklamacije.core.services.platform import PlatformService
    from reklamacije.infrastructure.server_db.store import PostgresStore

    store = PostgresStore(_db_url(), rls=False)
    svc = PlatformService(store)
    if svc.is_initialized():
        print("Nalog vlasnika platforme već postoji.")
        return 1
    username = input("Korisničko ime vlasnika platforme: ").strip()
    name = input("Ime i prezime: ").strip()
    p1 = getpass.getpass("Lozinka: ")
    if p1 != getpass.getpass("Ponovite lozinku: "):
        print("Lozinke se ne poklapaju.")
        return 1
    try:
        svc.create_owner(username, name, p1)
    except DomainError as exc:
        print(exc)
        return 1
    print("Nalog vlasnika platforme je napravljen.")
    return 0


def cmd_migration_code() -> int:
    """Vlasnik platforme: kod kojim firma prebacuje svoje lokalne podatke na server (7.5)."""
    from reklamacije.core.services.auth import AuthService
    from reklamacije.core.services.server_migration import ServerMigrationService
    from reklamacije.infrastructure.server_db.store import PostgresStore

    store = PostgresStore(_db_url(), rls=False)
    auth = AuthService(store)
    try:
        user_id = auth.login(input("Korisničko ime vlasnika platforme: ").strip(), getpass.getpass("Lozinka: "))
        code = ServerMigrationService(store).create_code(auth.context(user_id, None))
    except DomainError as exc:
        print(exc)
        return 1
    finally:
        store.dispose()
    print(f"Kod za prelazak firme na server: {code}\n"
          "Važi 7 dana i može se iskoristiti jednom. Administrator firme ga unosi u programu:\n"
          "Podešavanja → Rezervne kopije → Prebaci firmu na server…")
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    import uvicorn

    from reklamacije.apps.server.app import create_app
    from reklamacije.infrastructure.server_db.migrate import current_revision, head_revision
    from reklamacije.infrastructure.server_db.store import PostgresStore, app_url

    from reklamacije.infrastructure.server_db.attachments import AttachmentKeyError, load_key_file

    url = _db_url()
    try:
        key = load_key_file(_key_path())
    except AttachmentKeyError as exc:
        print(exc)
        return 1
    system = PostgresStore(url, rls=False, attachment_key=key)
    if current_revision(system.engine) != head_revision():
        print("Šema baze nije nadograđena – pokrenite prvo: dnevnik-server migriraj")
        return 1
    data = PostgresStore(app_url(url, password=os.environ.get(ENV_APP_PASSWORD)), rls=True)
    tls = bool(args.sertifikat and args.kljuc)
    if not tls and args.adresa not in ("127.0.0.1", "localhost", "::1"):
        print("Bez HTTPS sertifikata (--sertifikat, --kljuc) server sme da sluša samo na ovom računaru.")
        return 1
    try:
        app = create_app(system, data)
    except AttachmentKeyError as exc:
        print(exc)
        return 1
    uvicorn.run(app, host=args.adresa, port=args.port, ssl_certfile=args.sertifikat,
                ssl_keyfile=args.kljuc, log_level="info", access_log=False, server_header=False)
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="dnevnik-server", description="Dnevnik reklamacija – server")
    sub = p.add_subparsers(dest="komanda", required=True)
    sub.add_parser("kljuc-priloga", help="pravi fajl ključa za šifrovanje priloga (jednom)")
    sub.add_parser("migriraj", help="pravi ili nadograđuje šemu baze")
    sub.add_parser("vlasnik", help="pravi nalog vlasnika platforme (jednom)")
    sub.add_parser("kod-prelaska", help="kod za prelazak firme sa lokalnog rada na server")
    s = sub.add_parser("pokreni", help="pokreće server")
    s.add_argument("--adresa", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8443)
    s.add_argument("--sertifikat")
    s.add_argument("--kljuc")
    args = p.parse_args(argv)
    if args.komanda == "kljuc-priloga":
        return cmd_new_key()
    if args.komanda == "migriraj":
        return cmd_migrate()
    if args.komanda == "vlasnik":
        return cmd_owner()
    if args.komanda == "kod-prelaska":
        return cmd_migration_code()
    return cmd_serve(args)


if __name__ == "__main__":
    sys.exit(main())
