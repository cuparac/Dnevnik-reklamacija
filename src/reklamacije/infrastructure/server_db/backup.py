"""Rezervne kopije baze servera (ADR-030, ADR-034): ``pg_dump`` / ``pg_restore`` / ``psql`` (alati PostgreSQL-a).

* **jedna kopija = jedan fajl** ``dnevnik-{auto|rucno}-DATUM-VREME.kopija`` (ZIP bez sažimanja):
  ``baza.dump`` (``pg_dump -Fc`` bez sadržaja priloga – tabela ``blob_chunks``), ``opis.json`` (spisak
  svih priloga koje ta kopija koristi, sa SHA-256 i veličinom) i ``prilozi/<id>`` – **samo prilozi
  kojih nema ni u jednoj ranijoj kopiji** u folderu (blokovi kakvi su u bazi: šifrovani, bez ključa
  priloga nečitljivi). Prilog se tako čuva jednom;
* vraćanje koristi izabranu kopiju i ranije kopije iz istog foldera (u njima su stariji prilozi);
* pri brisanju kopije prilozi koji su još potrebni prebacuju se u najstariju preostalu kopiju
  (spajanje) – tek posle uspešnog upisa stara kopija se briše;
* fajl se pravi pod privremenim imenom, proverava i tek onda dobija pravo ime; uz njega je SHA-256;
* raspored automatskih kopija (na koliko dana, koliko se čuva) – ``raspored.json`` u folderu kopija;
  ručne kopije se ne brišu same;
* kopija iz starije verzije (``.dump``, sa prilozima u fajlu) vraća se kao i ranije;
* lozinka baze ide alatima kroz promenljivu okruženja, ne kroz komandnu liniju (spisak procesa).
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import struct
import subprocess
import uuid
import zipfile
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from itertools import chain
from pathlib import Path
from typing import IO, Any

from sqlalchemy.engine import make_url

ENV_PG_BIN = "DNEVNIK_SERVER_PG_BIN"
AUTO_KEEP = 14            # podrazumevani broj automatskih kopija
AUTO_DAYS = 1             # podrazumevano: kopija svaki dan
SUFFIX = ".kopija"
OLD_SUFFIX = ".dump"      # kopije pre ADR-034 (prilozi u fajlu baze)
DUMP_ENTRY = "baza.dump"
INDEX_ENTRY = "opis.json"
BLOB_PREFIX = "prilozi/"
SCHEDULE_FILE = "raspored.json"
CHECK_FILE = "provera.json"
CHECK_EVERY = timedelta(days=7)  # automatska provera svih kopija
FORMAT = 2
_MAGIC = b"DNEVNIK-PRILOG-1\n"
DUE_MARGIN = timedelta(hours=2)  # dnevni zadatak ne kasni sat-dva – kopija je tada ipak na redu
LATE_AFTER = timedelta(days=1)  # koliko kopija sme da kasni pre upozorenja administratoru


class BackupError(Exception):
    pass


@dataclass(frozen=True)
class ServerBackup:
    path: Path
    created: datetime
    automatic: bool
    size: int


@dataclass(frozen=True)
class Schedule:
    days: int = AUTO_DAYS   # automatska kopija na svakih N dana
    keep: int = AUTO_KEEP   # koliko automatskih kopija se čuva


# ---------------------------------------------------------------------- alati PostgreSQL-a
def _tool(name: str) -> str:
    folder = os.environ.get(ENV_PG_BIN, "").strip()
    exe = name + (".exe" if os.name == "nt" else "")
    if folder:
        path = Path(folder) / exe
        if path.exists():
            return str(path)
        raise BackupError(f"{exe} nije pronađen u {folder} ({ENV_PG_BIN}).")
    found = shutil.which(name)
    if not found:
        raise BackupError(f"{name} nije pronađen – postavite {ENV_PG_BIN} na folder bin PostgreSQL-a.")
    return found


def _libpq(url: str) -> tuple[str, dict[str, str]]:
    """Adresa baze za alate PostgreSQL-a (bez lozinke) i okruženje sa lozinkom."""
    u = make_url(url)
    env = dict(os.environ)
    if u.password:
        env["PGPASSWORD"] = str(u.password)
    plain = u.set(drivername="postgresql", password=None)
    return plain.render_as_string(hide_password=False), env


def _run(args: list[str], env: dict[str, str]) -> str:
    try:
        r = subprocess.run(args, env=env, capture_output=True, text=True, timeout=6 * 3600, check=False)
    except OSError as exc:
        raise BackupError(f"Alat {Path(args[0]).name} nije moguće pokrenuti.") from exc
    if r.returncode != 0:
        # poruka alata može sadržati imena tabela, ne i podatke; lozinka nije u komandnoj liniji
        raise BackupError(f"{Path(args[0]).name} nije uspeo (kod {r.returncode}):\n{r.stderr.strip()[-2000:]}")
    return r.stdout


def _engine(url: str):  # noqa: ANN202
    from sqlalchemy import create_engine

    u = make_url(url)
    if u.drivername == "postgresql":
        u = u.set(drivername="postgresql+psycopg")
    return create_engine(u)


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def _sha_file(path: Path) -> Path:
    return path.with_name(path.name + ".sha256")


def _write_sha(path: Path) -> None:
    _sha_file(path).write_text(f"{_sha(path)}  {path.name}\n", encoding="ascii")


def _check_sha(path: Path, sums: dict[Path, str] | None = None) -> None:
    """``sums`` – već izračunati zbirovi, kada se proverava više kopija odjednom."""
    sf = _sha_file(path)
    if not sf.exists():
        return
    sums = {} if sums is None else sums
    if path not in sums:
        sums[path] = _sha(path)
    if sf.read_text(encoding="ascii").split()[0] != sums[path]:
        raise BackupError(f"Kopija je izmenjena ili oštećena (kontrolni zbir se ne poklapa): {path.name}")


def _fsync_replace(tmp: Path, final: Path) -> None:
    # „r+b“: na Windows-u fsync (_commit) traži ručku sa pravom upisa – sa „rb“ javlja „Bad file descriptor“
    with tmp.open("r+b") as f:
        os.fsync(f.fileno())
    os.chmod(tmp, 0o600)
    tmp.replace(final)


# ---------------------------------------------------------------------- spisak kopija i raspored
def list_backups(folder: Path) -> list[ServerBackup]:
    """Kopije od najnovije (nove ``.kopija`` i stare ``.dump``)."""
    out = []
    files = [*folder.glob(f"dnevnik-*{SUFFIX}"), *folder.glob(f"dnevnik-*{OLD_SUFFIX}")] if folder.is_dir() else []
    for p in files:
        parts = p.stem.split("-")
        try:
            created = datetime.strptime(f"{parts[2]}{parts[3]}", "%Y%m%d%H%M%S").astimezone(UTC)
        except (IndexError, ValueError):
            continue
        out.append(ServerBackup(p, created, parts[1] == "auto", p.stat().st_size))
    return sorted(out, key=lambda b: b.created, reverse=True)


def load_schedule(folder: Path) -> Schedule:
    try:
        data = json.loads((folder / SCHEDULE_FILE).read_text(encoding="utf-8"))
        return Schedule(days=int(data["svakih_dana"]), keep=int(data["cuvaj"]))
    except (OSError, ValueError, KeyError, TypeError):
        return Schedule()


def save_schedule(folder: Path, days: int, keep: int) -> Schedule:
    if not 1 <= days <= 90:
        raise BackupError("Učestalost: od 1 do 90 dana.")
    if not 1 <= keep <= 365:
        raise BackupError("Broj automatskih kopija: od 1 do 365.")
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    (folder / SCHEDULE_FILE).write_text(json.dumps({"svakih_dana": days, "cuvaj": keep}), encoding="utf-8")
    return Schedule(days, keep)


def next_due(folder: Path, schedule: Schedule) -> datetime | None:
    """Kada je sledeća automatska kopija na redu; ``None`` – odmah (još nema automatske)."""
    autos = [b for b in list_backups(folder) if b.automatic]
    if not autos:
        return None
    return autos[0].created + timedelta(days=schedule.days) - DUE_MARGIN


def backups_size(folder: Path) -> int:
    """Kopije (fajlovi) i stari folder priloga iz ADR-033, ako postoji."""
    total = sum(b.size for b in list_backups(folder))
    old = folder / "prilozi"
    if old.is_dir():
        total += sum(f.stat().st_size for f in old.rglob("*") if f.is_file())
    return total


# ---------------------------------------------------------------------- sadržaj kopije
def _index(path: Path) -> dict[str, Any]:
    try:
        with zipfile.ZipFile(path) as z:
            data = json.loads(z.read(INDEX_ENTRY))
    except (OSError, KeyError, ValueError, zipfile.BadZipFile) as exc:
        raise BackupError(f"Kopija nije ispravna (opis): {path.name}") from exc
    if data.get("format") != FORMAT:
        raise BackupError(f"Format kopije nije podržan: {path.name}")
    try:
        data["prilozi"] = {str(uuid.UUID(k)): dict(v) for k, v in data["prilozi"].items()}
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise BackupError(f"Kopija nije ispravna (spisak priloga): {path.name}") from exc
    return data


def _held(path: Path) -> set[str]:
    """Prilozi čiji je sadržaj u ovom fajlu."""
    try:
        with zipfile.ZipFile(path) as z:
            return {n.removeprefix(BLOB_PREFIX) for n in z.namelist() if n.startswith(BLOB_PREFIX)}
    except (OSError, zipfile.BadZipFile) as exc:
        raise BackupError(f"Kopija nije ispravna: {path.name}") from exc


def _new_backups(folder: Path) -> list[ServerBackup]:
    return [b for b in list_backups(folder) if b.path.suffix == SUFFIX]


def _holders(folder: Path) -> dict[str, Path]:
    """Prilog → fajl kopije u kojem je njegov sadržaj (najstariji, ako ga ima više)."""
    out: dict[str, Path] = {}
    for b in reversed(_new_backups(folder)):  # od najstarije
        for blob_id in _held(b.path):
            out.setdefault(blob_id, b.path)
    return out


# Prilog se piše i čita blok po blok (1 MB): snimak od više stotina MB ne sme ceo u memoriju servera (ADR-061).
def _pack(chunks: Iterable[tuple[int, bytes]], out: IO[bytes]) -> dict[str, Any]:
    digest, size = hashlib.sha256(), 0
    blocks = chain.from_iterable((struct.pack(">II", i, len(data)), data) for i, data in chunks)
    for part in chain([_MAGIC], blocks):
        out.write(part)
        digest.update(part)
        size += len(part)
    return {"sha256": digest.hexdigest(), "size": size}


def _unpack(src: IO[bytes], digest: Any) -> Iterator[tuple[int, bytes]]:
    """Blokovi priloga; u ``digest`` ulazi sve pročitano, a proverava ga pozivalac posle poslednjeg bloka."""
    def read(n: int) -> bytes:
        data = src.read(n)
        digest.update(data)
        return data

    if read(len(_MAGIC)) != _MAGIC:
        raise BackupError("Prilog u kopiji nije ispravan.")
    while head := read(8):
        index, size = struct.unpack(">II", head)
        data = read(size)
        if len(data) != size:
            raise BackupError("Prilog u kopiji nije ispravan.")
        yield index, data


# ---------------------------------------------------------------------- pravljenje
def create(url: str, folder: Path, *, automatic: bool = False, now: datetime | None = None,
           keep: int | None = None) -> ServerBackup:
    """Nova kopija: baza + prilozi kojih nema u ranijim kopijama. Automatska briše najstarije preko ``keep``."""
    from sqlalchemy import text

    now = now or datetime.now(UTC)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    kind = "auto" if automatic else "rucno"
    final = folder / f"dnevnik-{kind}-{now.astimezone():%Y%m%d-%H%M%S}{SUFFIX}"
    tmp = final.with_name(final.name + ".u-izradi")
    dump = final.with_name(final.name + ".baza-u-izradi")
    target, env = _libpq(url)
    try:
        _run([_tool("pg_dump"), "--format=custom", "--no-owner", "--exclude-table-data=blob_chunks",
              "--file", str(dump), "--dbname", target], env)
        known: dict[str, dict[str, Any]] = {}
        for b in reversed(_new_backups(folder)):
            known.update(_index(b.path)["prilozi"])
        held = set(_holders(folder))
        listed: dict[str, dict[str, Any]] = {}
        engine = _engine(url)
        try:
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_STORED, allowZip64=True) as z, engine.connect() as c:
                z.write(dump, DUMP_ENTRY)
                # posle snimka baze: spisak obuhvata i priloge nastale u međuvremenu (pri vraćanju se
                # upisuju samo oni koje vraćena baza navodi)
                if c.execute(text("SELECT to_regclass('blob_chunks')")).scalar() is not None:
                    for (blob_id,) in c.execute(text("SELECT id FROM blobs ORDER BY id")).all():
                        bid = str(blob_id)
                        if bid in held and bid in known:
                            listed[bid] = known[bid]
                            continue
                        numbers = c.scalars(text("SELECT chunk_index FROM blob_chunks WHERE blob_id = :i "
                                                 "ORDER BY chunk_index"), {"i": bid}).all()
                        one = text("SELECT data FROM blob_chunks WHERE blob_id = :i AND chunk_index = :n")
                        with z.open(BLOB_PREFIX + bid, "w", force_zip64=True) as out:
                            listed[bid] = _pack(((int(n), bytes(c.scalar(one, {"i": bid, "n": n}) or b"")) for n in numbers), out)
                z.writestr(INDEX_ENTRY, json.dumps({"format": FORMAT, "napravljena": now.isoformat(),
                                                    "baza": {"sha256": _sha(dump)}, "prilozi": listed},
                                                   sort_keys=True))
        finally:
            engine.dispose()
        _fsync_replace(tmp, final)
        _write_sha(final)
        verify(final, deep=False)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    finally:
        dump.unlink(missing_ok=True)
    if automatic:
        prune(folder, keep if keep is not None else load_schedule(folder).keep)
    return ServerBackup(final, now, automatic, final.stat().st_size)


# ---------------------------------------------------------------------- provera
def _extract_dump(path: Path) -> Path:
    out = path.with_name(path.name + ".baza-provera")
    try:
        with zipfile.ZipFile(path) as z, z.open(DUMP_ENTRY) as src, out.open("wb") as dst:
            shutil.copyfileobj(src, dst, 1024 * 1024)
    except (OSError, KeyError, zipfile.BadZipFile) as exc:
        out.unlink(missing_ok=True)
        raise BackupError(f"Kopija nije ispravna (baza): {path.name}") from exc
    os.chmod(out, 0o600)
    return out


def _list_dump(dump: Path) -> None:
    listing = _run([_tool("pg_restore"), "--list", str(dump)], dict(os.environ))
    if "TABLE DATA" not in listing or "complaints" not in listing:
        raise BackupError("Kopija ne sadrži očekivane podatke.")


def verify(path: Path, *, deep: bool = True, sums: dict[Path, str] | None = None) -> None:
    """Kontrolni zbir, čitljivost baze (izlista se bez vraćanja) i da su svi prilozi kopije dostupni.

    ``deep`` – i kontrolni zbirovi ranijih kopija koje sadrže njene priloge (pre vraćanja)."""
    if not path.is_file() or path.stat().st_size == 0:
        raise BackupError(f"Kopija ne postoji ili je prazna: {path}")
    _check_sha(path, sums)
    if path.suffix == OLD_SUFFIX:
        _list_dump(path)
        return
    index = _index(path)
    dump = _extract_dump(path)
    try:
        if _sha(dump) != index["baza"]["sha256"]:
            raise BackupError("Baza u kopiji je oštećena (kontrolni zbir).")
        _list_dump(dump)
    finally:
        dump.unlink(missing_ok=True)
    holders = _holders(path.parent)
    missing = [b for b in index["prilozi"] if b not in holders]
    if missing:
        raise BackupError(f"Nedostaje {len(missing)} priloga ove kopije – ranije kopije moraju biti u istom "
                          f"folderu ({path.parent}); na spoljni disk prenosite ceo folder kopija.")
    if deep:
        for f in {holders[b] for b in index["prilozi"]}:
            _check_sha(f, sums)


# ---------------------------------------------------------------------- vraćanje
def restore(url: str, path: Path) -> None:
    """Zamenjuje sadržaj baze kopijom (baza u jednoj transakciji, zatim prilozi u jednoj transakciji).

    Uloga ``dnevnik_app`` mora postojati (``dnevnik-server migriraj`` na novom serveru je pravi)."""
    verify(path)
    seq = _sync_position(url)
    if path.suffix == OLD_SUFFIX:
        _replace_database(url, path)
        _new_copies(url, seq)
        return
    index = _index(path)
    dump = _extract_dump(path)
    try:
        _replace_database(url, dump)
    finally:
        dump.unlink(missing_ok=True)
    _new_copies(url, seq)
    try:
        _import_blobs(url, path, index["prilozi"])
    except (BackupError, OSError, KeyError, struct.error, zipfile.BadZipFile) as exc:
        raise BackupError(f"Baza je vraćena, ali sadržaj priloga nije ({exc}). Ponovite vraćanje iste "
                          "kopije ili vratite kopiju stanja pre vraćanja.") from exc


def _replace_database(url: str, dump: Path) -> None:
    """Prazni celu bazu i upisuje kopiju, u jednoj transakciji. ``pg_restore --clean`` briše samo ono što postoji u kopiji,
    pa bi tabele iz novije šeme ostale i kasnija nadogradnja ne bi uspela (ADR-085)."""
    target, env = _libpq(url)
    sql = dump.with_name(dump.name + ".sql.baza-provera")
    try:
        sql.touch(mode=0o600)
        _run([_tool("pg_restore"), "--no-owner", "--file", str(sql), str(dump)], env)
        _run([_tool("psql"), "--quiet", "--no-psqlrc", "--single-transaction", "--set", "ON_ERROR_STOP=1", "--dbname", target,
              "--command", "DROP SCHEMA public CASCADE; CREATE SCHEMA public; GRANT USAGE ON SCHEMA public TO PUBLIC",
              "--file", str(sql)], env)
    finally:
        sql.unlink(missing_ok=True)


def _sync_position(url: str) -> int:
    """Poslednji dodeljen broj izmene pre vraćanja (0 – prazna baza)."""
    from sqlalchemy import text

    engine = _engine(url)
    try:
        with engine.connect() as c:
            if c.execute(text("SELECT to_regclass('sync_changes')")).scalar() is None:
                return 0
            return int(c.execute(text("SELECT pg_sequence_last_value(pg_get_serial_sequence('sync_changes', 'seq')::regclass)"))
                       .scalar() or 0)
    finally:
        engine.dispose()


def _new_copies(url: str, seq: int) -> None:
    """Računari su možda dalje od vraćene baze (ADR-058): bez ovoga ne bi dobili izmene posle vraćanja. Program od izmene
    21 po novoj oznaci pravi kopiju iznova, a brojevi izmena se nastavljaju, da ih ni stariji program ne preskoči."""
    from sqlalchemy import text

    from reklamacije.infrastructure.server_db.trial_reset import mark_new_copy

    engine = _engine(url)
    try:
        with engine.begin() as c:
            if c.execute(text("SELECT to_regclass('sync_changes')")).scalar() is None:
                return
            c.execute(text("SELECT setval(pg_get_serial_sequence('sync_changes', 'seq')::regclass, "
                           "greatest(:n, (SELECT coalesce(max(seq), 0) FROM sync_changes), 1))"), {"n": seq})
            for (tenant_id,) in c.execute(text("SELECT id FROM tenants")).all():
                mark_new_copy(c, tenant_id, "vracena")
    finally:
        engine.dispose()


def _import_blobs(url: str, path: Path, listed: dict[str, dict[str, Any]]) -> int:
    from sqlalchemy import text

    holders = _holders(path.parent)
    opened: dict[Path, zipfile.ZipFile] = {}
    engine = _engine(url)
    n = 0
    try:
        with engine.begin() as c:
            for (blob_id,) in c.execute(text("SELECT id FROM blobs")).all():
                bid = str(blob_id)
                if bid not in listed or bid not in holders:
                    raise BackupError(f"kopija ne sadrži prilog {bid}")
                holder = holders[bid]
                if holder not in opened:
                    opened[holder] = zipfile.ZipFile(holder)
                digest = hashlib.sha256()
                with opened[holder].open(BLOB_PREFIX + bid) as src:
                    for i, d in _unpack(src, digest):
                        c.execute(text("INSERT INTO blob_chunks (blob_id, chunk_index, data) VALUES (:b, :i, :d)"),
                                  {"b": bid, "i": i, "d": d})
                if digest.hexdigest() != listed[bid]["sha256"]:  # cela transakcija se poništava
                    raise BackupError(f"prilog {bid} je oštećen (kontrolni zbir)")
                n += 1
    finally:
        for z in opened.values():
            z.close()
        engine.dispose()
    return n


# ---------------------------------------------------------------------- provera svih kopija
@dataclass(frozen=True)
class CheckResult:
    when: datetime
    checked: int
    problems: list[str]

    @property
    def ok(self) -> bool:
        return not self.problems


def check_all(folder: Path, now: datetime | None = None) -> CheckResult:
    """Proverava svaku kopiju u folderu (zbir, baza, prilozi u ranijim kopijama) i pamti ishod.

    Od ADR-034 vraćanje zavisi i od ranijih kopija, pa se povremeno proverava ceo niz, ne samo nova kopija."""
    problems: list[str] = []
    copies = list_backups(folder)
    sums: dict[Path, str] = {}  # raniji fajlovi sadrže priloge više kopija – svaki se čita jednom
    for b in copies:
        try:
            verify(b.path, deep=True, sums=sums)
        except BackupError as exc:
            problems.append(f"{b.path.name}: {exc}")
    patterns = ("*.u-izradi", "*.spajanje", "*.baza-provera")
    leftovers = sorted({p.name for pat in patterns for p in folder.glob(pat)}) if folder.is_dir() else []
    problems += [f"{n}: nedovršen fajl (prekinuta kopija ili spajanje) – može se obrisati" for n in leftovers]
    result = CheckResult(now or datetime.now(UTC), len(copies), problems)
    if folder.is_dir():
        (folder / CHECK_FILE).write_text(json.dumps({"vreme": result.when.isoformat(), "kopija": result.checked,
                                                     "greske": problems}, ensure_ascii=False), encoding="utf-8")
    return result


def last_check(folder: Path) -> CheckResult | None:
    try:
        data = json.loads((folder / CHECK_FILE).read_text(encoding="utf-8"))
        return CheckResult(datetime.fromisoformat(data["vreme"]), int(data["kopija"]), list(data["greske"]))
    except (OSError, ValueError, KeyError, TypeError):
        return None


def warning(folder: Path, now: datetime | None = None) -> str:
    """Upozorenje administratoru (ADR-068): kopija kasni ili je provera našla grešku; prazno – sve je u redu."""
    now = now or datetime.now(UTC)
    copies, last = list_backups(folder), last_check(folder)
    if not copies:
        return "Server nema nijednu rezervnu kopiju. Proverite rezervne kopije na serveru."
    if now - copies[0].created > timedelta(days=load_schedule(folder).days) + LATE_AFTER:
        return (f"Poslednja rezervna kopija na serveru je od {copies[0].created.astimezone():%d.%m.%Y %H:%M}. "
                "Nova nije napravljena na vreme. Proverite server.")
    if last is not None and not last.ok:
        return "Provera rezervnih kopija na serveru je našla grešku. Na serveru pokrenite proveru kopija (proveri-kopije)."
    return ""


def check_due(folder: Path, now: datetime | None = None) -> bool:
    """Jednom nedeljno; dok poslednja provera ima problema – svaki put (dnevni zadatak ga ponavlja)."""
    last = last_check(folder)
    return last is None or not last.ok or (now or datetime.now(UTC)) >= last.when + CHECK_EVERY - DUE_MARGIN


# ---------------------------------------------------------------------- brisanje starih (sa spajanjem)
def prune(folder: Path, keep: int = AUTO_KEEP) -> int:
    """Briše najstarije automatske kopije preko ``keep``; ručne kopije se ne brišu. Prilozi brisane
    kopije koji su još potrebni prelaze u najstariju preostalu kopiju."""
    autos = [b for b in list_backups(folder) if b.automatic]
    old = sorted(autos[max(1, keep):], key=lambda x: x.created)  # od najstarije
    for b in old:
        remove(b.path)
    return len(old)


def remove(path: Path) -> None:
    """Briše jednu kopiju; njene priloge koje druge kopije koriste prvo prebacuje (spajanje)."""
    if path.suffix == SUFFIX:
        others = [b for b in _new_backups(path.parent) if b.path != path]
        needed: set[str] = set()
        elsewhere: set[str] = set()
        for o in others:
            needed.update(_index(o.path)["prilozi"])
            elsewhere.update(_held(o.path))
        move = sorted((_held(path) & needed) - elsewhere)
        if move:
            oldest = min(others, key=lambda b: b.created).path
            _merge_into(oldest, path, move)
    path.unlink(missing_ok=True)
    _sha_file(path).unlink(missing_ok=True)


def _merge_into(target: Path, source: Path, blob_ids: list[str]) -> None:
    """Novi fajl = ``target`` + prilozi iz ``source``; zamenjuje ``target`` tek kad je ceo upisan."""
    _check_sha(target)
    tmp = target.with_name(target.name + ".spajanje")
    try:
        with zipfile.ZipFile(target) as old, zipfile.ZipFile(source) as src, \
                zipfile.ZipFile(tmp, "w", zipfile.ZIP_STORED, allowZip64=True) as new:
            for info in old.infolist():
                with old.open(info) as r, new.open(info.filename, "w", force_zip64=True) as w:
                    shutil.copyfileobj(r, w, 1024 * 1024)
            for bid in blob_ids:
                with src.open(BLOB_PREFIX + bid) as r, new.open(BLOB_PREFIX + bid, "w", force_zip64=True) as w:
                    shutil.copyfileobj(r, w, 1024 * 1024)
        _fsync_replace(tmp, target)
        _write_sha(target)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
