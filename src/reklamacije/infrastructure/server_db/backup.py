"""Rezervne kopije baze servera (ADR-030): ``pg_dump`` / ``pg_restore`` (alati PostgreSQL-a).

* kopija je jedan fajl (``-Fc``) sa svim podacima firmi, uključujući priloge (u bazi su šifrovani –
  bez ključa priloga se ne mogu pročitati, pa se ključ čuva odvojeno od kopija);
* fajl se pravi pod privremenim imenom, proverava (``pg_restore --list``) i tek onda dobija pravo ime;
  uz njega se upisuje SHA-256 (provera pre vraćanja);
* dnevne (automatske) kopije: čuva se poslednjih ``AUTO_KEEP``; ručne se ne brišu;
* lozinka baze ide alatima kroz promenljivu okruženja, ne kroz komandnu liniju (spisak procesa).
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.engine import make_url

ENV_PG_BIN = "DNEVNIK_SERVER_PG_BIN"
AUTO_KEEP = 14
SUFFIX = ".dump"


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


def verify(path: Path) -> None:
    """Kontrolni zbir (ako postoji) i čitljivost kopije (sadržaj se izlista bez vraćanja)."""
    if not path.is_file() or path.stat().st_size == 0:
        raise BackupError(f"Kopija ne postoji ili je prazna: {path}")
    sha_file = path.with_name(path.name + ".sha256")
    if sha_file.exists() and sha_file.read_text(encoding="ascii").split()[0] != _sha(path):
        raise BackupError("Kopija je izmenjena ili oštećena (kontrolni zbir se ne poklapa).")
    listing = _run([_tool("pg_restore"), "--list", str(path)], dict(os.environ))
    if "TABLE DATA" not in listing or "complaints" not in listing:
        raise BackupError("Kopija ne sadrži očekivane podatke.")


def create(url: str, folder: Path, *, automatic: bool = False, now: datetime | None = None) -> ServerBackup:
    now = now or datetime.now(UTC)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    kind = "auto" if automatic else "rucno"
    final = folder / f"dnevnik-{kind}-{now.astimezone():%Y%m%d-%H%M%S}{SUFFIX}"
    tmp = final.with_name(final.name + ".u-izradi")
    target, env = _libpq(url)
    try:
        _run([_tool("pg_dump"), "--format=custom", "--no-owner", "--file", str(tmp), "--dbname", target], env)
        os.chmod(tmp, 0o600)
        tmp.replace(final)
        final.with_name(final.name + ".sha256").write_text(f"{_sha(final)}  {final.name}\n", encoding="ascii")
        verify(final)
    except BaseException:
        tmp.unlink(missing_ok=True)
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
    return max(0, len(autos) - keep)


def restore(url: str, path: Path) -> None:
    """Zamenjuje sadržaj baze kopijom (u jednoj transakciji – greška ne ostavlja polovičnu bazu).

    Uloga ``dnevnik_app`` mora postojati (``dnevnik-server migriraj`` na novom serveru je pravi)."""
    verify(path)
    target, env = _libpq(url)
    _run([_tool("pg_restore"), "--clean", "--if-exists", "--no-owner", "--single-transaction",
          "--exit-on-error", "--dbname", target, str(path)], env)
