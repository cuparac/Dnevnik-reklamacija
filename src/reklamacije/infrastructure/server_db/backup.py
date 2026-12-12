"""Rezervne kopije baze servera (ADR-030): ``pg_dump`` / ``pg_restore`` (alati PostgreSQL-a).

* kopija baze je jedan fajl (``-Fc``) sa svim podacima firmi, ali **bez sadržaja priloga** (tabela
  ``blob_chunks``). Prilozi se ne menjaju, pa se čuvaju jednom (ADR-033): folder ``prilozi`` pored kopija,
  po jedan fajl za prilog (blokovi kakvi su u bazi – šifrovani, bez ključa priloga nečitljivi); kopija
  dobija spisak svojih priloga (``….prilozi.json``) sa kontrolnim zbirovima. Svaka nova kopija upisuje
  samo priloge kojih u folderu još nema; prilog se briše tek kada ga nijedna kopija više ne navodi;
* kopija iz starije verzije (sa prilozima u fajlu, bez spiska) vraća se kao i ranije;
* fajl se pravi pod privremenim imenom, proverava (``pg_restore --list``) i tek onda dobija pravo ime;
  uz njega se upisuje SHA-256 (provera pre vraćanja);
* dnevne (automatske) kopije: čuva se poslednjih ``AUTO_KEEP``; ručne se ne brišu;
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
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.engine import make_url

ENV_PG_BIN = "DNEVNIK_SERVER_PG_BIN"
AUTO_KEEP = 14
SUFFIX = ".dump"
BLOBS_DIR = "prilozi"
MANIFEST_SUFFIX = ".prilozi.json"
_MAGIC = b"DNEVNIK-PRILOG-1\n"


class BackupError(Exception):
    pass


@dataclass(frozen=True)
class ServerBackup:
    path: Path
    created: datetime
    automatic: bool
    size: int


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
        raise BackupError(f"{Path(args[0]).name} nije uspeo:\n{r.stderr.strip()[-2000:]}")
    return r.stdout


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def _manifest_path(path: Path) -> Path:
    return path.with_name(path.stem + MANIFEST_SUFFIX)


def _blob_path(folder: Path, blob_id: str) -> Path:
    return folder / BLOBS_DIR / blob_id[:2] / f"{blob_id}.prilog"


def _sums(path: Path) -> dict[str, str]:
    """Kontrolni zbirovi iz ``.sha256`` (kopija baze i spisak priloga)."""
    sha_file = path.with_name(path.name + ".sha256")
    if not sha_file.exists():
        return {}
    out = {}
    for line in sha_file.read_text(encoding="ascii").splitlines():
        parts = line.split()
        if len(parts) == 2:
            out[parts[1]] = parts[0]
    if not out and sha_file.read_text(encoding="ascii").split():  # stari zapis: samo zbir
        out[path.name] = sha_file.read_text(encoding="ascii").split()[0]
    return out


def read_manifest(path: Path) -> dict[str, dict[str, object]] | None:
    """Spisak priloga kopije ``{id: {"sha256", "size"}}``; ``None`` – kopija iz starije verzije."""
    m = _manifest_path(path)
    if not m.exists():
        return None
    try:
        data = json.loads(m.read_text(encoding="utf-8"))
        return {str(uuid.UUID(k)): dict(v) for k, v in data["prilozi"].items()}  # samo ID-jevi (putanje)
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise BackupError("Spisak priloga kopije nije ispravan.") from exc


def verify(path: Path, *, deep: bool = True) -> None:
    """Kontrolni zbir (ako postoji), čitljivost kopije (sadržaj se izlista bez vraćanja) i prilozi.

    ``deep`` – kontrolni zbir svakog priloga (pre vraćanja); inače samo postojanje i veličina."""
    if not path.is_file() or path.stat().st_size == 0:
        raise BackupError(f"Kopija ne postoji ili je prazna: {path}")
    sums = _sums(path)
    if path.name in sums and sums[path.name] != _sha(path):
        raise BackupError("Kopija je izmenjena ili oštećena (kontrolni zbir se ne poklapa).")
    m = _manifest_path(path)
    if m.exists() and m.name in sums and sums[m.name] != _sha(m):
        raise BackupError("Spisak priloga kopije je izmenjen ili oštećen (kontrolni zbir se ne poklapa).")
    listing = _run([_tool("pg_restore"), "--list", str(path)], dict(os.environ))
    if "TABLE DATA" not in listing or "complaints" not in listing:
        raise BackupError("Kopija ne sadrži očekivane podatke.")
    manifest = read_manifest(path)
    for blob_id, info in (manifest or {}).items():
        f = _blob_path(path.parent, blob_id)
        if not f.is_file() or f.stat().st_size != info.get("size"):
            raise BackupError(f"Nedostaje ili je oštećen prilog kopije: {f} – folder „{BLOBS_DIR}“ mora "
                              "biti uz kopije (i na spoljnom disku).")
        if deep and _sha(f) != info.get("sha256"):
            raise BackupError(f"Prilog kopije je izmenjen ili oštećen (kontrolni zbir): {f}")


def _engine(url: str):  # noqa: ANN202
    from sqlalchemy import create_engine

    u = make_url(url)
    if u.drivername == "postgresql":
        u = u.set(drivername="postgresql+psycopg")
    return create_engine(u)


def _export_blobs(url: str, folder: Path) -> dict[str, dict[str, object]]:
    """Upiše priloge kojih u folderu još nema; vraća spisak svih priloga baze sa zbirovima."""
    from sqlalchemy import text

    known: dict[str, dict[str, object]] = {}
    for b in list_backups(folder):  # zbirovi već upisanih priloga (bez ponovnog čitanja svega)
        try:
            known.update(read_manifest(b.path) or {})
        except BackupError:
            continue
    out: dict[str, dict[str, object]] = {}
    engine = _engine(url)
    try:
        with engine.connect() as c:
            if c.execute(text("SELECT to_regclass('blob_chunks')")).scalar() is None:
                return out  # šema još bez priloga (kopija pre prve migracije)
            ids = [str(r[0]) for r in c.execute(text("SELECT id FROM blobs ORDER BY id"))]
            for blob_id in ids:
                f = _blob_path(folder, blob_id)
                if f.is_file() and blob_id in known and known[blob_id].get("size") == f.stat().st_size:
                    out[blob_id] = known[blob_id]
                    continue
                rows = c.execute(text("SELECT chunk_index, data FROM blob_chunks WHERE blob_id = :i "
                                      "ORDER BY chunk_index"), {"i": blob_id}).all()
                out[blob_id] = _write_blob(f, [(int(i), bytes(d)) for i, d in rows])
    finally:
        engine.dispose()
    return out


def _write_blob(f: Path, chunks: list[tuple[int, bytes]]) -> dict[str, object]:
    f.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = f.with_name(f.name + ".u-izradi")
    with tmp.open("wb") as out:
        out.write(_MAGIC)
        for index, data in chunks:
            out.write(struct.pack(">II", index, len(data)))
            out.write(data)
        out.flush()
        os.fsync(out.fileno())
    os.chmod(tmp, 0o600)
    tmp.replace(f)
    return {"sha256": _sha(f), "size": f.stat().st_size}


def _read_blob(f: Path) -> list[tuple[int, bytes]]:
    raw = f.read_bytes()
    if not raw.startswith(_MAGIC):
        raise BackupError(f"Prilog kopije nije ispravan: {f}")
    out, i = [], len(_MAGIC)
    while i < len(raw):
        index, size = struct.unpack(">II", raw[i:i + 8])
        out.append((index, raw[i + 8:i + 8 + size]))
        i += 8 + size
    return out


def _import_blobs(url: str, path: Path, manifest: dict[str, dict[str, object]]) -> int:
    """Posle vraćanja baze: sadržaj svakog priloga iz foldera priloga (jedna transakcija)."""
    from sqlalchemy import text

    engine = _engine(url)
    n = 0
    try:
        with engine.begin() as c:
            ids = [str(r[0]) for r in c.execute(text("SELECT id FROM blobs"))]
            for blob_id in ids:
                if blob_id not in manifest:
                    raise BackupError(f"Kopija ne sadrži prilog {blob_id}.")
                rows = [{"b": blob_id, "i": i, "d": d} for i, d in _read_blob(_blob_path(path.parent, blob_id))]
                if rows:
                    c.execute(text("INSERT INTO blob_chunks (blob_id, chunk_index, data) VALUES (:b, :i, :d)"), rows)
                n += 1
    finally:
        engine.dispose()
    return n


def create(url: str, folder: Path, *, automatic: bool = False, now: datetime | None = None) -> ServerBackup:
    now = now or datetime.now(UTC)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    kind = "auto" if automatic else "rucno"
    final = folder / f"dnevnik-{kind}-{now.astimezone():%Y%m%d-%H%M%S}{SUFFIX}"
    tmp = final.with_name(final.name + ".u-izradi")
    target, env = _libpq(url)
    manifest = _manifest_path(final)
    try:
        # sadržaj priloga se ne ponavlja u svakoj kopiji – ide u folder priloga (posle snimka baze, pa
        # spisak obuhvata i priloge nastale u međuvremenu; pri vraćanju se uzimaju oni koje baza navodi)
        _run([_tool("pg_dump"), "--format=custom", "--no-owner", "--exclude-table-data=blob_chunks",
              "--file", str(tmp), "--dbname", target], env)
        os.chmod(tmp, 0o600)
        blobs = _export_blobs(url, folder)
        manifest.write_text(json.dumps({"format": 1, "prilozi": blobs}, sort_keys=True), encoding="utf-8")
        os.chmod(manifest, 0o600)
        tmp.replace(final)
        final.with_name(final.name + ".sha256").write_text(
            f"{_sha(final)}  {final.name}\n{_sha(manifest)}  {manifest.name}\n", encoding="ascii")
        verify(final, deep=False)
    except BaseException:
        tmp.unlink(missing_ok=True)
        if not final.exists():
            manifest.unlink(missing_ok=True)
        raise
    if automatic:
        prune(folder)
    return ServerBackup(final, now, automatic, final.stat().st_size)


def list_backups(folder: Path) -> list[ServerBackup]:
    out = []
    for p in folder.glob(f"dnevnik-*{SUFFIX}") if folder.is_dir() else []:
        parts = p.stem.split("-")
        try:
            created = datetime.strptime(f"{parts[2]}{parts[3]}", "%Y%m%d%H%M%S").astimezone(UTC)
        except (IndexError, ValueError):
            continue
        out.append(ServerBackup(p, created, parts[1] == "auto", p.stat().st_size))
    return sorted(out, key=lambda b: b.created, reverse=True)


def prune(folder: Path, keep: int = AUTO_KEEP) -> int:
    """Briše najstarije automatske kopije preko ``keep``; ručne kopije se ne brišu."""
    autos = [b for b in list_backups(folder) if b.automatic]
    for b in autos[keep:]:
        b.path.unlink(missing_ok=True)
        b.path.with_name(b.path.name + ".sha256").unlink(missing_ok=True)
        _manifest_path(b.path).unlink(missing_ok=True)
    prune_blobs(folder)
    return max(0, len(autos) - keep)


def prune_blobs(folder: Path) -> int:
    """Briše priloge koje nijedna preostala kopija ne navodi (prilog obrisan na serveru pre svih kopija).

    Ako se spisak neke kopije ne može pročitati, ništa se ne briše."""
    root = folder / BLOBS_DIR
    if not root.is_dir():
        return 0
    used: set[str] = set()
    for b in list_backups(folder):
        try:
            used.update(read_manifest(b.path) or {})
        except BackupError:
            return 0
    removed = 0
    for f in root.glob("*/*.prilog"):
        if f.stem not in used:
            f.unlink(missing_ok=True)
            removed += 1
    return removed


def blobs_size(folder: Path) -> int:
    root = folder / BLOBS_DIR
    return sum(f.stat().st_size for f in root.glob("*/*.prilog")) if root.is_dir() else 0


def restore(url: str, path: Path) -> None:
    """Zamenjuje sadržaj baze kopijom (u jednoj transakciji – greška ne ostavlja polovičnu bazu).

    Uloga ``dnevnik_app`` mora postojati (``dnevnik-server migriraj`` na novom serveru je pravi)."""
    verify(path)
    manifest = read_manifest(path)
    target, env = _libpq(url)
    _run([_tool("pg_restore"), "--clean", "--if-exists", "--no-owner", "--single-transaction",
          "--exit-on-error", "--dbname", target, str(path)], env)
    if manifest is not None:
        try:
            _import_blobs(url, path, manifest)
        except (BackupError, OSError, struct.error) as exc:
            raise BackupError(f"Baza je vraćena, ali sadržaj priloga nije ({exc}). Ponovite vraćanje iste "
                              "kopije ili vratite kopiju stanja pre vraćanja.") from exc
