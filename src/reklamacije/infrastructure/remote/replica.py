"""Lokalna kopija podataka sa servera – samo za pregled bez veze (ADR-028, 7.4).

Šifrovana baza (SQLCipher, ključ u sistemskom skladištu – isto kao lokalni režim), posebna za
svakog korisnika ovog računara: sadrži samo ono što taj korisnik sme da vidi. Osvežava se izmenama
posle poslednjeg primljenog broja (kursor se pamti posle svakog primljenog dela – prekinut prenos se
nastavlja); prilozi se preuzimaju samo ako ih još nema (sadržaj priloga se ne menja).

Kada se korisniku promene prava (uloga ili opseg), kopija se pravi iznova – da ne ostanu podaci koje
više ne sme da vidi.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, select, text

from reklamacije.core.errors import AuthenticationError
from reklamacije.core.security.permissions import AuthContext
from reklamacije.infrastructure.database.datastore import DataState, DataStore
from reklamacije.infrastructure.database.models import (
    AppMeta, BusinessEntity, ComplaintDocument, Holiday, Tenant, User,
)
from reklamacije.infrastructure.paths import AppPaths, ensure_layout
from reklamacije.infrastructure.remote import codec
from reklamacije.infrastructure.remote.sync_server import MODELS
from reklamacije.infrastructure.security.keystore import KeyStore
from reklamacije.infrastructure.security.passwords import hash_password, verify_password

CURSOR = "server_kursor"
LAST_SYNC = "server_poslednja_sinhronizacija"
RIGHTS = "server_prava"            # otisak uloge i opsega – promena prava = nova kopija
CONTEXT = "server_kontekst"        # prava korisnika za rad bez veze (kodirano)
VERIFIER = "server_provera_lozinke"  # heš lozinke (scrypt) – prijava bez veze; lozinka se ne čuva
NO_PASSWORD = "!"                  # korisnici u kopiji nemaju lozinku – lokalna prijava nije moguća
LAST_CONTACT = "server_poslednja_veza"  # poslednja prijava ili sinhronizacija uz vezu (ograničen rad bez veze)
OFFLINE_DAYS = 7                   # posle toliko dana bez veze pregled kopije se zaključava (ADR-028, 7.5)
OFFLINE_EXPIRED = (f"Ovaj računar nije bio povezan sa serverom duže od {OFFLINE_DAYS} dana – pregled lokalne "
                   "kopije je zaključan dok se računar ponovo ne poveže sa serverom.")


@dataclass(frozen=True)
class SyncResult:
    changes: int
    attachments: int


def rights_fingerprint(ctx: AuthContext) -> str:
    raw = json.dumps(codec.encode((ctx.tenant_id, ctx.role, ctx.scopes)), sort_keys=True)
    return hashlib.sha256(raw.encode()).hexdigest()


def _parents_first(changes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Upis: nadređeni zapisi pre zavisnih (redosled tabela u ``MODELS``), brisanje obrnuto.

    Provera stranih ključeva je odložena do kraja dela, ali dok postoji ijedna privremena povreda,
    SQLite pri svakom upisu nadređenog zapisa pretražuje zavisne tabele – na 50.000 reklamacija to je
    sinhronizaciju činilo satima dugom (proba opterećenja, 11.12.2026)."""
    rank = {name: i for i, name in enumerate(MODELS)}

    def key(ch: dict[str, Any]) -> tuple[int, int]:
        r = rank.get(ch.get("tabela", ""), len(rank))
        return (1, -r) if ch.get("obrisano") else (0, r)

    return sorted(changes, key=key)  # stabilno: unutar tabele redosled sa servera


class Replica:
    def __init__(self, paths: AppPaths, keystore: KeyStore) -> None:
        self.paths, self.keystore = paths, keystore
        self.store = DataStore(paths, keystore)

    # ---------------------------------------------------------------- otvaranje
    def open(self) -> None:
        ensure_layout(self.paths)
        if self.store.state() is DataState.NEW:
            self.store.create_new()  # ključ za oporavak nije potreban – podaci su na serveru
        else:
            self.store.open()

    def close(self) -> None:
        self.store.close()

    def rebuild(self) -> None:
        """Nova prazna kopija (promena prava ili oštećena kopija). Baza lokalnog režima se ne dira."""
        self.store.close()
        shutil.rmtree(self.paths.root / "Data", ignore_errors=True)
        self.store = DataStore(self.paths, self.keystore)
        ensure_layout(self.paths)
        self.store.create_new()

    # ---------------------------------------------------------------- meta
    def meta(self, key: str) -> str | None:
        with self.store.session() as s:
            row = s.get(AppMeta, key)
            return row.value if row else None

    def set_meta(self, **values: str) -> None:
        with self.store.session() as s, s.begin():
            for key, value in values.items():
                row = s.get(AppMeta, key)
                if row is None:
                    s.add(AppMeta(key=key, value=value))
                else:
                    row.value = value

    @property
    def cursor(self) -> int:
        return int(self.meta(CURSOR) or 0)

    @property
    def last_sync(self) -> datetime | None:
        raw = self.meta(LAST_SYNC)
        return datetime.fromisoformat(raw) if raw else None

    @property
    def last_contact(self) -> datetime | None:
        raw = self.meta(LAST_CONTACT)
        return datetime.fromisoformat(raw) if raw else None

    def offline_expired(self, now: datetime | None = None) -> bool:
        """Rad bez veze je ograničen (spec §4): posle ``OFFLINE_DAYS`` dana bez potvrde servera kopija se
        ne prikazuje – opoziv računara ili promena prava tada sigurno stižu pre daljeg pregleda."""
        last = self.last_contact
        return last is None or (now or datetime.now(UTC)) - last > timedelta(days=OFFLINE_DAYS)

    # ---------------------------------------------------------------- prijava bez veze
    def remember_login(self, password: str, ctx: AuthContext) -> None:
        """Posle uspešne prijave na server: prava za pregled bez veze i heš lozinke (ne lozinka)."""
        fp = rights_fingerprint(ctx)
        if self.meta(RIGHTS) not in (None, fp):
            self.rebuild()
        self.set_meta(**{RIGHTS: fp, CONTEXT: json.dumps(codec.encode(ctx)), VERIFIER: hash_password(password),
                         LAST_CONTACT: datetime.now(UTC).isoformat()})

    def offline_context(self, password: str) -> AuthContext | None:
        """Prijava bez veze; ``None`` – pogrešna lozinka. Posle isteka roka bez veze – greška."""
        stored, ctx = self.meta(VERIFIER), self.meta(CONTEXT)
        if not stored or not ctx or not verify_password(password, stored):
            return None
        if self.offline_expired():
            raise AuthenticationError(OFFLINE_EXPIRED)
        value = codec.decode(json.loads(ctx), allow_orm=True)
        return value if isinstance(value, AuthContext) else None

    # ---------------------------------------------------------------- sinhronizacija
    def apply(self, page: dict[str, Any]) -> int:
        """Jedan deo izmena u jednoj transakciji, zajedno sa novim kursorom."""
        n = 0
        with self.store.session() as s, s.begin():
            s.execute(text("PRAGMA defer_foreign_keys = ON"))
            # firma i korisnici pre izmena – izmene upućuju na njih (vidi _parents_first)
            if page.get("zajednicko"):
                self._shared(s, page["zajednicko"])
            for ch in _parents_first(page.get("izmene", [])):
                model = MODELS.get(str(ch.get("tabela", "")))
                if model is None:
                    continue
                row_id = codec.decode(ch["id"], allow_orm=False)
                if ch.get("obrisano"):
                    s.execute(delete(model).where(model.id == row_id))
                else:
                    obj = codec.decode(ch["red"], allow_orm=True)
                    if not isinstance(obj, model) or obj.id != row_id:
                        raise ValueError("Neispravna izmena sa servera.")
                    s.merge(obj)
                n += 1
            row = s.get(AppMeta, CURSOR)
            cursor = str(int(page["do"]))
            if row is None:
                s.add(AppMeta(key=CURSOR, value=cursor))
            else:
                row.value = cursor
        return n

    def _shared(self, s: Any, shared: dict[str, Any]) -> None:
        firm = shared["firma"]
        tid = codec.decode(firm["id"], allow_orm=False)
        t = s.get(Tenant, tid)
        if t is None:
            s.add(Tenant(id=tid, name=firm["naziv"]))
        else:
            t.name = firm["naziv"]
        for u in shared["korisnici"]:
            uid = codec.decode(u["id"], allow_orm=False)
            row = s.get(User, uid)
            if row is None:
                s.add(User(id=uid, username=u["korisnicko_ime"], display_name=u["ime"], is_active=u["aktivan"],
                           password_hash=NO_PASSWORD))
            else:
                row.username, row.display_name, row.is_active = u["korisnicko_ime"], u["ime"], u["aktivan"]
        s.execute(delete(Holiday))
        for h in shared["praznici"]:
            s.add(Holiday(day=codec.decode(h["dan"], allow_orm=False), name=h["naziv"]))

    def sync(self, connection: Any, ctx: AuthContext, page_size: int = 500) -> SyncResult:
        """Sve izmene posle kursora, pa prilozi koji nedostaju."""
        total = 0
        while True:
            page = connection.changes(self.cursor, page_size)
            total += self.apply(page)
            if not page.get("jos"):
                break
        files = self.fetch_attachments(connection, ctx)
        now = datetime.now(UTC).isoformat()
        self.set_meta(**{LAST_SYNC: now, LAST_CONTACT: now})
        return SyncResult(total, files)

    def fetch_attachments(self, connection: Any, ctx: AuthContext) -> int:
        att = self.store.attachments
        assert att is not None
        have = att.ids()
        with self.store.session() as s:
            docs = s.execute(select(ComplaintDocument.id, ComplaintDocument.blob_id)).all()
            logos = s.execute(select(BusinessEntity.id, BusinessEntity.logo_ref)
                              .where(BusinessEntity.logo_ref.is_not(None))).all()
        n = 0
        for doc_id, blob_id in docs:
            if blob_id not in have:
                _name, data = connection.services["complaints"].open_attachment(ctx, doc_id)
                att.put_with_id(blob_id, data)
                have.add(blob_id)
                n += 1
        for entity_id, ref in logos:
            blob_id = uuid.UUID(ref)
            if blob_id not in have:
                data = connection.services["org"].get_logo(ctx, entity_id)
                if data:
                    att.put_with_id(blob_id, data)
                    have.add(blob_id)
                    n += 1
        return n
