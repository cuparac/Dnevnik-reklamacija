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
import logging
import shutil
import uuid
from dataclasses import dataclass
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session

from reklamacije.core.errors import AuthenticationError, DomainError
from reklamacije.core.security.permissions import AuthContext, Scope
from reklamacije.infrastructure.database.datastore import DataState, DataStore
from reklamacije.infrastructure.database.models import (
    AppMeta, BusinessEntity, Complaint, ComplaintDeadline, ComplaintDocument, ComplaintItem, ComplaintStatusHistory,
    Customer, Holiday, Notification, NotificationRead, NumberingSequence, Store, Tenant, User,
)
from reklamacije.infrastructure.paths import AppPaths, ensure_layout
from reklamacije.infrastructure.remote import codec
from reklamacije.infrastructure.remote.sync_server import MODELS
from reklamacije.infrastructure.security.keystore import KeyStore
from reklamacije.infrastructure.security.passwords import hash_password, verify_password

log = logging.getLogger("reklamacije.server")

UNSENT = "server_neposlate"  # reklamacije upisane u kopiju pre slanja na server (ADR-045)
CURSOR = "server_kursor"
COPY_MARK = "server_oznaka_kopije"  # oznaka podataka na serveru; druga oznaka = kopija kreće iznova (ADR-058)
OLD_FILES = "server_stari_prilozi"  # posle pražnjenja kopije: prilozi koji više ne pripadaju nijednom zapisu
LAST_SYNC = "server_poslednja_sinhronizacija"
RIGHTS = "server_prava"            # otisak uloge i opsega – promena prava = nova kopija
CONTEXT = "server_kontekst"        # prava korisnika za rad bez veze (kodirano)
VERIFIER = "server_provera_lozinke"  # heš lozinke (scrypt) – prijava bez veze; lozinka se ne čuva
NO_PASSWORD = "!"                  # korisnici u kopiji nemaju lozinku – lokalna prijava nije moguća
LAST_CONTACT = "server_poslednja_veza"  # poslednja prijava ili sinhronizacija uz vezu (ograničen rad bez veze)
OFFLINE_DAYS = 7                   # posle toliko dana bez veze pregled kopije se zaključava (ADR-028, 7.5)
# Prilozi koji se unapred preuzimaju na računar (ADR-033): otvorene reklamacije i one primljene u
# poslednjih RECENT_DAYS dana. Stariji prilozi otvaraju se sa servera (uz vezu); bez veze – poruka.
RECENT_DAYS = 183
NOT_DOWNLOADED = ("Ovaj prilog nije preuzet na ovaj računar (video snimak, ili zatvorena reklamacija starija od 6 meseci) – "
                  "otvara se kada se veza sa serverom vrati.")
OFFLINE_EXPIRED = (f"Ovaj računar nije bio povezan sa serverom duže od {OFFLINE_DAYS} dana – pregled lokalne "
                   "kopije je zaključan dok se računar ponovo ne poveže sa serverom.")


@dataclass(frozen=True)
class SyncResult:
    changes: int
    attachments: int
    replaced: str = ""  # nova oznaka, ako su podaci na serveru zamenjeni (``reset-…`` ili ``vracena-…``)


@dataclass(frozen=True)
class SyncProgress:
    """Napredak sinhronizacije: faza „izmene“ ili „prilozi“; ``total`` None – ukupno nije poznato."""
    phase: str
    done: int
    total: int | None

    @property
    def percent(self) -> int | None:
        if not self.total:
            return None
        return max(0, min(100, self.done * 100 // self.total))

    @property
    def text(self) -> str:
        if self.phase == "prilozi":
            return f"prilozi {self.done} od {self.total}" if self.total else f"prilozi {self.done}"
        pct = self.percent
        return f"podaci {pct} %" if pct is not None else "podaci"


ProgressFn = Callable[[SyncProgress], None]


def _fingerprint(ctx: AuthContext, scopes: tuple[Scope, ...]) -> str:
    raw = json.dumps(codec.encode((ctx.tenant_id, ctx.role, scopes)), sort_keys=True)
    return hashlib.sha256(raw.encode()).hexdigest()


def rights_fingerprint(ctx: AuthContext) -> str:
    """Otisak uloge i opsega. Redosled opsega nije važan: ista prava snimljena drugim redom nisu promena."""
    return _fingerprint(ctx, tuple(sorted(set(ctx.scopes), key=str)))


def _parents_first(changes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Prvo brisanja (zavisni zapisi pre nadređenih), pa upis (nadređeni pre zavisnih, redosled u ``MODELS``).

    Brisanja idu prva: server zapis zamenjuje novim (npr. preračunati rokovi – stari se brišu, novi imaju
    novi ID, a ista jedinstvena polja); upis novog pre brisanja starog kršio je jedinstvenost i
    sinhronizacija je stajala na tom delu (prijava vlasnika, 14.12.2026). U jednom delu je svaki zapis samo
    jednom (poslednje stanje), a brisanje starijeg zapisa nikad nije u kasnijem delu od upisa novog.

    Provera stranih ključeva je odložena do kraja dela, ali dok postoji ijedna privremena povreda,
    SQLite pri svakom upisu nadređenog zapisa pretražuje zavisne tabele – na 50.000 reklamacija to je
    sinhronizaciju činilo satima dugom (proba opterećenja, 11.12.2026)."""
    rank = {name: i for i, name in enumerate(MODELS)}

    def key(ch: dict[str, Any]) -> tuple[int, int]:
        r = rank.get(ch.get("tabela", ""), len(rank))
        return (0, -r) if ch.get("obrisano") else (1, r)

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
        elif self.store.state() is DataState.KEY_MISSING:
            log.warning("Ključ lokalne kopije nedostaje – kopija se pravi iznova")
            self.rebuild()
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
        # do izmene 11 otisak je zavisio od redosleda – takva kopija istih prava se zadržava
        if self.meta(RIGHTS) not in (None, fp, _fingerprint(ctx, ctx.scopes)):
            log.info("Prava korisnika su promenjena – lokalna kopija se pravi iznova")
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
            # reklamacija uneta na ovom računaru stigla je i sa servera – njen zapis zamenjuje privremeni
            mine = self._unsent(s)
            arrived = {codec.decode(ch["id"], allow_orm=False) for ch in page.get("izmene", [])
                       if ch.get("tabela") == "complaints"} & mine if mine else set()
            for complaint_id in arrived:
                self._drop(s, complaint_id)
            if arrived:
                self._set_unsent(s, mine - arrived)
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

    # ---------------------------------------------------------------- neposlate reklamacije (ADR-045)
    @staticmethod
    def _unsent(s: Session) -> set[uuid.UUID]:
        row = s.get(AppMeta, UNSENT)
        return {uuid.UUID(x) for x in row.value.split()} if row else set()

    @staticmethod
    def _set_unsent(s: Session, ids: set[uuid.UUID]) -> None:
        s.merge(AppMeta(key=UNSENT, value=" ".join(sorted(i.hex for i in ids))))

    def has_complaint(self, complaint_id: uuid.UUID) -> bool:
        with self.store.session() as s:
            return s.get(Complaint, complaint_id) is not None

    def expect_unsent(self, complaint_id: uuid.UUID) -> None:
        """Pre upisa neposlate reklamacije u kopiju: zapis sa servera će je zameniti."""
        with self.store.session() as s, s.begin():
            self._set_unsent(s, self._unsent(s) | {complaint_id})

    def drop_unsent(self, complaint_id: uuid.UUID) -> None:
        with self.store.session() as s, s.begin():
            s.execute(text("PRAGMA defer_foreign_keys = ON"))
            mine = self._unsent(s)
            if complaint_id in mine:
                self._drop(s, complaint_id)
                self._set_unsent(s, mine - {complaint_id})

    @staticmethod
    def _drop(s: Session, complaint_id: uuid.UUID) -> None:
        """Briše privremeni zapis iz kopije. Istorija statusa ima okidač koji zabranjuje brisanje; ovde se
        zamenjuje zapisom sa servera, pa se okidač skida i vraća u istoj transakciji."""
        c = s.get(Complaint, complaint_id)
        if c is None:
            return
        customer_id = c.customer_id
        s.expunge(c)
        trigger = s.execute(text("SELECT name, sql FROM sqlite_master WHERE type = 'trigger' "
                                 "AND tbl_name = 'complaint_status_history' AND name LIKE '%_no_delete'")).first()
        if trigger is not None:
            s.execute(text(f'DROP TRIGGER "{trigger.name}"'))
        for model in (NotificationRead, Notification, ComplaintItem, ComplaintDocument, ComplaintDeadline, ComplaintStatusHistory):
            s.execute(delete(model).where(model.complaint_id == complaint_id))
        s.execute(delete(Complaint).where(Complaint.id == complaint_id))
        s.execute(delete(Customer).where(Customer.id == customer_id, Customer.kind == "person"))
        if trigger is not None:
            s.connection().exec_driver_sql(trigger.sql)

    def clear(self, mark: str) -> None:
        """Prazni podatke firme u kopiji, u jednoj transakciji (ekran u međuvremenu radi); prijava i prava ostaju.
        Neposlate reklamacije su posebno sačuvane (outbox), pa ih ``ServerMode`` posle sinhronizacije vraća."""
        with self.store.session() as s, s.begin():
            s.execute(text("PRAGMA defer_foreign_keys = ON"))
            triggers = s.execute(text("SELECT name, sql FROM sqlite_master WHERE type = 'trigger' "
                                      "AND tbl_name = 'complaint_status_history' AND name LIKE '%_no_delete'")).all()
            for t in triggers:
                s.execute(text(f'DROP TRIGGER "{t.name}"'))
            for model in reversed(MODELS.values()):
                s.execute(delete(model))
            for t in triggers:
                s.connection().exec_driver_sql(t.sql)
            self._set_unsent(s, set())
            for key, value in ((CURSOR, "0"), (COPY_MARK, mark), (OLD_FILES, "1")):
                s.merge(AppMeta(key=key, value=value))

    def is_replaced(self, connection: Any) -> bool:
        mark = connection.changes(self.cursor, 1).get("kopija")
        return isinstance(mark, str) and mark != (self.meta(COPY_MARK) or "")

    def _drop_old_files(self) -> None:
        if self.meta(OLD_FILES) != "1":
            return
        assert self.store.attachments is not None
        with self.store.session() as s:
            keep = set(s.scalars(select(ComplaintDocument.blob_id)))
            keep |= {uuid.UUID(x) for x in s.scalars(select(BusinessEntity.logo_ref)) if x}
        self.store.attachments.delete_orphans(keep, min_age=timedelta(0))
        self.set_meta(**{OLD_FILES: ""})

    def own_stores(self, device_id: uuid.UUID) -> dict[uuid.UUID, tuple[int, int | None]]:
        """Prodavnice ovog računara → sledeći broj i godina."""
        with self.store.session() as s:
            rows = s.execute(select(Store.id, NumberingSequence.next_number, NumberingSequence.current_year)
                             .join(NumberingSequence, NumberingSequence.store_id == Store.id)
                             .where(Store.device_id == device_id, NumberingSequence.module == "B2C")).all()
        return {r[0]: (r[1], r[2]) for r in rows}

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
            # korisničko ime je jedinstveno: ako ga drži drugi (obrisan ili preimenovan) zapis u kopiji,
            # on dobija privremeno ime (ADR-038 – izmena i brisanje korisnika)
            other = s.scalar(select(User).where(User.username == u["korisnicko_ime"], User.id != uid))
            if other is not None:
                other.username = f"~{other.id.hex}"
                s.flush()
            row = s.get(User, uid)
            if row is None:
                s.add(User(id=uid, username=u["korisnicko_ime"], display_name=u["ime"], is_active=u["aktivan"],
                           password_hash=NO_PASSWORD))
            else:
                row.username, row.display_name, row.is_active = u["korisnicko_ime"], u["ime"], u["aktivan"]
        s.execute(delete(Holiday))
        for h in shared["praznici"]:
            s.add(Holiday(day=codec.decode(h["dan"], allow_orm=False), name=h["naziv"]))

    def sync(self, connection: Any, ctx: AuthContext, page_size: int = 500,
             progress: ProgressFn | None = None) -> SyncResult:
        """Sve izmene posle kursora, pa prilozi koji nedostaju. ``progress`` se poziva posle svakog dela."""
        total = 0
        start = self.cursor
        newest: int | None = None
        replaced = ""
        while True:
            page = connection.changes(self.cursor, page_size)
            mark = page.get("kopija")  # stariji server ga ne šalje
            if isinstance(mark, str) and mark != (self.meta(COPY_MARK) or ""):
                if self.cursor:
                    log.info("Podaci na serveru su zamenjeni – lokalna kopija se puni iznova")
                    self.clear(mark)
                    start, newest, replaced = 0, None, mark
                    continue
                self.set_meta(**{COPY_MARK: mark})
            total += self.apply(page)
            if newest is None and isinstance(page.get("poslednji"), int):  # stariji server ga ne šalje
                newest = page["poslednji"]
            if progress is not None:
                span = (newest - start) if newest is not None and newest > start else None
                progress(SyncProgress("izmene", int(page["do"]) - start if span else 0, span))
            if not page.get("jos"):
                break
        self._drop_old_files()
        files = self.fetch_attachments(connection, ctx, progress)
        now = datetime.now(UTC).isoformat()
        self.set_meta(**{LAST_SYNC: now, LAST_CONTACT: now})
        return SyncResult(total, files, replaced)

    def fetch_attachments(self, connection: Any, ctx: AuthContext, progress: ProgressFn | None = None,
                          now: datetime | None = None) -> int:
        """Prilozi koji nedostaju – samo otvorenih i novijih reklamacija (ADR-033)."""
        from reklamacije.core.complaints.status import FINAL
        from reklamacije.core.complaints.video import is_video

        att = self.store.attachments
        assert att is not None
        have = att.ids()
        since = (now or datetime.now(UTC)) - timedelta(days=RECENT_DAYS)
        with self.store.session() as s:
            docs = s.execute(
                select(ComplaintDocument.id, ComplaintDocument.blob_id, ComplaintDocument.filename)
                .join(Complaint, Complaint.id == ComplaintDocument.complaint_id)
                .where(ComplaintDocument.removed_at.is_(None),
                       (Complaint.status.not_in([f.value for f in FINAL])) | (Complaint.received_at >= since))
            ).all()
            logos = s.execute(select(BusinessEntity.id, BusinessEntity.logo_ref)
                              .where(BusinessEntity.logo_ref.is_not(None))).all()
        missing = [(d, b) for d, b, name in docs if b not in have and not is_video(name)]  # snimak tek kad se otvori
        todo = len({b for _d, b in missing})
        n = 0
        for doc_id, blob_id in missing:
            if blob_id not in have:
                try:
                    _name, data = connection.services["complaints"].open_attachment(ctx, doc_id)
                except AuthenticationError:
                    raise
                except (DomainError, RuntimeError) as exc:  # jedan neispravan prilog ne zaustavlja ostale; probaće se opet
                    log.warning("Prilog nije preuzet sa servera: %s", type(exc).__name__)
                    continue
                att.put_with_id(blob_id, data)
                have.add(blob_id)
                n += 1
                if progress is not None:
                    progress(SyncProgress("prilozi", n, todo))
        for entity_id, ref in logos:
            blob_id = uuid.UUID(ref)
            if blob_id not in have:
                try:
                    data = connection.services["org"].get_logo(ctx, entity_id)
                except AuthenticationError:
                    raise
                except (DomainError, RuntimeError) as exc:
                    log.warning("Logo nije preuzet sa servera: %s", type(exc).__name__)
                    continue
                if data:
                    att.put_with_id(blob_id, data)
                    have.add(blob_id)
                    n += 1
        return n
