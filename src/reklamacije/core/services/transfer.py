"""Izvoz i uvoz kompletnih podataka firme (spec §8 „izvoz podataka“, ADR-022).

Format je opisan u ``docs/database/IZVOZ-FORMAT.md``: ZIP sa ``manifest.json`` (verzija formata,
revizija šeme, kontrolni zbirovi), ``data/<tabela>.json`` i ``blobs/<id>`` (prilozi, logotipi).

Uvoz:
* ``import_new`` – na praznoj instalaciji (prvo pokretanje) prenosi firmu sa korisnicima;
* ``import_merge`` – u istu firmu: dodaje samo zapise kojih nema (po UUID), isti zapisi se preskaču,
  a postojeći se **nikad ne menjaju** – razlike se prijavljuju kao sukobi.
Pre upisa se proverava ceo fajl (format, revizija šeme, SHA-256 svakog dela). Audit log se izvozi
radi evidencije, ali se ne uvozi (lanac heševa pripada bazi u kojoj je nastao).
"""

from __future__ import annotations

import hashlib
import json
import os
import uuid
import zipfile
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import Date, DateTime, Numeric, Table, Uuid, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from reklamacije import __version__
from reklamacije.core.errors import ConflictError, PermissionDenied, ValidationError
from reklamacije.core.security.permissions import Action, AuthContext, Role
from reklamacije.core.services import audit, deadlines
from reklamacije.core.services.base import ServiceBase
from reklamacije.infrastructure.database.models import AppMeta, Base, Complaint, NumberingSequence, User

FORMAT = "dnevnik-reklamacija-izvoz"
FORMAT_VERSION = 1
# redosled upisa poštuje strane ključeve
TABLES = ("tenants", "users", "tenant_users", "business_entities", "stores", "user_permissions",
          "numbering_sequences", "customers", "suppliers", "products", "complaints", "complaint_items",
          "complaint_status_history", "complaint_documents", "complaint_deadlines")
EXPORT_ONLY = ("audit_logs",)
# kolone koje se menjaju same od sebe (prijave) – ne smatraju se sukobom
DEVICE_COLUMNS = {"device_id", "device_name"}  # računar prodavnice važi samo na serveru na kome je registrovan
VOLATILE = {"users": {"failed_logins", "locked_until", "last_login_at"}, "stores": DEVICE_COLUMNS}
MAX_ENTRY = 512 * 1024 * 1024  # zaštita od oštećenog/zlonamernog ZIP-a
MOVED_KEY = "prebaceno_na_server"  # lokalna baza posle prelaska firme na server (ADR-028, 7.5)


@dataclass(frozen=True)
class ExportPreview:
    tenant_id: uuid.UUID
    tenant_name: str
    created_at: str
    app_version: str
    schema_revision: str
    rows: dict[str, int]
    blobs: int


@dataclass
class ImportResult:
    tenant_id: uuid.UUID
    inserted: dict[str, int] = field(default_factory=dict)
    identical: dict[str, int] = field(default_factory=dict)
    conflicts: dict[str, int] = field(default_factory=dict)  # postoji, ali se razlikuje – nije menjan
    rejected: dict[str, int] = field(default_factory=dict)   # ne može da se upiše (integritet)
    blobs_added: int = 0

    @property
    def total_inserted(self) -> int:
        return sum(self.inserted.values())


def _enc(v: Any) -> Any:
    if isinstance(v, uuid.UUID):
        return str(v)
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    if isinstance(v, Decimal):
        return str(v)
    return v


def _dec(table: Table, row: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for name, v in row.items():
        if name not in table.c:
            raise ValidationError(f"Fajl sadrži nepoznatu kolonu {table.name}.{name} – izvoz nije iz ove verzije.")
        t = table.c[name].type
        if v is None:
            out[name] = None
        elif isinstance(t, Uuid):
            out[name] = uuid.UUID(v)
        elif isinstance(t, DateTime):
            out[name] = datetime.fromisoformat(v)
        elif isinstance(t, Date):
            out[name] = date.fromisoformat(v)
        elif isinstance(t, Numeric):
            out[name] = Decimal(v)
        else:
            out[name] = v
    return out


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class DataTransferService(ServiceBase):
    def _revision(self) -> str:
        """Alembic revizija šeme ove baze (izvoz i uvoz moraju biti iste revizije)."""
        with self.store.session() as s:
            if s.get_bind().dialect.name == "postgresql":
                # Server (ADR-028): tabele firme prave isti modeli kao lokalnu bazu, a serverska grana
                # migracija prati ih uz svaku lokalnu migraciju – format izvoza je onaj lokalne šeme.
                from reklamacije.infrastructure.database.migrate import head_revision

                return head_revision()
            return str(s.scalar(text("SELECT version_num FROM alembic_version")) or "")

    def _table(self, name: str) -> Table:
        return Base.metadata.tables[name]

    @staticmethod
    def _require_admin(ctx: AuthContext) -> None:
        if not ctx.is_full_admin:
            raise PermissionDenied("Izvoz i uvoz podataka firme može samo administrator firme (bez ograničenja opsega).")

    # ---------------------------------------------------------------- izvoz
    def export_tenant(self, ctx: AuthContext, target: Path) -> ExportPreview:
        """Upisuje ZIP (prvo u privremeni fajl, pa zamena – nikad polovičan fajl)."""
        self._require_admin(ctx)
        tid = ctx.tenant_id
        assert tid is not None
        data: dict[str, list[dict[str, Any]]] = {}
        with self.store.session() as s:
            member_ids = select(self._table("tenant_users").c.user_id).where(
                self._table("tenant_users").c.tenant_id == tid)
            for name in (*TABLES, *EXPORT_ONLY):
                t = self._table(name)
                if name == "tenants":
                    q = select(t).where(t.c.id == tid)
                elif name == "users":
                    q = select(t).where(t.c.id.in_(member_ids))
                else:
                    q = select(t).where(t.c.tenant_id == tid)
                q = q.order_by(*(t.c.seq,) if name == "audit_logs" else t.primary_key.columns)
                data[name] = [{k: _enc(v) for k, v in r._mapping.items()} for r in s.execute(q)]
        tenant_name = data["tenants"][0]["name"] if data["tenants"] else ""
        blob_ids = {r["blob_id"] for r in data["complaint_documents"] if r.get("blob_id")}
        blob_ids |= {r["logo_ref"] for r in data["business_entities"] if r.get("logo_ref")}
        created = self.clock().isoformat()
        revision = self._revision()
        tmp = target.with_name(target.name + ".u-izradi")
        manifest: dict[str, Any] = {
            "format": FORMAT, "format_version": FORMAT_VERSION, "app_version": __version__,
            "schema_revision": revision, "created_at": created,
            "tenant": {"id": str(tid), "name": tenant_name}, "tables": {}, "blobs": {}}
        try:
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
                for name, rows in data.items():
                    raw = json.dumps(rows, ensure_ascii=False, indent=0).encode()
                    z.writestr(f"data/{name}.json", raw)
                    manifest["tables"][name] = {"rows": len(rows), "sha256": _sha(raw)}
                for bid in sorted(blob_ids):
                    blob = self.blobs.get(uuid.UUID(bid))
                    z.writestr(f"blobs/{bid}", blob)
                    manifest["blobs"][bid] = {"sha256": _sha(blob), "size": len(blob)}
                z.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
            os.replace(tmp, target)
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
        with self.store.session() as s, s.begin():
            audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=tid, action="podaci.izvezeni",
                         object_type="tenant", object_id=tid,
                         details={"redova": sum(len(r) for r in data.values()), "priloga": len(blob_ids)})
        return self._preview(manifest)

    # ---------------------------------------------------------------- prelazak na server (7.5)
    def record_moved_to_server(self, ctx: AuthContext, address: str) -> None:
        """Posle uspešnog prelaska: lokalna baza ostaje kao arhiva, ali se više ne koristi za rad."""
        self._require_admin(ctx)
        now = self.clock()
        with self.store.session() as s, s.begin():
            value = json.dumps({"adresa": address, "vreme": now.isoformat()})
            row = s.get(AppMeta, MOVED_KEY)
            if row is None:
                s.add(AppMeta(key=MOVED_KEY, value=value))
            else:
                row.value = value
            audit.record(s, now, user_id=ctx.user_id, tenant_id=ctx.tenant_id, action="podaci.prebaceni_na_server",
                         object_type="tenant", object_id=ctx.tenant_id)

    def moved_to_server(self) -> tuple[str, datetime] | None:
        """(adresa servera, vreme prelaska) ako su podaci ove baze prebačeni na server."""
        with self.store.session() as s:
            row = s.get(AppMeta, MOVED_KEY)
        if row is None:
            return None
        d = json.loads(row.value)
        return str(d["adresa"]), datetime.fromisoformat(d["vreme"])

    # ---------------------------------------------------------------- čitanje i provera
    @staticmethod
    def _preview(m: dict[str, Any]) -> ExportPreview:
        return ExportPreview(tenant_id=uuid.UUID(m["tenant"]["id"]), tenant_name=m["tenant"]["name"],
                             created_at=m["created_at"], app_version=m["app_version"],
                             schema_revision=m["schema_revision"],
                             rows={k: v["rows"] for k, v in m["tables"].items()}, blobs=len(m["blobs"]))

    def _read(self, path: Path) -> tuple[dict[str, Any], dict[str, list[dict[str, Any]]], zipfile.ZipFile]:
        try:
            z = zipfile.ZipFile(path)
        except (OSError, zipfile.BadZipFile) as exc:
            raise ValidationError("Fajl nije ispravan izvoz podataka (nije ZIP ili je oštećen).") from exc
        try:
            m = json.loads(self._entry(z, "manifest.json"))
            if m.get("format") != FORMAT:
                raise ValidationError("Fajl nije izvoz podataka programa Dnevnik reklamacija.")
            if m.get("format_version") != FORMAT_VERSION:
                raise ValidationError("Izvoz je iz druge verzije formata – potrebna je odgovarajuća verzija programa.")
            current = self._revision()
            if m.get("schema_revision") != current:
                raise ValidationError(
                    f"Izvoz je napravljen sa drugom verzijom baze ({m.get('schema_revision')}, ova: {current}). "
                    "Uvezite ga u program iste verzije.")
            unknown = set(m["tables"]) - set(TABLES) - set(EXPORT_ONLY)
            if unknown or not set(TABLES) <= set(m["tables"]):
                raise ValidationError("Izvoz nema očekivane tabele.")
            data: dict[str, list[dict[str, Any]]] = {}
            for name in TABLES:
                raw = self._entry(z, f"data/{name}.json")
                if _sha(raw) != m["tables"][name]["sha256"]:
                    raise ValidationError(f"Izvoz je oštećen (kontrolni zbir: {name}).")
                data[name] = json.loads(raw)
            for bid, info in m["blobs"].items():
                uuid.UUID(bid)  # naziv mora biti UUID – nema putanja iz fajla
                if _sha(self._entry(z, f"blobs/{bid}")) != info["sha256"]:
                    raise ValidationError("Izvoz je oštećen (kontrolni zbir priloga).")
            tid = m["tenant"]["id"]
            if len(data["tenants"]) != 1 or data["tenants"][0]["id"] != tid or any(
                    r.get("tenant_id") not in (None, tid) for name in TABLES[1:] for r in data[name]):
                raise ValidationError("Izvoz sadrži podatke više firmi ili je neispravan.")
            return m, data, z
        except ValidationError:
            z.close()
            raise
        except (KeyError, ValueError, TypeError) as exc:
            z.close()
            raise ValidationError("Izvoz je neispravan ili oštećen.") from exc

    @staticmethod
    def _entry(z: zipfile.ZipFile, name: str) -> bytes:
        try:
            info = z.getinfo(name)
        except KeyError:
            raise ValidationError(f"U izvozu nedostaje deo: {name}.") from None
        if info.file_size > MAX_ENTRY:
            raise ValidationError("Izvoz sadrži prevelik deo – fajl nije ispravan.")
        return z.read(info)

    def inspect(self, path: Path) -> ExportPreview:
        m, _data, z = self._read(path)
        z.close()
        return self._preview(m)

    # ---------------------------------------------------------------- uvoz
    def import_new(self, path: Path) -> ImportResult:
        """Prva instalacija iz izvoza: prenosi firmu, korisnike (sa hešovima lozinki) i sve podatke."""
        with self.store.session() as s:
            if s.scalar(select(func.count()).select_from(User)):
                raise ConflictError("Program je već podešen – uvoz u novu instalaciju nije moguć.")
        m, data, z = self._read(path)
        with z:
            return self._import(m, data, z, actor=None)

    def import_merge(self, ctx: AuthContext, path: Path) -> ImportResult:
        """Uvoz u istu firmu: dodaje ono čega nema, postojeće ne menja."""
        self._require_admin(ctx)
        m, data, z = self._read(path)
        with z:
            if uuid.UUID(m["tenant"]["id"]) != ctx.tenant_id:
                raise ValidationError(
                    f"Izvoz pripada drugoj firmi („{m['tenant']['name']}“). Uvoz je moguć samo u istu firmu.")
            return self._import(m, data, z, actor=ctx.user_id)

    def _import(self, m: dict[str, Any], data: dict[str, list[dict[str, Any]]], z: zipfile.ZipFile,
                actor: uuid.UUID | None) -> ImportResult:
        tid = uuid.UUID(m["tenant"]["id"])
        res = ImportResult(tenant_id=tid)
        existing = self.blobs.ids()
        for bid in m["blobs"]:  # prilozi prvo (posebna baza); neiskorišćeni se kasnije čiste kao siročići
            if uuid.UUID(bid) not in existing:
                self.blobs.put_with_id(uuid.UUID(bid), self._entry(z, f"blobs/{bid}"))
                res.blobs_added += 1
        with self.store.session() as s, s.begin():
            for name in TABLES:
                self._import_table(s, name, data[name], res)
            self._fix_sequences(s, tid)
            deadlines.add_missing_reminders(s, tid)
            admin = actor or next((uuid.UUID(r["user_id"]) for r in data["tenant_users"]
                                   if r.get("role_code") == Role.TENANT_ADMIN.value), None)
            audit.record(s, self.clock(), user_id=admin, tenant_id=tid, action="podaci.uvezeni",
                         object_type="tenant", object_id=tid,
                         details={"dodato": res.total_inserted, "sukoba": sum(res.conflicts.values()),
                                  "odbijeno": sum(res.rejected.values()), "priloga": res.blobs_added,
                                  "izvoz_od": m["created_at"]})
        return res

    def _import_table(self, s: Session, name: str, rows: list[dict[str, Any]], res: ImportResult) -> None:
        t = self._table(name)
        pk = list(t.primary_key.columns)
        skip = VOLATILE.get(name, set())

        def bump(counter: dict[str, int]) -> None:
            counter[name] = counter.get(name, 0) + 1

        for raw in rows:
            row = _dec(t, raw)
            if name == "stores":
                row |= dict.fromkeys(DEVICE_COLUMNS)
            cur = s.execute(select(t).where(*(c == row[c.name] for c in pk))).first()
            if cur is not None:
                same = all(_enc(cur._mapping[k]) == _enc(v) for k, v in row.items() if k not in skip)
                bump(res.identical if same else res.conflicts)
                continue
            try:
                with s.begin_nested():
                    s.execute(t.insert().values(**row))
                bump(res.inserted)
            except IntegrityError:
                bump(res.rejected)  # npr. isto korisničko ime sa drugim ID-jem, nedostaje povezani zapis

    @staticmethod
    def _fix_sequences(s: Session, tid: uuid.UUID) -> None:
        """Posle uvoza sledeći broj mora biti veći od svakog uvezenog (bez duplih brojeva)."""
        for seq in s.scalars(select(NumberingSequence).where(NumberingSequence.tenant_id == tid)):
            q = select(func.max(Complaint.number)).where(Complaint.sequence_id == seq.id)
            if seq.yearly_reset and seq.current_year is not None:
                q = q.where(Complaint.number_year == seq.current_year)
            used = s.scalar(q)
            if used is not None and seq.next_number <= used:
                seq.next_number = used + 1


def describe(result: ImportResult, labels: Callable[[str], str] = lambda x: x) -> str:
    """Kratak izveštaj o uvozu za korisnika."""
    lines = [f"Dodato zapisa: {result.total_inserted}", f"Dodato priloga: {result.blobs_added}",
             f"Već postojećih (isti): {sum(result.identical.values())}"]
    if result.conflicts:
        lines.append("Postoje, ali se razlikuju (NISU menjani): " +
                     ", ".join(f"{labels(k)} {v}" for k, v in result.conflicts.items()))
    if result.rejected:
        lines.append("Nisu uvezeni zbog integriteta podataka: " +
                     ", ".join(f"{labels(k)} {v}" for k, v in result.rejected.items()))
    return "\n".join(lines)
