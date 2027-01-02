# pyright: reportMissingImports=false
# (serverski paketi su u posebnoj grupi – CI za desktop ih ne instalira; vidi ADR-028)
"""Komande serverskog programa (ADR-028).

Adresa baze se zadaje promenljivom okruženja (ne u komandnoj liniji – lozinka bi se videla u spisku
procesa):

* ``DNEVNIK_SERVER_BAZA`` – adresa PostgreSQL baze za vlasnika šeme, npr.
  ``postgresql://dnevnik:<lozinka>@localhost/dnevnik``;
* ``DNEVNIK_SERVER_APP_LOZINKA`` – lozinka uloge ``dnevnik_app`` (ako baza traži lozinku);
* ``DNEVNIK_SERVER_KLJUC_PRILOGA`` – putanja fajla sa ključem za šifrovanje priloga (van baze; čuvati
  i posebnu kopiju ključa – bez njega se prilozi iz rezervne kopije ne mogu pročitati, ADR-029);
* ``DNEVNIK_SERVER_SERTIFIKATI`` – folder HTTPS sertifikata (``sertifikat`` ga popunjava, ADR-030);
* ``DNEVNIK_SERVER_KOPIJE`` – folder rezervnih kopija baze; ``DNEVNIK_SERVER_PG_BIN`` – folder sa
  ``pg_dump``/``pg_restore``/``psql`` ako nisu u putanji (Windows: ``C:\\Program Files\\PostgreSQL\\17\\bin``);
* ``DNEVNIK_SERVER_ADRESA`` / ``DNEVNIK_SERVER_PORT`` – gde server sluša (podrazumevano 127.0.0.1:8443).

Promenljive se mogu upisati u fajl podešavanja ``KLJUČ=vrednost`` (``--podesavanja F``, promenljiva
``DNEVNIK_SERVER_PODESAVANJA`` ili ``dnevnik-server.env`` pored programa) – tada se lozinke ne vide u
spisku procesa ni u Planeru zadataka. Fajl treba da čita samo nalog pod kojim server radi.

Komande::

    dnevnik-server kljuc-priloga     # jednom: pravi fajl ključa priloga (nikad ne prepisuje postojeći)
    dnevnik-server migriraj          # pravi ili nadograđuje šemu
    dnevnik-server vlasnik           # jednom: nalog vlasnika platforme (lozinku kuca vlasnik)
    dnevnik-server kod-prelaska      # kod za prelazak firme sa lokalnog rada na server (7.5)
    dnevnik-server sertifikat --ime server.firma.rs --ime 192.168.1.10   # HTTPS (ADR-030)
    dnevnik-server kopija | vrati <fajl>     # rezervne kopije (ADR-030; jedan fajl po kopiji – ADR-034)
    dnevnik-server zauzece           # zauzeće: baza, prilozi, kopije, slobodan disk
    dnevnik-server podesi-kopije --svakih-dana 7 --cuvaj 8   # raspored automatskih kopija (ADR-034)
    dnevnik-server proveri-kopije    # provera svih kopija (automatski i jednom nedeljno)
    dnevnik-server pokreni [--adresa 127.0.0.1] [--port 8443] [--sertifikat F --kljuc F]

Bez HTTPS sertifikata server sluša samo na ovom računaru (127.0.0.1) – za probe.
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys
from datetime import UTC, datetime, timedelta

from reklamacije.core.errors import DomainError

ENV_DB = "DNEVNIK_SERVER_BAZA"
ENV_APP_PASSWORD = "DNEVNIK_SERVER_APP_LOZINKA"
ENV_ATTACHMENT_KEY = "DNEVNIK_SERVER_KLJUC_PRILOGA"
ENV_CERTS = "DNEVNIK_SERVER_SERTIFIKATI"
ENV_SETTINGS = "DNEVNIK_SERVER_PODESAVANJA"
ENV_HOST, ENV_PORT = "DNEVNIK_SERVER_ADRESA", "DNEVNIK_SERVER_PORT"
# adrese (osim samog servera) sa kojih se vlasnik platforme sme prijaviti preko mreže; prazno – nijedna
ENV_OWNER_FROM = "DNEVNIK_SERVER_VLASNIK_ADRESE"
SETTINGS_FILE = "dnevnik-server.env"


def load_settings(path: str | None) -> None:
    """``KLJUČ=vrednost`` iz fajla podešavanja; promenljive koje su već postavljene imaju prednost."""
    from pathlib import Path

    if path:
        f = Path(path)
    elif os.environ.get(ENV_SETTINGS):
        f = Path(os.environ[ENV_SETTINGS])
    else:
        base = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path.cwd()
        f = base / SETTINGS_FILE
        if not f.exists():
            return
    try:
        lines = f.read_text(encoding="utf-8-sig").splitlines()
    except OSError as exc:
        raise SystemExit(f"Fajl podešavanja nije moguće pročitati: {f}") from exc
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"'))


LOG_MAX = 10 * 1024 * 1024


def _log_to(path: str) -> None:
    """Izlaz (i log servera) u fajl; preko 10 MB stari log postaje ``.1`` (čuva se jedan)."""
    from datetime import datetime
    from pathlib import Path

    log = Path(path)
    log.parent.mkdir(parents=True, exist_ok=True)
    if log.exists() and log.stat().st_size > LOG_MAX:
        log.replace(log.with_name(log.name + ".1"))
    stream = log.open("a", encoding="utf-8", errors="replace", buffering=1)
    stream.write(f"=== {datetime.now():%d.%m.%Y %H:%M:%S} {' '.join(sys.argv[1:])}\n")
    sys.stdout = sys.stderr = stream


def _cert_folder():
    from pathlib import Path

    raw = os.environ.get(ENV_CERTS, "").strip()
    if not raw:
        raise SystemExit(f"Postavite promenljivu okruženja {ENV_CERTS} (folder HTTPS sertifikata).")
    return Path(raw)


def cmd_certificate(args: argparse.Namespace) -> int:
    from reklamacije.infrastructure.server_db.certificates import CertificateError, ca_fingerprint, create

    folder = _cert_folder()
    try:
        if args.otisak:
            print(f"Otisak sertifikata firme:\n{ca_fingerprint(folder)}")
            return 0
        fp = create(folder, args.ime or [], args.firma or "")
    except CertificateError as exc:
        print(exc)
        return 1
    from reklamacije.infrastructure.server_db.certificates import split_names

    print(f"Sertifikat servera je napravljen u {folder} za: {', '.join(split_names(args.ime))}\n\n"
          f"Otisak sertifikata firme (uporedite ga na računaru pri povezivanju):\n{fp}\n\n"
          "ca.key čuvajte kao ključ priloga (odvojeno, samo za vlasnika). Za novu adresu ili obnovu ponovite\n"
          "komandu – otisak ostaje isti, računari ne traže ništa.")
    return 0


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
    if before is not None and before != head_revision():  # obavezna kopija pre nadogradnje šeme
        if not os.environ.get("DNEVNIK_SERVER_KOPIJE", "").strip():
            print("Pre nadogradnje šeme mora se napraviti rezervna kopija – postavite DNEVNIK_SERVER_KOPIJE.")
            return 1
        from reklamacije.infrastructure.server_db import backup

        try:
            b = backup.create(_db_url(), _backup_folder())
        except backup.BackupError as exc:
            print(f"Šema NIJE nadograđena – rezervna kopija nije uspela: {exc}")
            return 1
        print(f"Rezervna kopija pre nadogradnje: {b.path}")
    upgrade(store.engine)
    print(f"Šema servera: {before or 'prazna baza'} → {head_revision()}")
    from reklamacije.core.services.settings import SettingsService

    if changed := SettingsService(store).apply_changed_rules():
        print(f"Rokovi su ponovo izračunati po novim pravilima – otvorenih reklamacija: {changed}")
    _state_holidays(store)
    password = os.environ.get(ENV_APP_PASSWORD)
    if password:
        from sqlalchemy import text

        with store.engine.begin() as conn:  # lozinka uloge aplikacije – nikad u migraciji/kodu
            quoted = conn.execute(text("SELECT quote_literal(:p)"), {"p": password}).scalar_one()
            conn.execute(text(f"ALTER ROLE dnevnik_app PASSWORD {quoted}"))
        print("Lozinka uloge dnevnik_app je postavljena.")
    store.dispose()
    return 0


def _state_holidays(store) -> None:  # noqa: ANN001
    """Praznici tekuće i sledeće godine – pri pokretanju i uz dnevni zadatak kopija (ADR-058)."""
    from reklamacije.core.services.settings import SettingsService

    if n := SettingsService(store).add_state_holidays(datetime.now().astimezone().date()):
        print(f"Dodati su neradni praznici po zakonu: {n}")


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


def _backup_folder():
    from pathlib import Path

    raw = os.environ.get("DNEVNIK_SERVER_KOPIJE", "").strip()
    if not raw:
        raise SystemExit("Postavite promenljivu okruženja DNEVNIK_SERVER_KOPIJE (folder rezervnih kopija).")
    return Path(raw)


def _unused_attachments(store) -> int:  # noqa: ANN001
    """Sadržaj priloga čije čuvanje nije uspelo (nijedan zapis ga ne koristi), stariji od sedam dana (ADR-068)."""
    from reklamacije.core.services.complaints import ComplaintService

    assert store.attachments is not None
    return store.attachments.delete_orphans(ComplaintService(store).referenced_blob_ids(), min_age=timedelta(days=7))


def cmd_backup(args: argparse.Namespace) -> int:
    from reklamacije.infrastructure.server_db import backup

    folder = _backup_folder()
    schedule = backup.load_schedule(folder)
    code, created = 0, False
    due = backup.next_due(folder, schedule) if args.auto else None
    if args.auto and due is not None and datetime.now(UTC) < due:  # zadatak se pokreće svaki dan
        print(f"Automatska kopija još nije na redu (na svakih {schedule.days} dana; sledeća posle "
              f"{due.astimezone():%d.%m.%Y %H:%M}).")
    else:
        try:
            b = backup.create(_db_url(), folder, automatic=args.auto, keep=schedule.keep)
        except backup.BackupError as exc:
            print(f"Rezervna kopija NIJE napravljena: {exc}")
            return 1
        created = True
        print(f"Rezervna kopija je napravljena i proverena: {b.path} ({_mb(b.size)}; u njoj su baza i samo novi "
              f"prilozi, stariji su u ranijim kopijama). Sve kopije: {_mb(backup.backups_size(folder))}.\n"
              "Na spoljni disk povremeno prenesite CEO folder kopija; ključ priloga čuvajte odvojeno od kopija.")
    if args.auto:
        from reklamacije.infrastructure.server_db.store import PostgresStore

        store = PostgresStore(_db_url(), rls=False)
        try:
            _state_holidays(store)
        except Exception as exc:  # noqa: BLE001 – kopija je važnija; pokušava se ponovo sutra
            print(f"Praznici nisu dodati: {type(exc).__name__}")
        try:
            if created and (n := _unused_attachments(store)):  # tek posle uspešne kopije
                print(f"Obrisano nekorišćenih fajlova priloga: {n}")
        except Exception as exc:  # noqa: BLE001
            print(f"Nekorišćeni prilozi nisu obrisani: {type(exc).__name__}")
        finally:
            store.dispose()
    if args.auto and backup.check_due(folder):  # jednom nedeljno – ceo niz kopija
        code = _report_check(backup.check_all(folder))
    return code


def _report_check(result) -> int:  # noqa: ANN001
    if result.ok:
        print(f"Provera kopija: svih {result.checked} kopija je ispravno i potpuno.")
        return 0
    print(f"PROVERA KOPIJA – PROBLEMI ({len(result.problems)}):")
    for p in result.problems:
        print(f"  {p}")
    print("Napravite novu ručnu kopiju (dnevnik-server kopija) i proverite disk; oštećenu kopiju ne vraćajte.")
    return 1


def cmd_check_backups() -> int:
    """Provera svih kopija u folderu (ADR-034): zbir, baza, prilozi iz ranijih kopija."""
    from reklamacije.infrastructure.server_db import backup

    folder = _backup_folder()
    if not backup.list_backups(folder):
        print(f"U folderu {folder} nema kopija.")
        return 1
    return _report_check(backup.check_all(folder))


def cmd_schedule(args: argparse.Namespace) -> int:
    """Raspored automatskih kopija (ADR-034): na koliko dana i koliko ih se čuva."""
    from reklamacije.infrastructure.server_db import backup

    folder = _backup_folder()
    current = backup.load_schedule(folder)
    if args.svakih_dana is None and args.cuvaj is None:
        print(f"Automatska kopija: na svakih {current.days} dana; čuva se {current.keep} automatskih kopija "
              f"(ručne se ne brišu same).")
        return 0
    try:
        s = backup.save_schedule(folder, args.svakih_dana or current.days, args.cuvaj or current.keep)
    except backup.BackupError as exc:
        print(exc)
        return 1
    print(f"Sačuvano: automatska kopija na svakih {s.days} dana; čuva se {s.keep} automatskih kopija "
          f"(pokriva oko {s.days * s.keep} dana unazad). Višak starih kopija se briše pri sledećoj kopiji.")
    return 0


def _mb(n: int) -> str:
    return f"{n / 1048576:,.1f} MB".replace(",", " ")


def cmd_usage() -> int:
    """Zauzeće prostora: baza, prilozi u bazi, rezervne kopije, slobodan prostor (ADR-033)."""
    import shutil

    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url

    from reklamacije.infrastructure.server_db import backup

    u = make_url(_db_url())
    if u.drivername == "postgresql":
        u = u.set(drivername="postgresql+psycopg")
    engine = create_engine(u)
    try:
        with engine.connect() as c:
            db = int(c.execute(text("SELECT pg_database_size(current_database())")).scalar() or 0)
            has = c.execute(text("SELECT to_regclass('blob_chunks')")).scalar() is not None
            blobs = int(c.execute(text("SELECT pg_total_relation_size('blob_chunks')")).scalar() or 0) if has else 0
            n = int(c.execute(text("SELECT count(*) FROM complaints")).scalar() or 0)
            since = "now() - interval '90 days'"
            recent = int(c.execute(text(f"SELECT count(*) FROM complaints WHERE created_at >= {since}")).scalar() or 0)
            first = c.execute(text("SELECT min(created_at) FROM complaints")).scalar()
            new_files = int(c.execute(text(f"SELECT coalesce(sum(size), 0) FROM blobs WHERE created_at >= {since}"))
                            .scalar() or 0) if has else 0
    finally:
        engine.dispose()
    folder = _backup_folder()
    copies = backup.list_backups(folder)
    schedule = backup.load_schedule(folder)
    print(f"Baza servera: {_mb(db)} (od toga prilozi {_mb(blobs)}; reklamacija: {n})")
    print(f"Rezervne kopije: {len(copies)} kopija, ukupno {_mb(backup.backups_size(folder))} ({folder}); "
          f"raspored: na svakih {schedule.days} dana, čuva se {schedule.keep}")
    last = backup.last_check(folder)
    if last is None:
        print("Poslednja provera svih kopija: još nije rađena (dnevnik-server proveri-kopije)")
    else:
        state = "sve ispravno" if last.ok else f"PROBLEMI: {len(last.problems)} (dnevnik-server proveri-kopije)"
        print(f"Poslednja provera svih kopija: {last.when.astimezone():%d.%m.%Y %H:%M} – {last.checked} kopija, {state}")
    if folder.exists():
        free = shutil.disk_usage(folder)
        print(f"Disk sa kopijama: slobodno {_mb(free.free)} od {_mb(free.total)}")
        print("Procena do punog diska: " + _estimate(free.free, db - blobs, blobs, n, recent, first, new_files,
                                                         keep=schedule.keep, days=schedule.days))
    return 0


def _estimate(free: int, data: int, blobs: int, total: int, recent: int, first, new_files: int,  # noqa: ANN001
              keep: int, days: int = 1) -> str:
    """Rast: baza + prilozi jednom u bazi i jednom u kopijama + ``keep`` kopija baze (pretpostavka:
    baza i kopije na istom disku). ``days`` se ne koristi u rastu – broj kopija je ograničen."""
    del days
    from datetime import UTC, datetime

    from reklamacije.infrastructure.diagnostics import daily_growth, days_until_full, fmt_time_left

    if first is None:
        return fmt_time_left(None)
    first = first if first.tzinfo else first.replace(tzinfo=UTC)
    days = (datetime.now(UTC) - first).total_seconds() / 86400
    base = daily_growth(recent_items=recent, total_items=total, data_bytes=data, recent_file_bytes=0,
                        history_days=days, copies_factor=keep)
    files = daily_growth(recent_items=0, total_items=max(total, 1), data_bytes=0, recent_file_bytes=new_files,
                         history_days=days, copies_factor=1)
    per_day = None if base is None or files is None else base + files
    if per_day is None:
        return fmt_time_left(None)
    return f"{fmt_time_left(days_until_full(free, per_day))} (rast oko {_mb(int(per_day * 30.4))} mesečno)"


def cmd_restore(args: argparse.Namespace) -> int:
    from pathlib import Path

    from reklamacije.infrastructure.server_db import backup

    path = Path(args.fajl)
    try:
        backup.verify(path)
    except backup.BackupError as exc:
        print(exc)
        return 1
    print("Vraćanje ZAMENJUJE sve trenutne podatke na serveru podacima iz kopije.\n"
          "Server mora biti zaustavljen. Pre vraćanja se pravi kopija trenutnog stanja.")
    if input("Za potvrdu upišite VRATI: ").strip() != "VRATI":
        print("Vraćanje je otkazano.")
        return 1
    try:
        safety = backup.create(_db_url(), _backup_folder())
        print(f"Kopija trenutnog stanja: {safety.path}")
        backup.restore(_db_url(), path)
    except backup.BackupError as exc:
        print(f"Vraćanje NIJE urađeno (podaci su ostali kao pre): {exc}")
        return 1
    print("Podaci su vraćeni iz kopije. Pokrenite server ponovo.")
    return 0


def cmd_update(args: argparse.Namespace) -> int:
    """Provera i preuzimanje nove verzije servera (ADR-037); zamenu radi nadogradi.sh na računaru."""
    from pathlib import Path

    from reklamacije import __version__
    from reklamacije.infrastructure import server_update
    from reklamacije.infrastructure.update import UpdateError

    try:
        offer = server_update.prepare(Path(args.preuzmi)) if args.preuzmi else server_update.check()
    except UpdateError as exc:
        print(f"Nadogradnja NIJE moguća: {exc}")
        return 1
    if offer is None:
        print(f"Server je na najnovijoj verziji ({__version__}).")
        return server_update.NO_UPDATE
    print(f"Novija verzija servera: {offer.version} (sada {__version__}; izdanje {offer.published}).")
    if offer.notes:
        print(offer.notes)
    if args.preuzmi:
        print(f"Paket je preuzet, proveren (veličina i SHA-256) i raspakovan: {args.preuzmi}")
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    from pathlib import Path

    import uvicorn

    from reklamacije.apps.server.app import create_app, owner_networks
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
    if not (args.sertifikat or args.kljuc) and os.environ.get(ENV_CERTS):
        folder = _cert_folder()
        if (folder / "server.crt").exists() and (folder / "server.key").exists():
            args.sertifikat, args.kljuc = str(folder / "server.crt"), str(folder / "server.key")
    tls = bool(args.sertifikat and args.kljuc)
    if not tls and args.adresa not in ("127.0.0.1", "localhost", "::1"):
        print("Bez HTTPS sertifikata (--sertifikat, --kljuc) server sme da sluša samo na ovom računaru.")
        return 1
    # izvoz firme pri prelasku (lični podaci) – u folderu podataka servera, ne u sistemskom privremenom
    backups = os.environ.get("DNEVNIK_SERVER_KOPIJE", "").strip()
    upload_dir = Path(backups).parent / "prelazak" if backups else None
    video_dir = Path(backups).parent / "snimci" if backups else None
    try:
        owner_from = owner_networks(os.environ.get(ENV_OWNER_FROM, ""))
    except ValueError as exc:
        print(f"{exc} (promenljiva {ENV_OWNER_FROM}; npr. 192.168.1.10, 10.0.0.0/24)")
        return 1
    try:
        from reklamacije.infrastructure.server_db import backup, certificates

        pem = Path(args.sertifikat).read_bytes() if tls else b""

        def warning() -> str:
            return " ".join(filter(None, (certificates.warning(pem),
                                          backup.warning(Path(backups)) if backups else "")))

        app = create_app(system, data, upload_dir=upload_dir, video_dir=video_dir, owner_from=owner_from,
                         make_backup=(lambda: backup.create(url, Path(backups)).path.name) if backups else None,
                         backup_warning=warning)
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
    c = sub.add_parser("sertifikat", help="HTTPS sertifikat servera (sertifikaciono telo firme)")
    c.add_argument("--ime", action="append", help="adresa servera (ime računara ili IP); može više puta")
    c.add_argument("--firma", help="naziv u sertifikatu (npr. naziv firme ili platforme)")
    c.add_argument("--otisak", action="store_true", help="samo ispisuje otisak postojećeg sertifikata firme")
    k = sub.add_parser("kopija", help="rezervna kopija baze servera")
    k.add_argument("--auto", action="store_true",
                   help="automatska kopija po rasporedu (podesi-kopije; podrazumevano svaki dan, čuva se 14)")
    sub.add_parser("zauzece", help="zauzeće prostora: baza, prilozi, rezervne kopije, slobodan disk")
    sub.add_parser("proveri-kopije", help="provera svih rezervnih kopija (zbir, baza, prilozi)")
    r = sub.add_parser("podesi-kopije", help="raspored automatskih kopija (bez opcija – prikazuje trenutni)")
    r.add_argument("--svakih-dana", type=int, help="automatska kopija na svakih N dana (1–90)")
    r.add_argument("--cuvaj", type=int, help="koliko automatskih kopija se čuva (1–365)")
    n = sub.add_parser("nadogradnja", help="proverava novu verziju servera na GitHub izdanjima (ADR-037)")
    n.add_argument("--preuzmi", metavar="FOLDER", help="preuzima i raspakuje paket (koristi ga nadogradi.sh)")
    v = sub.add_parser("vrati", help="vraća bazu iz rezervne kopije (zamenjuje trenutne podatke)")
    v.add_argument("fajl")
    s = sub.add_parser("pokreni", help="pokreće server")
    s.add_argument("--adresa", default=None)
    s.add_argument("--port", type=int, default=None)
    s.add_argument("--sertifikat")
    s.add_argument("--kljuc")
    p.add_argument("--podesavanja", help=f"fajl podešavanja (podrazumevano {SETTINGS_FILE} pored programa)")
    p.add_argument("--log", help="izlaz programa se dopisuje u ovaj fajl (npr. iz Planera zadataka)")
    args = p.parse_args(argv)
    if args.log:
        _log_to(args.log)
    load_settings(args.podesavanja)
    if args.komanda == "pokreni":
        args.adresa = args.adresa or os.environ.get(ENV_HOST, "127.0.0.1")
        args.port = args.port or int(os.environ.get(ENV_PORT, "8443"))
    if args.komanda == "sertifikat":
        if not args.otisak and not args.ime:
            p.error("navedite bar jedno --ime (adresu servera)")
        return cmd_certificate(args)
    if args.komanda == "kopija":
        return cmd_backup(args)
    if args.komanda == "nadogradnja":
        return cmd_update(args)
    if args.komanda == "vrati":
        return cmd_restore(args)
    if args.komanda == "zauzece":
        return cmd_usage()
    if args.komanda == "proveri-kopije":
        return cmd_check_backups()
    if args.komanda == "podesi-kopije":
        return cmd_schedule(args)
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
