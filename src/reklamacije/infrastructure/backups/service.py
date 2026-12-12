"""Kompletne rezervne kopije (glavna baza + prilozi), provera, izvoz i vraćanje.

Svaka kopija je folder ``Backups/<oznaka>-<vreme>/``:
    reklamacije.db   – šifrovana kopija glavne baze (SQLite Backup API)
    prilozi.db       – šifrovana kopija skladišta priloga
    manifest.json    – verzija formata, revizija šeme, sha256 i veličina svakog fajla

Kopije su šifrovane istim ključem kao baza; za vraćanje na drugom računaru potreban je
ključ za oporavak. Postojeći fajlovi se pri vraćanju nikad ne brišu – premeštaju se u
``Data/database/pre-vracanja-<vreme>/``.
"""

from __future__ import annotations

import hashlib
import json
import logging
import shutil
import tempfile
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from reklamacije import __version__
from reklamacije.infrastructure.backups.sqlite_backup import BackupError, copy_database, verify_database
from reklamacije.infrastructure.database import migrate
from reklamacije.infrastructure.database.datastore import ATTACHMENTS_DB, DataStore

log = logging.getLogger("reklamacije.backup")
FORMAT = 1
MANIFEST = "manifest.json"
LABELS = ("rucno", "auto", "pre-nadogradnje", "pre-uvoza", "pre-reseta", "pre-prelaska")
AUTO_KEEP = 10


@dataclass(frozen=True)
class BackupInfo:
    folder: Path
    label: str
    created_at: datetime
    revision: str | None
    app_version: str
    size: int


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def read_manifest(folder: Path) -> dict:  # type: ignore[type-arg]
    try:
        data = json.loads((folder / MANIFEST).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise BackupError("Rezervna kopija nema ispravan opis (manifest.json).") from exc
    if data.get("format") != FORMAT:
        raise BackupError("Format rezervne kopije nije podržan u ovoj verziji programa.")
    return data


class BackupService:
    def __init__(self, store: DataStore) -> None:
        self.store = store

    @property
    def root(self) -> Path:
        return self.store.paths.backups

    def _db_files(self) -> dict[str, Path]:
        return {self.store.db_file.name: self.store.db_file, ATTACHMENTS_DB: self.store.attachments_file}

    # ------------------------------------------------------------------ pravljenje
    def create(self, label: str = "rucno", keep: int = AUTO_KEEP) -> BackupInfo:
        """Nova kopija; automatska (``auto``) briše najstarije automatske preko ``keep``."""
        if label not in LABELS:
            raise ValueError(label)
        key = self.store.key
        now = datetime.now(UTC)
        folder = self.root / f"{label}-{now.astimezone():%Y%m%d-%H%M%S-%f}"
        tmp = folder.with_name(folder.name + ".u-izradi")
        tmp.mkdir(parents=True)
        try:
            files = {}
            for name, src in self._db_files().items():
                copy_database(src, key, tmp / name)  # proverava integritet kopije
                files[name] = {"sha256": _sha256(tmp / name), "size": (tmp / name).stat().st_size}
            manifest = {
                "format": FORMAT, "label": label, "created_at": now.isoformat(),
                "app_version": __version__, "revision": self._revision(), "files": files,
            }
            (tmp / MANIFEST).write_text(json.dumps(manifest, indent=2), encoding="utf-8")
            tmp.rename(folder)
        except BaseException:
            shutil.rmtree(tmp, ignore_errors=True)
            raise
        log.info("Rezervna kopija napravljena: %s", folder.name)
        if label == "auto":
            self._rotate("auto", max(1, keep))
        return self._info(folder)

    def _revision(self) -> str | None:
        assert self.store.engine is not None
        return migrate.current_revision(self.store.engine)

    def _rotate(self, label: str, keep: int) -> None:
        folders = sorted(p for p in self.root.glob(f"{label}-*") if p.is_dir() and (p / MANIFEST).exists())
        for old in folders[:-keep]:
            shutil.rmtree(old, ignore_errors=True)

    # ------------------------------------------------------------------ pregled i provera
    def _info(self, folder: Path) -> BackupInfo:
        m = read_manifest(folder)
        return BackupInfo(folder=folder, label=m["label"], created_at=datetime.fromisoformat(m["created_at"]),
                          revision=m.get("revision"), app_version=m.get("app_version", ""),
                          size=sum(int(f["size"]) for f in m["files"].values()))

    def list(self) -> list[BackupInfo]:
        out = []
        for p in self.root.glob("*"):
            if p.is_dir() and (p / MANIFEST).exists():
                try:
                    out.append(self._info(p))
                except BackupError:
                    continue
        return sorted(out, key=lambda b: b.created_at, reverse=True)

    def verify(self, folder: Path, key: bytes | None = None) -> list[str]:
        """Prazna lista = kopija je ispravna (kontrolni zbirovi + provera integriteta)."""
        problems: list[str] = []
        try:
            m = read_manifest(folder)
        except BackupError as exc:
            return [str(exc)]
        key = key or self.store.key
        for name in (self.store.db_file.name, ATTACHMENTS_DB):
            meta = m["files"].get(name)
            f = folder / name
            if meta is None or not f.exists():
                problems.append(f"{name}: fajl nedostaje")
                continue
            if _sha256(f) != meta["sha256"]:
                problems.append(f"{name}: kontrolni zbir se ne poklapa (fajl je izmenjen ili oštećen)")
                continue
            try:
                result = verify_database(f, key)
            except Exception:  # noqa: BLE001 – pogrešan ključ ili nečitljiv fajl
                problems.append(f"{name}: kopija se ne može otvoriti ovim ključem")
                continue
            if result != "ok":
                problems.append(f"{name}: provera integriteta nije uspela")
        rev = m.get("revision")
        if rev is not None and rev != migrate.head_revision() and not migrate.is_known_revision(rev):
            problems.append("Kopija je napravljena novijom verzijom programa; prvo nadogradite program.")
        return problems

    # ------------------------------------------------------------------ izvoz
    def export_to(self, folder: Path, destination: Path) -> Path:
        """Kopira rezervnu kopiju na spoljni disk/folder i proverava kopiju."""
        problems = self.verify(folder)
        if problems:
            raise BackupError("Rezervna kopija nije ispravna: " + "; ".join(problems))
        target = destination / folder.name
        if target.exists():
            raise BackupError("Na odredištu već postoji kopija sa istim imenom.")
        try:
            shutil.copytree(folder, target)
        except OSError as exc:
            shutil.rmtree(target, ignore_errors=True)
            raise BackupError(f"Izvoz rezervne kopije nije uspeo: {exc}") from exc
        problems = self.verify(target)
        if problems:
            shutil.rmtree(target, ignore_errors=True)
            raise BackupError("Izvezena kopija nije ispravna: " + "; ".join(problems))
        return target

    # ------------------------------------------------------------------ vraćanje
    def admin_in_backup(self, folder: Path, key: bytes, username: str, password: str) -> uuid.UUID:
        """Proverava administratora firme u samoj kopiji – za vraćanje kada se baza ne može otvoriti.

        Kopija se ne menja: proverava se njen privremeni duplikat.
        """
        from sqlalchemy import select

        from reklamacije.infrastructure.database.engine import make_engine
        from reklamacije.infrastructure.database.models import TenantUser, User
        from reklamacije.infrastructure.security.passwords import verify_password

        denied = BackupError("Vraćanje dozvoljeno samo administratoru firme: pogrešno korisničko ime ili lozinka.")
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / self.store.db_file.name
            shutil.copy2(folder / self.store.db_file.name, db)
            engine = make_engine(db, key)
            try:
                with engine.connect() as c:
                    u = c.execute(select(User.id, User.password_hash, User.is_active)
                                  .where(User.username == username.strip().lower())).first()
                    if u is None or not u.is_active or not verify_password(password, u.password_hash):
                        raise denied
                    admin = c.execute(select(TenantUser.id).where(
                        TenantUser.user_id == u.id, TenantUser.role_code == "tenant_admin",
                        TenantUser.is_active.is_(True))).first()
            finally:
                engine.dispose()
        if admin is None:
            raise denied
        return u.id

    def restore(self, folder: Path, actor: uuid.UUID | None = None, key: bytes | None = None) -> Path:
        """Vraća podatke iz kopije. Vraća folder u koji su premešteni dotadašnji fajlovi.

        ``key`` se daje kada baza nije otvorena (npr. oštećena baza pri pokretanju).
        """
        key = key or self.store.key
        problems = self.verify(folder, key)
        if problems:
            raise BackupError("Vraćanje nije moguće – kopija nije ispravna: " + "; ".join(problems))
        db_dir = self.store.paths.database_dir
        aside = db_dir / f"pre-vracanja-{datetime.now():%Y%m%d-%H%M%S-%f}"
        self.store.close()
        aside.mkdir(parents=True)
        moved: list[Path] = []
        try:
            for f in sorted(db_dir.glob("*.db*")):
                if f.is_file():
                    dest = aside / f.name
                    f.rename(dest)
                    moved.append(dest)
            for name in (self.store.db_file.name, ATTACHMENTS_DB):
                shutil.copy2(folder / name, db_dir / name)
            self.store.open_with_key(key)
        except Exception:
            log.exception("Vraćanje iz kopije nije uspelo – vraćaju se prethodni fajlovi")
            self.store.close()
            for f in db_dir.glob("*.db*"):
                if f.is_file():
                    f.unlink()
            for f in moved:
                f.rename(db_dir / f.name)
            self.store.open_with_key(key)
            raise BackupError("Vraćanje iz kopije nije uspelo. Prethodni podaci su ostali nepromenjeni.")
        from reklamacije.core.services import audit

        with self.store.session() as s, s.begin():
            audit.record(s, datetime.now(UTC), user_id=actor, tenant_id=None, action="backup.vracen",
                         object_type="backup", object_id=None, details={"kopija": folder.name})
        log.info("Podaci vraćeni iz kopije %s; prethodni fajlovi u %s", folder.name, aside.name)
        return aside
