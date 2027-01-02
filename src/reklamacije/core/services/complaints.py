"""Reklamacije: unos (B2C/B2B), statusi, zakonski događaji, prilozi, pretraga."""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import Select, and_, func, or_, select
from sqlalchemy.orm import Session

from reklamacije.core.contact import sort_contact
from reklamacije.core.complaints import checks
from reklamacije.core.complaints.messages import MAX_TEXT
from reklamacije.core.complaints.replies import BLANK
from reklamacije.core.complaints.enums import (
    ConsumerRequest, Decision, DeliveryMethod, GoodsCategory, Module, ReceiptMethod,
)
from reklamacije.core.complaints.lists import known
from reklamacije.core.complaints.serials import display_serials, normalize_serials
from reklamacije.core.complaints.status import DECISIONS, FINAL, LABELS, Status, ensure_transition
from reklamacije.core.errors import (
    ConflictError, DomainError, NotFound, NumberTaken, PermissionDenied, ValidationError,
)
from reklamacije.core.security.permissions import Action, AuthContext
from reklamacije.core.services import audit, deadlines, numbering
from reklamacije.core.services.base import ServiceBase
from reklamacije.core.text import contains
from reklamacije.infrastructure.database.attachments import AttachmentError
from reklamacije.infrastructure.database.models import (
    AuditLog, BusinessEntity, Complaint, ComplaintDeadline, ComplaintDocument, ComplaintItem,
    ComplaintStatusHistory, Customer, NumberingSequence, Product, Store, TenantUser, User, new_id,
)

MAX_ATTACHMENT = 50 * 1024 * 1024
SNAP_ENTITY = ("name", "full_name", "pib", "maticni_broj", "address", "city", "postal_code",
               "phone", "email", "website", "responsible_person")
SNAP_STORE = ("name", "code", "address", "city", "postal_code", "phone", "email", "responsible_person")
SNAP_CUSTOMER = ("name", "address", "city", "postal_code", "phone", "email", "pib", "maticni_broj",
                 "contact_person")


class ComplaintSaveError(DomainError):
    """Reklamacija NIJE sačuvana."""


@dataclass
class AttachmentInput:
    filename: str
    data: bytes
    kind: str = "dokument"  # foto | racun | dokument
    mime_type: str = "application/octet-stream"


@dataclass
class ItemInput:
    name: str
    code: str = ""
    serial_number: str = ""
    quantity: Decimal = Decimal(1)
    price: Decimal | None = None
    purchase_price: Decimal | None = None
    defect_description: str = ""
    product_id: uuid.UUID | None = None


@dataclass
class ConsumerData:
    name: str
    address: str = ""
    city: str = ""
    postal_code: str = ""
    phone: str = ""
    email: str = ""

    def __post_init__(self) -> None:  # e-mail upisan u polje za telefon (ili obrnuto) – na svoje mesto
        self.phone, self.email = sort_contact(self.phone, self.email)


@dataclass
class B2CInput:
    store_id: uuid.UUID
    consumer: ConsumerData
    items: list[ItemInput]
    received_at: datetime
    receipt_method: ReceiptMethod = ReceiptMethod.LICNO
    proof_of_purchase: str = ""
    purchase_date: date | None = None
    goods_category: GoodsCategory = GoodsCategory.OSTALO
    defect_description: str = ""
    consumer_statement: str = ""
    consumer_request: ConsumerRequest | None = None
    consumer_request_note: str = ""
    employee_note: str = ""
    resolved_on_receipt: bool = False
    attachments: list[AttachmentInput] = field(default_factory=list)


@dataclass(frozen=True)
class DeviceEntry:
    """Podaci računara prodavnice uz reklamaciju kojoj je on dodelio broj, i bez veze (ADR-045)."""
    complaint_id: uuid.UUID
    number: int | None          # None – server dodeljuje nov broj
    number_display: str
    created_at: datetime
    author_id: uuid.UUID        # ko je uneo (šalje je možda drugi korisnik istog računara)
    seller: str | None = None
    told: bool = True           # broj je već saopšten kupcu
    receipt_at: datetime | None = None         # potvrda o prijemu izdata bez veze
    receipt: AttachmentInput | None = None     # i njena kopija


@dataclass
class B2BInput:
    business_entity_id: uuid.UUID
    partner_id: uuid.UUID
    items: list[ItemInput]
    received_at: datetime
    invoice_number: str = ""
    delivery_note_number: str = ""
    delivery_date: date | None = None
    defect_description: str = ""
    employee_note: str = ""
    goods_category: GoodsCategory = GoodsCategory.OSTALO
    agreed_response_days: int | None = None  # None = preuzima se od partnera
    agreed_resolution_days: int | None = None
    attachments: list[AttachmentInput] = field(default_factory=list)


DELETED_NOTE = "Obrisan artikal: "
REASON_MARK = "Razlog: "


def _describe(row: Any) -> str:
    what = row.name + (f", šifra {row.code}" if row.code else "") + f", kol. {row.quantity.normalize():f}"
    if row.serial_number:
        what += f", ser. br. {display_serials(row.serial_number)}"
    return what


@dataclass(frozen=True)
class DeletedItem:
    item: Any                 # models.ComplaintItem (deleted_at = vreme brisanja)
    deleted_by: str           # ime korisnika koji je obrisao
    reason: str


@dataclass
class SaveResult:
    complaint_id: uuid.UUID
    number: str
    warnings: list[str]


@dataclass
class SearchFilter:
    business_entity_id: uuid.UUID | None = None
    module: Module | None = None
    store_id: uuid.UUID | None = None
    text: str = ""
    year: int | None = None  # godina broja reklamacije (numeracija kreće od 1 svake godine)
    statuses: list[Status] = field(default_factory=list)
    received_from: date | None = None
    received_to: date | None = None
    purchase_from: date | None = None
    purchase_to: date | None = None
    overdue_only: bool = False
    due_within_days: int | None = None
    sort: str = "received_desc"  # ključ iz SORTS
    page: int = 1
    page_size: int = 50


@dataclass(frozen=True)
class ComplaintRow:
    """Red tabele reklamacija (bez dodatnih upita po redu)."""

    id: uuid.UUID
    number: str
    module: str
    status: str
    received_at: datetime
    customer: str
    store: str
    first_item: str
    response_due: date | None
    resolution_due: date | None
    response_done: bool
    resolution_done: bool
    version: int


def _snap(obj: object, keys: tuple[str, ...]) -> dict[str, Any]:
    return {k: getattr(obj, k) for k in keys}


def request_warnings(request: ConsumerRequest | None, purchase: date | None, received: date,
                     note: str) -> list[str]:
    """Upozorenja prema čl. 56–57 ZZP 35/2026 (ne zabranjuje unos)."""
    w: list[str] = []
    if request is ConsumerRequest.DRUGO and not note.strip():
        raise ValidationError("Za zahtev „Drugo“ obrazloženje je obavezno.")
    if request in (ConsumerRequest.UMANJENJE_CENE, ConsumerRequest.RASKID_UGOVORA):
        within_30 = purchase is not None and (received - purchase).days <= 30
        if checks.six_months_old_law(purchase, received):
            w.append("Roba je kupljena pre 02.08.2026. i nije prošlo šest meseci. Zato važe prava iz ranijeg zakona: kupac može "
                     "odmah da bira umanjenje cene ili raskid. Ne odbijajte zahtev zato što je prošlo 30 dana.")
        elif not within_30:
            w.append("Prema čl. 56–57 ZZP, umanjenje cene ili raskid ugovora po pravilu sledi tek ako "
                     "opravka ili zamena nisu moguće ili nisu uspele, osim kada se nesaobraznost pojavi "
                     "u roku od 30 dana od isporuke. Proverite okolnosti.")
    return w


def required_b2c(d: "B2CInput") -> None:
    """Obavezni podaci B2C reklamacije (odluka vlasnika, ADR-025). U formi su označeni zvezdicom."""
    missing = [label for label, ok in (
        ("ime i prezime kupca", d.consumer.name.strip()),
        ("kontakt kupca (telefon ili e-mail)", d.consumer.phone.strip() or d.consumer.email.strip()),
        ("račun / dokaz kupovine", d.proof_of_purchase.strip()),
        ("datum kupovine", d.purchase_date is not None),
        ("zahtev potrošača", d.consumer_request is not None),
        ("opis nedostatka", d.defect_description.strip()),
    ) if not ok]
    if missing:
        raise ValidationError("Popunite obavezna polja: " + ", ".join(missing) + ".")


def required_response(module: str, decision: Decision | None, reason: str, proposal: str) -> None:
    """Šta odgovor mora da sadrži: obrazloženje odbijanja (svi), a B2C i odluku i predlog (čl. 63 st. 9)."""
    if BLANK in reason or BLANK in proposal:
        raise ValidationError(f"Dopunite tekst na mestu označenom crtama ({BLANK}).")
    if decision in (Decision.ODBIJENA, Decision.DELIMICNO) and not reason.strip():
        raise ValidationError("Kada reklamacija nije u potpunosti prihvaćena, obrazloženje je obavezno.")
    if module != Module.B2C.value:
        return
    if decision is None:
        raise ValidationError("Izaberite odluku: da li se reklamacija prihvata.")
    checks.check_rejection(module, decision, reason)
    if decision is not Decision.ODBIJENA and not proposal.strip():
        raise ValidationError("Upišite predlog: kako će reklamacija biti rešena i do kada.")


def with_refund_receipt(method: str, receipt: str) -> str:
    """Broj fiskalnog računa „refundacija“ upisuje se uz način rešavanja (bez posebne kolone)."""
    method, receipt = method.strip(), receipt.strip()
    if not method or not receipt or receipt in method:
        return method
    return f"{method}\nRačun refundacije: {receipt}"


def required_b2b(d: "B2BInput") -> None:
    if not d.defect_description.strip():
        raise ValidationError("Popunite obavezna polja: opis nedostatka.")


class ComplaintService(ServiceBase):
    prepare: Callable[[AttachmentInput], AttachmentInput] | None = None  # server: HEIC → JPEG (ADR-063)

    # ------------------------------------------------------------------ pomoćne
    def _tid(self, ctx: AuthContext) -> uuid.UUID:
        if ctx.tenant_id is None:
            raise ValidationError("Izaberite firmu.")
        return ctx.tenant_id

    def _load(self, s: Session, ctx: AuthContext, complaint_id: uuid.UUID, action: Action) -> Complaint:
        # izmena zaključava red: druga istovremena izmena čeka, pa vidi novu verziju. ``key_share`` – ne smeta upisima koji
        # samo pokazuju na reklamaciju (rokovi, obaveštenja); SQLite ovo ne koristi
        lock = None if action is Action.VIEW else {"key_share": True}
        c = s.get(Complaint, complaint_id, with_for_update=lock)
        if c is None or c.tenant_id != ctx.tenant_id:
            raise NotFound("Reklamacija nije pronađena.")
        ctx.require(action, business_entity_id=c.business_entity_id, store_id=c.store_id,
                    module=c.module, now=self.clock())
        return c

    def _validate_items(self, items: list[ItemInput]) -> None:
        if not items:
            raise ValidationError("Reklamacija mora imati najmanje jedan artikal.")
        for it in items:
            if not it.name.strip():
                raise ValidationError("Naziv artikla je obavezan.")
            if it.quantity <= 0:
                raise ValidationError("Količina mora biti veća od nule.")
            if it.price is not None and it.price < 0:
                raise ValidationError("Cena ne može biti negativna.")
            it.serial_number = normalize_serials(it.serial_number, it.quantity)

    def _store_blobs(self, attachments: list[AttachmentInput]) -> list[tuple[AttachmentInput, uuid.UUID, str, int]]:
        out = []
        for a in attachments:
            if not a.data:
                raise ValidationError(f"Prilog „{a.filename}“ je prazan.")
            if len(a.data) > MAX_ATTACHMENT:
                raise ValidationError(f"Prilog „{a.filename}“ je veći od 50 MB.")
            if self.prepare is not None:
                a = self.prepare(a)
            try:
                blob_id, digest, size = self.blobs.put(a.data)
            except AttachmentError as exc:
                raise ComplaintSaveError(f"Reklamacija NIJE sačuvana: prilog „{a.filename}“ nije "
                                         f"sačuvan ({exc}).") from exc
            out.append((a, blob_id, digest, size))
        return out

    def _add_docs(self, s: Session, c: Complaint, blobs: list[tuple[AttachmentInput, uuid.UUID, str, int]],
                  user: uuid.UUID) -> None:
        for a, blob_id, digest, size in blobs:
            s.add(ComplaintDocument(tenant_id=c.tenant_id, complaint_id=c.id, kind=a.kind,
                                    filename=a.filename[:255], mime_type=a.mime_type, size=size,
                                    sha256=digest, blob_id=blob_id, created_by=user))

    @staticmethod
    def _product_of(s: Session, c: Complaint, product_id: uuid.UUID | None) -> uuid.UUID | None:
        """Veza sa šifarnikom samo ako je artikal te firme ili zajednički (ADR-042); naziv i šifra ostaju upisani."""
        p = s.get(Product, product_id) if product_id else None
        ok = p is not None and p.tenant_id == c.tenant_id and p.business_entity_id in (None, c.business_entity_id)
        return product_id if ok else None

    def _finish_create(self, s: Session, ctx: AuthContext, c: Complaint, items: list[ItemInput],
                       blobs: list, warnings: list[str],  # noqa: ANN001
                       entry: DeviceEntry | None = None, sender: uuid.UUID | None = None) -> SaveResult:
        tid = c.tenant_id
        for it in items:
            s.add(ComplaintItem(tenant_id=tid, complaint_id=c.id, product_id=self._product_of(s, c, it.product_id),
                                name=it.name.strip(), code=it.code, serial_number=it.serial_number,
                                quantity=it.quantity, price=it.price, purchase_price=it.purchase_price,
                                defect_description=it.defect_description, created_by=ctx.user_id))
        self._add_docs(s, c, blobs, ctx.user_id)
        self._require_seller(s, ctx)
        c.seller_name = ctx.seller
        s.add(ComplaintStatusHistory(tenant_id=tid, complaint_id=c.id, from_status=None,
                                     to_status=c.status, user_id=ctx.user_id,
                                     changed_at=min(entry.created_at, self.clock()) if entry else self.clock(),
                                     seller_name=ctx.seller))
        s.flush()
        warnings.extend(deadlines.recompute(s, c))
        details: dict[str, Any] = {"broj": c.number_display, "modul": c.module, "prilozi": len(blobs)}
        if entry is not None:
            details |= {"uneo": str(ctx.user_id), "uneto": entry.created_at.isoformat(), "racunar": True}
        if ctx.extra.get("veb"):
            details["veb"] = True
        audit.record(s, self.clock(), user_id=sender or ctx.user_id, tenant_id=tid, action="reklamacija.kreirana",
                     object_type="complaint", object_id=c.id, details=details)
        return SaveResult(c.id, c.number_display, warnings)

    def _save(self, fn) -> SaveResult:  # noqa: ANN001
        """Ako upis u glavnu bazu ne uspe, reklamacija se NE prijavljuje kao sačuvana."""
        try:
            return fn()
        except DomainError:
            raise
        except Exception as exc:
            raise ComplaintSaveError(f"Reklamacija NIJE sačuvana zbog greške pri upisu: "
                                     f"{type(exc).__name__}.") from exc

    # ------------------------------------------------------------------ unos
    def create_b2c(self, ctx: AuthContext, d: B2CInput) -> SaveResult:
        return self._create_b2c(ctx, d, None)

    def create_from_web(self, ctx: AuthContext, d: B2CInput, complaint_id: uuid.UUID) -> SaveResult:
        """Unos iz pregledača (ADR-051). Oznaku daje pregledač: ponovljeno slanje posle prekida veze vraća već
        sačuvanu reklamaciju. Samo za server – nije dostupno programima kao radnja servisa."""
        return self._once(ctx, complaint_id, d, lambda: self._create_b2c(ctx, d, None, own_id=complaint_id))

    def create_b2b_from_web(self, ctx: AuthContext, d: B2BInput, complaint_id: uuid.UUID) -> SaveResult:
        """Isto za B2B (ADR-052)."""
        return self._once(ctx, complaint_id, d, lambda: self._create_b2b(ctx, d, complaint_id))

    def _once(self, ctx: AuthContext, complaint_id: uuid.UUID, d: B2CInput | B2BInput,
              create: Callable[[], SaveResult]) -> SaveResult:
        if (old := self._already(ctx, complaint_id, d)) is not None:
            return old
        try:
            return create()
        except ComplaintSaveError:  # možda je isto slanje stiglo dvaput u isto vreme, a prvo je upravo sačuvano
            if (old := self._already(ctx, complaint_id, d)) is None:
                raise
            return old

    def _already(self, ctx: AuthContext, complaint_id: uuid.UUID, d: B2CInput | B2BInput) -> SaveResult | None:
        with self.store.session() as s:
            old = s.get(Complaint, complaint_id)
            if old is None:
                return None
            same = old.store_id == d.store_id if isinstance(d, B2CInput) else (
                old.module == "B2B" and old.business_entity_id == d.business_entity_id)
            if old.tenant_id != self._tid(ctx) or not same or old.created_by != ctx.user_id:
                raise ConflictError("Reklamacija sa ovom oznakom već postoji.")
            return SaveResult(old.id, old.number_display, ["Reklamacija je sačuvana već pri prvom slanju. Ako ste posle toga nešto "
                                                          "promenili ili dodali, to nije upisano: otvorite reklamaciju i proverite."])

    def receive_b2c(self, ctx: AuthContext, d: B2CInput, entry: DeviceEntry) -> SaveResult:
        """Reklamacija kojoj je broj dodelio računar prodavnice (ADR-045). Ponovljeno slanje iste
        reklamacije (prekid veze pre odgovora) ne pravi drugu – vraća već sačuvanu."""
        tid = self._tid(ctx)
        with self.store.session() as s:
            old = s.get(Complaint, entry.complaint_id)
            if old is not None:
                if old.tenant_id != tid or old.store_id != d.store_id:
                    raise ConflictError("Reklamacija sa ovom oznakom već postoji.")
                ctx.require(Action.CREATE, business_entity_id=old.business_entity_id, store_id=old.store_id,
                            module="B2C")
                return SaveResult(old.id, old.number_display, [])
            if s.scalar(select(TenantUser.id).where(TenantUser.tenant_id == tid,
                                                    TenantUser.user_id == entry.author_id)) is None:
                raise ValidationError("Korisnik koji je uneo reklamaciju nije u ovoj firmi.")
        if entry.number is not None:
            shown = entry.number_display
            if entry.number < 1 or not 0 < len(shown) <= 60 or not shown.isprintable() or str(entry.number) not in shown:
                raise ValidationError("Neispravan broj reklamacije.")
        return self._create_b2c(ctx, d, entry)

    def show_unsent(self, ctx: AuthContext, d: B2CInput, entry: DeviceEntry) -> SaveResult:
        """Samo za lokalnu kopiju računara: prikaz reklamacije koju server još nema. Redni broj se upisuje
        kao negativan, pa ne smeta ako sa servera stigne druga reklamacija sa istim brojem; prikazani broj
        je onaj koji kupac ima."""
        return self._create_b2c(ctx, d, replace(entry, told=True), unsent=True)

    def note_discarded(self, ctx: AuthContext, store_id: uuid.UUID, number: str, reason: str) -> None:
        """Administrator je sa računara uklonio reklamaciju koja nije poslata – ostaje trag u evidenciji."""
        tid = self._tid(ctx)
        ctx.require(Action.MANAGE_ORG)
        if not reason.strip():
            raise ValidationError("Upišite razlog.")
        with self.store.session() as s, s.begin():
            st = s.get(Store, store_id)
            if st is None or st.tenant_id != tid:
                raise NotFound("Prodavnica nije pronađena.")
            audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=tid, action="reklamacija.neposlata_uklonjena",
                         object_type="store", object_id=store_id,
                         details={"broj": number[:60], "razlog": reason.strip()[:200]})

    @staticmethod
    def _require_device(ctx: AuthContext, st: Store) -> None:
        """Prodavnica sa određenim računarom: iz programa nove reklamacije unosi samo on (brojevi se ne ponavljaju).
        Veb sme uvek, npr. kada računar ne radi (ADR-051) – broj daje server."""
        if ctx.extra.get("veb"):
            return
        if st.device_id is not None and ctx.extra.get("uredjaj") != st.device_id.hex:
            raise ValidationError(f"Nove reklamacije za prodavnicu „{st.name}“ unosi samo računar "
                                  f"„{st.device_name or 'određen za nju'}“. Računar određuje administrator: "
                                  "Organizacija → Računar za unos.")

    def _create_b2c(self, ctx: AuthContext, d: B2CInput, entry: DeviceEntry | None, *,
                    unsent: bool = False, own_id: uuid.UUID | None = None) -> SaveResult:
        tid = self._tid(ctx)
        told = entry is not None and entry.told
        required_b2c(d)
        if entry is None:
            checks.check_entry(d.receipt_method, d.resolved_on_receipt, d.purchase_date, d.received_at.date())
        d = replace(d, goods_category=known(GoodsCategory, d.goods_category, "Vrsta robe"),
                    receipt_method=known(ReceiptMethod, d.receipt_method, "Način prijema"),
                    consumer_request=known(ConsumerRequest, d.consumer_request, "Zahtev potrošača"))
        self._validate_items(d.items)
        warnings = request_warnings(d.consumer_request, d.purchase_date, d.received_at.date(),
                                    d.consumer_request_note)
        with self.store.session() as s:
            store = s.get(Store, d.store_id)
            if store is None or store.tenant_id != tid:
                raise NotFound("Prodavnica nije pronađena.")
            if not store.is_active and not told:  # već primljena reklamacija se ne odbija
                raise ValidationError("Prodavnica nije aktivna.")
            if not told:
                self._require_device(ctx, store)
        ctx.require(Action.CREATE, business_entity_id=store.business_entity_id, store_id=store.id,
                    module="B2C")
        receipt = [entry.receipt] if entry is not None and entry.receipt is not None else []
        blobs = self._store_blobs([*d.attachments, *receipt])
        sender = ctx.user_id
        if entry is not None:  # upisuje se ko je uneo; ko je poslao ostaje u evidenciji
            extra = {k: v for k, v in ctx.extra.items() if k != "prodavac"}
            ctx = replace(ctx, user_id=entry.author_id,
                          extra=extra | ({"prodavac": entry.seller[:200]} if entry.seller else {}))

        def tx() -> SaveResult:
            with self.store.session() as s, s.begin():
                seq = numbering.sequence_for(s, tid, "B2C", store.business_entity_id, d.store_id)
                year = d.received_at.year
                numbering.lock(s, seq.id)  # pre čitanja računara prodavnice: administrator ga menja pod istom bravom
                st = s.get(Store, d.store_id, populate_existing=True)
                assert st is not None
                if not told:
                    self._require_device(ctx, st)
                ent = s.get(BusinessEntity, st.business_entity_id)
                assert ent is not None
                note = ""
                cust = Customer(tenant_id=tid, kind="person", created_by=ctx.user_id, **d.consumer.__dict__)
                s.add(cust)
                s.flush()
                if entry is None or entry.number is None:
                    num, display = numbering.allocate(s, seq.id, year)
                elif unsent:
                    num, display = -entry.number, entry.number_display
                else:
                    elsewhere = st.device_id is not None and ctx.extra.get("uredjaj") != st.device_id.hex
                    num, display = entry.number, entry.number_display
                    try:
                        numbering.take(s, seq.id, year, entry.number, fresh=not told, reserved_only=elsewhere)
                    except NumberTaken:
                        if not told or elsewhere or not self._taken_from_web(s, seq, year, entry.number):
                            raise
                        # isti broj sa oznakom: kupac ga ima na papiru, a niz ostaje bez rupa. Redni broj je
                        # negativan (jedinstven u bazi, i u kopijama starijih programa; red u spisku je isti)
                        num, display = -entry.number, f"{entry.number_display[:58]}-A"
                        note = (f"Na potvrdi izdatoj bez veze je broj {entry.number_display}. Isti broj je u "
                                f"međuvremenu dobila reklamacija uneta preko veba, pa je ova upisana kao {display}.")
                c = Complaint(
                    id=entry.complaint_id if entry is not None else own_id or new_id(),
                    receipt_confirmation_at=entry.receipt_at if entry is not None else None,
                    tenant_id=tid, business_entity_id=ent.id, store_id=st.id, customer_id=cust.id,
                    sequence_id=seq.id, module="B2C", number=num, number_year=year,
                    number_display=display, status=Status.PRIMLJENA, received_at=d.received_at,
                    receipt_method=d.receipt_method, proof_of_purchase=d.proof_of_purchase,
                    purchase_date=d.purchase_date, goods_category=d.goods_category,
                    defect_description=d.defect_description, consumer_statement=d.consumer_statement,
                    consumer_request=d.consumer_request, consumer_request_note=d.consumer_request_note,
                    employee_note="\n".join(x for x in (d.employee_note, note) if x), resolved_on_receipt=d.resolved_on_receipt,
                    entity_snapshot=_snap(ent, SNAP_ENTITY), store_snapshot=_snap(st, SNAP_STORE),
                    customer_snapshot=_snap(cust, SNAP_CUSTOMER), created_by=ctx.user_id)
                s.add(c)
                s.flush()
                return self._finish_create(s, ctx, c, d.items, blobs, warnings, entry, sender)

        return self._save(tx)

    @staticmethod
    def _taken_from_web(s: Session, seq: NumberingSequence, year: int, number: int) -> bool:
        """Broj ima reklamacija uneta preko veba, a oznaka „-A“ je još slobodna."""
        q = select(Complaint.id).where(Complaint.sequence_id == seq.id)
        if seq.yearly_reset:
            q = q.where(Complaint.number_year == year)
        holder = s.scalar(q.where(Complaint.number == number))
        if holder is None or s.scalar(q.where(Complaint.number == -number)) is not None:
            return False
        made = s.scalar(select(AuditLog.details).where(
            AuditLog.object_type == "complaint", AuditLog.object_id == str(holder),
            AuditLog.action == "reklamacija.kreirana").limit(1))
        return bool(made and made.get("veb"))

    def create_b2b(self, ctx: AuthContext, d: B2BInput) -> SaveResult:
        return self._create_b2b(ctx, d, None)

    def _create_b2b(self, ctx: AuthContext, d: B2BInput, own_id: uuid.UUID | None) -> SaveResult:
        tid = self._tid(ctx)
        required_b2b(d)
        d = replace(d, goods_category=known(GoodsCategory, d.goods_category, "Vrsta robe"))
        self._validate_items(d.items)
        ctx.require(Action.CREATE, business_entity_id=d.business_entity_id, module="B2B")
        with self.store.session() as s:
            ent = s.get(BusinessEntity, d.business_entity_id)
            partner = s.get(Customer, d.partner_id)
            if ent is None or ent.tenant_id != tid:
                raise NotFound("Pravno lice nije pronađeno.")
            if partner is None or partner.tenant_id != tid or partner.kind != "company":
                raise NotFound("Poslovni partner nije pronađen.")
            if partner.business_entity_id not in (None, ent.id):
                raise ValidationError("Ovaj poslovni partner pripada drugoj firmi. Izaberite partnera ove firme ili "
                                      "ga unesite za nju.")
        blobs = self._store_blobs(d.attachments)

        def tx() -> SaveResult:
            with self.store.session() as s, s.begin():
                e = s.get(BusinessEntity, d.business_entity_id)
                p = s.get(Customer, d.partner_id)
                assert e is not None and p is not None
                seq = numbering.sequence_for(s, tid, "B2B", e.id, None)
                year = d.received_at.year
                num, display = numbering.allocate(s, seq.id, year)
                c = Complaint(
                    id=own_id or new_id(), tenant_id=tid, business_entity_id=e.id, store_id=None, customer_id=p.id,
                    sequence_id=seq.id, module="B2B", number=num, number_year=year,
                    number_display=display, status=Status.PRIMLJENA, received_at=d.received_at,
                    receipt_method=ReceiptMethod.PISANO, goods_category=d.goods_category,
                    defect_description=d.defect_description, employee_note=d.employee_note,
                    invoice_number=d.invoice_number, delivery_note_number=d.delivery_note_number,
                    delivery_date=d.delivery_date, contract_terms=p.contract_terms,
                    agreed_response_days=d.agreed_response_days or p.agreed_response_days,
                    agreed_resolution_days=d.agreed_resolution_days or p.agreed_resolution_days,
                    agreed_day_type=p.agreed_day_type, entity_snapshot=_snap(e, SNAP_ENTITY),
                    store_snapshot=None, customer_snapshot=_snap(p, SNAP_CUSTOMER),
                    created_by=ctx.user_id)
                s.add(c)
                s.flush()
                return self._finish_create(s, ctx, c, d.items, blobs, [])

        return self._save(tx)

    # ------------------------------------------------------------------ statusi i zakonski događaji
    def _bump(self, c: Complaint, ctx: AuthContext, expected_version: int | None) -> None:
        if expected_version is not None and c.version != expected_version:
            raise ConflictError("Reklamaciju je u međuvremenu izmenio drugi korisnik. Osvežite prikaz.")
        c.version += 1
        c.updated_by = ctx.user_id

    def change_status(self, ctx: AuthContext, complaint_id: uuid.UUID, new: Status, note: str = "",
                      expected_version: int | None = None) -> None:
        action = (Action.APPROVE if new in DECISIONS else
                  Action.DELETE if new is Status.STORNIRANA else Action.EDIT)
        with self.store.session() as s, s.begin():
            c = self._load(s, ctx, complaint_id, action)
            old = Status(c.status)
            ensure_transition(old, new)
            if new is Status.STORNIRANA and not note.strip():
                raise ValidationError("Za storniranje je obavezno obrazloženje.")
            if new is Status.ZATVORENA:
                checks.check_closing(c)
            decision = DECISIONS.get(new)
            if decision is not None:
                checks.check_decision(c, decision)
            if new is Status.CEKA_REALIZACIJU and not c.decision:
                raise ValidationError("Odluka još nije doneta. Prvo izaberite status „Prihvaćena“ ili „Delimično prihvaćena“.")
            if new is Status.CEKA_REALIZACIJU and c.decision == Decision.ODBIJENA:
                raise ValidationError("Reklamacija je odbijena, pa nema šta da se realizuje. Ako je odluka promenjena, prvo izmenite "
                                      "odgovor (dugme „Odgovor…“).")
            self._require_seller(s, ctx)
            self._bump(c, ctx, expected_version)
            c.status = new
            if decision is not None:
                c.decision = decision.value
            s.add(ComplaintStatusHistory(tenant_id=c.tenant_id, complaint_id=c.id, from_status=old,
                                         to_status=new, user_id=ctx.user_id, note=note, seller_name=ctx.seller,
                                         changed_at=self.clock()))
            deadlines.recompute(s, c)
            audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=c.tenant_id,
                         action="reklamacija.status", object_type="complaint", object_id=c.id,
                         details={"staro": old.value, "novo": new.value})

    def send_to_inspection(self, ctx: AuthContext, complaint_id: uuid.UUID, place: str, sent_on: date,
                           note: str = "", expected_version: int | None = None) -> None:
        """Roba poslata na pregled – servis ili magacin (ADR-038); beleži se i u istoriji."""
        place = place.strip()
        if not place:
            raise ValidationError("Upišite kuda je roba poslata (npr. „Servis Elektro“ ili „Magacin“).")
        checks.not_future(sent_on, self.clock(), "Datum slanja")

        def apply(s: Session, c: Complaint) -> None:
            if c.inspection_sent_on is not None and c.inspection_returned_on is None:
                raise ValidationError("Roba je već na pregledu – prvo upišite da je vraćena.")
            if sent_on < c.received_at.date():
                raise ValidationError("Roba ne može biti poslata pre prijema reklamacije.")
            c.inspection_place, c.inspection_sent_on, c.inspection_returned_on = place[:200], sent_on, None
            text_ = f"Roba poslata na pregled: {place} ({sent_on:%d.%m.%Y})" + (f". {note.strip()}" if note.strip() else "")
            self._note(s, ctx, c, text_)

        self._event(ctx, complaint_id, "pregled_poslato", apply, expected_version)

    def inspection_returned(self, ctx: AuthContext, complaint_id: uuid.UUID, returned_on: date,
                            note: str = "", expected_version: int | None = None) -> None:
        checks.not_future(returned_on, self.clock(), "Datum povratka")

        def apply(s: Session, c: Complaint) -> None:
            if c.inspection_sent_on is None or c.inspection_returned_on is not None:
                raise ValidationError("Roba nije na pregledu.")
            if returned_on < c.inspection_sent_on:
                raise ValidationError("Datum povratka je pre datuma slanja.")
            c.inspection_returned_on = returned_on
            text_ = (f"Roba vraćena sa pregleda: {c.inspection_place} ({returned_on:%d.%m.%Y})"
                     + (f". {note.strip()}" if note.strip() else ""))
            self._note(s, ctx, c, text_)

        self._event(ctx, complaint_id, "pregled_vraceno", apply, expected_version)

    def record_message(self, ctx: AuthContext, complaint_id: uuid.UUID, text: str) -> None:
        """Zaposleni potvrđuje da je kupcu poslao poruku (ADR-059); tekst ostaje u istoriji. Nije zakonski odgovor."""
        text = text.strip()
        if not text:
            raise ValidationError("Poruka je prazna.")
        if BLANK in text:
            raise ValidationError(f"Dopunite tekst na mestu označenom crtama ({BLANK}).")
        if len(text) > MAX_TEXT:
            raise ValidationError(f"Poruka je predugačka (najviše {MAX_TEXT} znakova).")
        self._event(ctx, complaint_id, "poruka_kupcu", lambda s, c: self._note(s, ctx, c, f"Poruka poslata kupcu: {text}"))

    @staticmethod
    def _require_seller(s: Session, ctx: AuthContext) -> None:
        """Nalog prodavnice (ADR-038): bez izabranog prodavca nema unosa ni promene statusa."""
        if ctx.seller:
            return
        from reklamacije.core.services.users import parse_sellers

        raw = s.scalar(select(TenantUser.sellers).where(TenantUser.tenant_id == ctx.tenant_id,
                                                        TenantUser.user_id == ctx.user_id))
        if parse_sellers(raw):
            raise ValidationError("Izaberite prodavca koji radi (dugme „Promeni prodavca“ levo dole).")

    def _note(self, s: Session, ctx: AuthContext, c: Complaint, text_: str) -> None:
        self._require_seller(s, ctx)
        s.add(ComplaintStatusHistory(tenant_id=c.tenant_id, complaint_id=c.id, from_status=c.status,
                                     to_status=c.status, user_id=ctx.user_id, changed_at=self.clock(),
                                     note=text_[:2000], seller_name=ctx.seller))

    def record_receipt_confirmation(self, ctx: AuthContext, complaint_id: uuid.UUID, at: datetime) -> None:
        self._event(ctx, complaint_id, "potvrda_prijema", lambda s, c: setattr(c, "receipt_confirmation_at", at))

    def record_response(self, ctx: AuthContext, complaint_id: uuid.UUID, *, sent_on: date,
                        delivered_on: date | None, decision_reason: str = "",
                        proposed_resolution: str = "", decision: Decision | None = None,
                        delivery_method: DeliveryMethod | None = None,
                        expected_version: int | None = None) -> None:
        def apply(s: Session, c: Complaint) -> None:
            checks.not_future(sent_on, self.clock(), "Datum slanja odgovora")
            checks.not_future(delivered_on, self.clock(), "Datum prijema odgovora")
            checks.not_before_receipt(sent_on, c, "Datum slanja odgovora")
            if delivered_on and delivered_on < sent_on:
                raise ValidationError("Datum prijema odgovora ne može biti pre datuma slanja.")
            required_response(c.module, decision, decision_reason, proposed_resolution)
            value = decision.value if decision else None
            if value != c.decision and not ctx.can(Action.APPROVE, business_entity_id=c.business_entity_id, store_id=c.store_id,
                                                   module=c.module, now=self.clock()):
                raise PermissionDenied("Odluku o reklamaciji donosi zaposleni koji ima pravo „Odluka“. Kada je on upiše, možete da "
                                       "upišete odgovor sa tom odlukom.")
            decided = DECISIONS.get(Status(c.status))
            if decided is not None and decision is not decided:
                raise ValidationError(f"Status reklamacije je „{LABELS[Status(c.status)]}“, a u odgovoru je drugačija odluka. Ako se "
                                      "odluka menja, prvo izaberite status „Čeka se izjašnjenje potrošača“, zatim izmenite "
                                      "odgovor, pa izaberite novi status.")
            if c.status in (Status.CEKA_REALIZACIJU, Status.REALIZOVANA) and decision in (None, Decision.ODBIJENA):
                raise ValidationError(f"Status reklamacije je „{LABELS[Status(c.status)]}“, pa odluka ne može da bude odbijena ni prazna. "
                                      "Ako dogovoreno nije moguće, izaberite „Delimično prihvaćena“ i predložite drugo rešenje.")
            if c.consumer_agreed is not None and (value != c.decision
                                                  or proposed_resolution.split() != c.proposed_resolution.split()):
                self._note(s, ctx, c, f"Odgovor je promenjen, pa ranije izjašnjenje kupca ({'saglasan' if c.consumer_agreed else 'nije saglasan'}, "
                                      f"{c.consumer_reply_received_at:%d.%m.%Y}) više ne važi. Potrebno je novo.")
                c.consumer_reply_received_at = c.consumer_agreed = None
            if c.consumer_reply_received_at and (delivered_on is None or c.consumer_reply_received_at < delivered_on):
                raise ValidationError(f"Upisano je da se kupac izjasnio {c.consumer_reply_received_at:%d.%m.%Y}, a to ne može biti pre prijema "
                                      "odgovora. Proverite datum prijema odgovora ili prvo ispravite datum izjašnjenja.")
            c.response_sent_at, c.response_delivered_at = sent_on, delivered_on
            c.decision_reason, c.proposed_resolution = decision_reason, proposed_resolution
            c.decision = value
            c.response_delivery_method = delivery_method.value if delivery_method else None
        self._event(ctx, complaint_id, "odgovor_poslat", apply, expected_version)

    def record_consumer_reply(self, ctx: AuthContext, complaint_id: uuid.UUID, *, received_on: date,
                              agreed: bool, expected_version: int | None = None) -> None:
        def apply(s: Session, c: Complaint) -> None:
            if c.response_delivered_at is None:
                raise ValidationError("Prvo evidentirajte datum kada je potrošač primio odgovor.")
            if received_on < c.response_delivered_at:
                raise ValidationError("Izjašnjenje ne može biti pre prijema odgovora.")
            checks.not_future(received_on, self.clock(), "Datum izjašnjenja")
            c.consumer_reply_received_at, c.consumer_agreed = received_on, agreed
        self._event(ctx, complaint_id, "izjasnjenje_potrosaca", apply, expected_version)

    def extend_deadline(self, ctx: AuthContext, complaint_id: uuid.UUID, *, new_due: date,
                        reason: str, consent_on: date, expected_version: int | None = None) -> None:
        """Produženje roka: samo jednom i samo uz evidentiranu saglasnost potrošača (čl. 63)."""
        def apply(s: Session, c: Complaint) -> None:
            if c.extension_until is not None:
                raise ValidationError("Rok za rešavanje je već produžen. Produženje je moguće samo jednom.")
            if not reason.strip():
                raise ValidationError("Razlog produženja je obavezan.")
            cur = s.scalar(select(ComplaintDeadline.due_date).where(
                ComplaintDeadline.complaint_id == c.id, ComplaintDeadline.kind == "resavanje"))
            if cur is not None and new_due <= cur:
                raise ValidationError("Novi rok mora biti posle postojećeg roka za rešavanje.")
            checks.not_before_receipt(new_due, c, "Novi rok")  # kada ugovorenog roka nema
            checks.check_extension(c, cur, consent_on, self.clock())
            c.extension_until, c.extension_reason, c.extension_consent_at = new_due, reason, consent_on
        self._event(ctx, complaint_id, "rok_produzen", apply, expected_version)

    def resolve(self, ctx: AuthContext, complaint_id: uuid.UUID, *, resolved_on: date, method: str,
                expected_version: int | None = None) -> None:
        def apply(s: Session, c: Complaint) -> None:
            if not method.strip():
                raise ValidationError("Opišite način rešavanja reklamacije.")
            checks.not_future(resolved_on, self.clock(), "Datum rešavanja")
            checks.not_before_receipt(resolved_on, c, "Datum rešavanja")
            c.resolved_at, c.resolution_method = resolved_on, method
        self._event(ctx, complaint_id, "reklamacija_resena", apply, expected_version)

    def _event(self, ctx: AuthContext, complaint_id: uuid.UUID, name: str, apply,  # noqa: ANN001
               expected_version: int | None = None) -> None:
        with self.store.session() as s, s.begin():
            c = self._load(s, ctx, complaint_id, Action.EDIT)
            if Status(c.status) in FINAL:
                raise ValidationError("Zatvorena ili stornirana reklamacija se ne može menjati.")
            self._bump(c, ctx, expected_version)  # pre provera radnje: uz zastareo prikaz korisnik treba da ga osveži
            apply(s, c)
            deadlines.recompute(s, c)
            audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=c.tenant_id,
                         action=f"reklamacija.{name}", object_type="complaint", object_id=c.id)

    # ------------------------------------------------------------------ prilozi
    def add_attachment(self, ctx: AuthContext, complaint_id: uuid.UUID, a: AttachmentInput) -> uuid.UUID:
        return self.add_attachments(ctx, complaint_id, [a])[0]

    def add_attachments(self, ctx: AuthContext, complaint_id: uuid.UUID, files: list[AttachmentInput]) -> list[uuid.UUID]:
        """Svi prilozi u jednoj transakciji: ako jedan ne uspe, ne ostaje nijedan, pa ponovno slanje ne pravi duple."""
        def load(s: Session) -> Complaint:
            c = self._load(s, ctx, complaint_id, Action.EDIT)
            if Status(c.status) in FINAL and any(a.kind != "generisan" for a in files):  # izdat dokument sme
                raise ValidationError("Reklamacija je završena, pa se prilozi ne mogu dodati.")
            return c

        with self.store.session() as s:
            load(s)
        blobs = self._store_blobs(files)
        out = []
        with self.store.session() as s, s.begin():
            c = load(s)
            self._add_docs(s, c, blobs, ctx.user_id)
            s.flush()
            for _a, blob_id, _digest, size in blobs:
                doc_id = s.scalar(select(ComplaintDocument.id).where(ComplaintDocument.blob_id == blob_id))
                assert doc_id is not None
                audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=c.tenant_id,
                             action="prilog.dodat", object_type="complaint_document", object_id=doc_id,
                             details={"reklamacija": str(c.id), "velicina": size})
                out.append(doc_id)
        return out

    # ---- video snimci na serveru (ADR-061): sadržaj ide u delovima, van ovih servisa
    def check_can_attach(self, ctx: AuthContext, complaint_id: uuid.UUID) -> None:
        with self.store.session() as s:
            if Status(self._load(s, ctx, complaint_id, Action.EDIT).status) in FINAL:
                raise ValidationError("Reklamacija je završena, pa se prilozi ne mogu dodati.")

    def add_stored_attachment(self, ctx: AuthContext, complaint_id: uuid.UUID, a: AttachmentInput,
                              stored: tuple[uuid.UUID, str, int], details: dict[str, Any]) -> None:
        """Prilog čiji je sadržaj već u skladištu (``a.data`` je prazan)."""
        with self.store.session() as s, s.begin():
            c = self._load(s, ctx, complaint_id, Action.EDIT)
            self._add_docs(s, c, [(a, *stored)], ctx.user_id)
            s.flush()
            doc_id = s.scalar(select(ComplaintDocument.id).where(ComplaintDocument.blob_id == stored[0]))
            audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=c.tenant_id,
                         action="prilog.dodat", object_type="complaint_document", object_id=doc_id,
                         details={"reklamacija": str(c.id), "velicina": stored[2], **details})

    def attachment_info(self, ctx: AuthContext, document_id: uuid.UUID) -> tuple[str, uuid.UUID, int]:
        """Naziv, sadržaj u skladištu i veličina – uz istu proveru prava kao ``open_attachment``."""
        with self.store.session() as s:
            doc = s.get(ComplaintDocument, document_id)
            if doc is None or doc.tenant_id != ctx.tenant_id:
                raise NotFound("Prilog nije pronađen.")
            self._load(s, ctx, doc.complaint_id, Action.VIEW)
            return doc.filename, doc.blob_id, doc.size

    def remove_attachment(self, ctx: AuthContext, document_id: uuid.UUID, reason: str) -> None:
        """Uklanjanje je logičko (sadržaj ostaje u skladištu, vidljivo u istoriji)."""
        if not reason.strip():
            raise ValidationError("Razlog uklanjanja priloga je obavezan.")
        with self.store.session() as s, s.begin():
            doc = s.get(ComplaintDocument, document_id)
            if doc is None or doc.tenant_id != ctx.tenant_id:
                raise NotFound("Prilog nije pronađen.")
            if Status(self._load(s, ctx, doc.complaint_id, Action.EDIT).status) in FINAL:
                raise ValidationError("Reklamacija je završena, pa se prilozi ne mogu ukloniti.")
            doc.removed_at, doc.updated_by = self.clock(), ctx.user_id
            audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=doc.tenant_id,
                         action="prilog.uklonjen", object_type="complaint_document", object_id=doc.id,
                         details={"razlog": reason[:200]})

    def open_attachment(self, ctx: AuthContext, document_id: uuid.UUID) -> tuple[str, bytes]:
        with self.store.session() as s:
            doc = s.get(ComplaintDocument, document_id)
            if doc is None or doc.tenant_id != ctx.tenant_id:
                raise NotFound("Prilog nije pronađen.")
            self._load(s, ctx, doc.complaint_id, Action.VIEW)
            name, blob_id, digest = doc.filename, doc.blob_id, doc.sha256
        data = self.blobs.get(blob_id)
        if hashlib.sha256(data).hexdigest() != digest:
            raise AttachmentError("Prilog ne odgovara zapisu u bazi (kontrolni zbir).")
        return name, data

    def verify_attachment_links(self, *, content: bool = True) -> list[str]:
        """Svaki aktivni prilog mora postojati u skladištu i biti ispravan (``content`` – čita se i ceo sadržaj)."""
        problems = []
        with self.store.session() as s:
            docs = s.execute(select(ComplaintDocument.id, ComplaintDocument.blob_id,
                                    ComplaintDocument.sha256)).all()
        stored = self.blobs.ids()
        for doc_id, blob_id, digest in docs:
            if blob_id not in stored:
                problems.append(f"prilog {doc_id}: sadržaj nedostaje u skladištu")
                continue
            if not content:
                continue
            try:
                data = self.blobs.get(blob_id)
            except AttachmentError as exc:
                problems.append(f"prilog {doc_id}: {exc}")
                continue
            if hashlib.sha256(data).hexdigest() != digest:
                problems.append(f"prilog {doc_id}: kontrolni zbir se ne poklapa")
        return problems

    def referenced_blob_ids(self) -> set[uuid.UUID]:
        """Svi prilozi u upotrebi: dokumenti reklamacija i logotipi pravnih lica."""
        with self.store.session() as s:
            refs = set(s.scalars(select(ComplaintDocument.blob_id)))
            refs |= {uuid.UUID(r) for r in s.scalars(select(BusinessEntity.logo_ref)
                                                     .where(BusinessEntity.logo_ref.is_not(None))) if r}
            return refs

    # ------------------------------------------------------------------ pregled i pretraga
    def get(self, ctx: AuthContext, complaint_id: uuid.UUID) -> dict[str, Any]:
        with self.store.session() as s:
            c = self._load(s, ctx, complaint_id, Action.VIEW)
            return {
                "complaint": c,
                "items": list(s.scalars(select(ComplaintItem).where(
                    ComplaintItem.complaint_id == c.id, ComplaintItem.deleted_at.is_(None))
                    .order_by(ComplaintItem.created_at))),
                "history": list(s.scalars(select(ComplaintStatusHistory).where(
                    ComplaintStatusHistory.complaint_id == c.id).order_by(ComplaintStatusHistory.changed_at))),
                "documents": list(s.scalars(select(ComplaintDocument).where(
                    ComplaintDocument.complaint_id == c.id, ComplaintDocument.removed_at.is_(None)))),
                "deadlines": {d.kind: d for d in s.scalars(select(ComplaintDeadline).where(
                    ComplaintDeadline.complaint_id == c.id))},
                "users": {uid: name for uid, name in s.execute(select(User.id, User.display_name).join(
                    ComplaintStatusHistory, ComplaintStatusHistory.user_id == User.id).where(
                    ComplaintStatusHistory.complaint_id == c.id))},
            }

    def scoped(self, ctx: AuthContext, q: Select) -> Select:  # type: ignore[type-arg]
        """Upit ograničen na firmu i opseg korisnika (izveštaji koriste isto pravilo kao pretraga)."""
        return self._scoped(ctx, q)

    def _scoped(self, ctx: AuthContext, q: Select) -> Select:  # type: ignore[type-arg]
        q = q.where(Complaint.tenant_id == self._tid(ctx))
        if ctx.role is None and not ctx.can(Action.VIEW, now=self.clock()):
            raise PermissionDenied("Nemate pristup podacima ove firme.")
        if ctx.scopes:
            conds = []
            for sc in ctx.scopes:
                parts = []
                if sc.business_entity_id:
                    parts.append(Complaint.business_entity_id == sc.business_entity_id)
                if sc.store_id:
                    parts.append(Complaint.store_id == sc.store_id)
                if sc.module:
                    parts.append(Complaint.module == sc.module)
                conds.append(and_(*parts) if parts else Complaint.id.is_not(None))
            q = q.where(or_(*conds))
        return q

    SORTS = {
        "due_asc": (select(func.min(ComplaintDeadline.due_date)).where(
            ComplaintDeadline.complaint_id == Complaint.id, ComplaintDeadline.fulfilled_at.is_(None),
            ComplaintDeadline.kind.in_(["odgovor", "resavanje"])).correlate(Complaint).scalar_subquery().asc(),),
        "received_desc": (Complaint.received_at.desc(),),
        "received_asc": (Complaint.received_at.asc(),),
        "number_desc": (Complaint.number_year.desc(), func.abs(Complaint.number).desc()),
        "number_asc": (Complaint.number_year.asc(), func.abs(Complaint.number).asc()),
        "status_asc": (Complaint.status.asc(), Complaint.received_at.desc()),
        "status_desc": (Complaint.status.desc(), Complaint.received_at.desc()),
    }

    def search(self, ctx: AuthContext, f: SearchFilter) -> tuple[list[Complaint], int]:
        q = self._scoped(ctx, select(Complaint))
        if f.business_entity_id:
            q = q.where(Complaint.business_entity_id == f.business_entity_id)
        if f.module:
            q = q.where(Complaint.module == f.module)
        if f.store_id:
            q = q.where(Complaint.store_id == f.store_id)
        if f.statuses:
            q = q.where(Complaint.status.in_([st.value for st in f.statuses]))
        if f.year is not None:
            q = q.where(Complaint.number_year == f.year)
        if f.received_from:
            q = q.where(Complaint.received_at >= datetime.combine(f.received_from, datetime.min.time()))
        if f.received_to:
            q = q.where(Complaint.received_at < datetime.combine(f.received_to + timedelta(days=1),
                                                                 datetime.min.time()))
        if f.purchase_from:
            q = q.where(Complaint.purchase_date >= f.purchase_from)
        if f.purchase_to:
            q = q.where(Complaint.purchase_date <= f.purchase_to)
        if f.text.strip():
            like = contains(f.text)
            # Namerno IN (podupit), ne korelisani EXISTS: SQLite 3.51.1 (u sqlcipher3-wheels 0.5.7)
            # za EXISTS sa IN uslovom nad složenim indeksom vraća duplirane redove.
            item_match = Complaint.id.in_(select(ComplaintItem.complaint_id).where(
                or_(ComplaintItem.name.ilike(like, escape="\\"), ComplaintItem.code.ilike(like, escape="\\"),
                    ComplaintItem.serial_number.ilike(like, escape="\\")), ComplaintItem.deleted_at.is_(None)))
            cust_match = Complaint.customer_id.in_(select(Customer.id).where(Customer.name.ilike(like, escape="\\")))
            q = q.where(or_(Complaint.number_display.ilike(like, escape="\\"), cust_match, item_match))
        today = self.today()
        if f.overdue_only or f.due_within_days is not None:
            limit = today - timedelta(days=1) if f.overdue_only else today + timedelta(days=f.due_within_days or 0)
            lower = None if f.overdue_only else today
            dq = Complaint.id.in_(select(ComplaintDeadline.complaint_id).where(
                                ComplaintDeadline.fulfilled_at.is_(None),
                                ComplaintDeadline.kind.in_(["odgovor", "resavanje"]),
                                ComplaintDeadline.due_date <= limit,
                                *([ComplaintDeadline.due_date >= lower] if lower else [])))
            q = q.where(dq, Complaint.status.not_in([st.value for st in FINAL]))
        with self.store.session() as s:
            total = s.scalar(select(func.count()).select_from(q.subquery())) or 0
            order = self.SORTS.get(f.sort, self.SORTS["received_desc"])
            rows = list(s.scalars(q.order_by(*order, Complaint.id)
                                  .offset((max(f.page, 1) - 1) * f.page_size).limit(f.page_size)))
        return rows, total

    def rows(self, ctx: AuthContext, f: SearchFilter) -> tuple[list[ComplaintRow], int]:
        complaints, total = self.search(ctx, f)
        ids = [c.id for c in complaints]
        due: dict[tuple[uuid.UUID, str], ComplaintDeadline] = {}
        first: dict[uuid.UUID, str] = {}
        if ids:
            with self.store.session() as s:
                for d in s.scalars(select(ComplaintDeadline).where(ComplaintDeadline.complaint_id.in_(ids))):
                    due[(d.complaint_id, d.kind)] = d
                for cid, name in s.execute(select(ComplaintItem.complaint_id, ComplaintItem.name)
                                           .where(ComplaintItem.complaint_id.in_(ids),
                                                  ComplaintItem.deleted_at.is_(None))
                                           .order_by(ComplaintItem.created_at)):
                    first.setdefault(cid, name)
        out = []
        for c in complaints:
            odg, res = due.get((c.id, "odgovor")), due.get((c.id, "resavanje"))
            out.append(ComplaintRow(
                id=c.id, number=c.number_display, module=c.module, status=c.status,
                received_at=c.received_at, customer=str((c.customer_snapshot or {}).get("name", "")),
                store=str((c.store_snapshot or {}).get("name", "")), first_item=first.get(c.id, ""),
                response_due=odg.due_date if odg else None, resolution_due=res.due_date if res else None,
                response_done=bool(odg and odg.fulfilled_at), resolution_done=bool(res and res.fulfilled_at),
                version=c.version))
        return out, total

    def update_details(self, ctx: AuthContext, complaint_id: uuid.UUID, *, expected_version: int | None,
                       defect_description: str, employee_note: str, consumer_statement: str = "",
                       proof_of_purchase: str | None = None, invoice_number: str | None = None,
                       delivery_note_number: str | None = None) -> None:
        """Izmena opisnih podataka. Broj, datum prijema, prodavnica i snimci se ne menjaju."""
        if not defect_description.strip():
            raise ValidationError("Popunite obavezna polja: opis nedostatka.")
        if proof_of_purchase is not None and not proof_of_purchase.strip():
            raise ValidationError("Popunite obavezna polja: račun / dokaz kupovine.")
        with self.store.session() as s, s.begin():
            c = self._load(s, ctx, complaint_id, Action.EDIT)
            if Status(c.status) in FINAL:
                raise ValidationError("Zatvorena ili stornirana reklamacija se ne može menjati.")
            self._bump(c, ctx, expected_version)
            c.defect_description, c.employee_note = defect_description, employee_note
            if c.module == "B2C":
                c.consumer_statement = consumer_statement
                if proof_of_purchase is not None:
                    c.proof_of_purchase = proof_of_purchase
            else:
                if invoice_number is not None:
                    c.invoice_number = invoice_number
                if delivery_note_number is not None:
                    c.delivery_note_number = delivery_note_number
            audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=c.tenant_id,
                         action="reklamacija.izmenjena", object_type="complaint", object_id=c.id)

    def save_item(self, ctx: AuthContext, complaint_id: uuid.UUID, item: ItemInput,
                  item_id: uuid.UUID | None = None, expected_version: int | None = None) -> uuid.UUID:
        """Dodaje artikal (``item_id`` = None) ili ispravlja postojeći – npr. zaboravljen serijski broj."""
        self._validate_items([item])
        with self.store.session() as s, s.begin():
            c = self._load(s, ctx, complaint_id, Action.EDIT)
            if Status(c.status) in FINAL:
                raise ValidationError("Zatvorena ili stornirana reklamacija se ne može menjati.")
            if item_id is None:
                row = ComplaintItem(tenant_id=c.tenant_id, complaint_id=c.id, created_by=ctx.user_id)
                s.add(row)
                action = "artikal.dodat"
            else:
                row, action = self._item(s, c, item_id), "artikal.izmenjen"
                row.version += 1
            row.product_id = self._product_of(s, c, item.product_id)
            row.name, row.code = item.name.strip(), item.code
            row.serial_number, row.quantity, row.price = item.serial_number, item.quantity, item.price
            row.purchase_price, row.defect_description = item.purchase_price, item.defect_description
            row.updated_by = ctx.user_id
            self._bump(c, ctx, expected_version)
            s.flush()
            audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=c.tenant_id, action=action,
                         object_type="complaint_item", object_id=row.id, details={"reklamacija": str(c.id)})
            return row.id

    @staticmethod
    def _item(s: Session, c: Complaint, item_id: uuid.UUID) -> ComplaintItem:
        found = s.get(ComplaintItem, item_id)
        if (found is None or found.complaint_id != c.id or found.tenant_id != c.tenant_id
                or found.deleted_at is not None):
            raise NotFound("Artikal nije pronađen.")
        return found

    def remove_item(self, ctx: AuthContext, complaint_id: uuid.UUID, item_id: uuid.UUID, reason: str,
                    expected_version: int | None = None) -> None:
        """Brisanje pogrešno unetog artikla: logičko (zapis ostaje u bazi), uz obavezan razlog. Trajno se
        upisuje u istoriju reklamacije (koja se ne može menjati ni brisati) i u evidenciju aktivnosti."""
        reason = reason.strip()
        if not reason:
            raise ValidationError("Razlog brisanja artikla je obavezan.")
        with self.store.session() as s, s.begin():
            c = self._load(s, ctx, complaint_id, Action.EDIT)
            if Status(c.status) in FINAL:
                raise ValidationError("Zatvorena ili stornirana reklamacija se ne može menjati.")
            row = self._item(s, c, item_id)
            active = s.scalar(select(func.count()).select_from(ComplaintItem).where(
                ComplaintItem.complaint_id == c.id, ComplaintItem.deleted_at.is_(None))) or 0
            if active <= 1:
                raise ValidationError("Reklamacija mora imati najmanje jedan artikal – dodajte ispravan artikal "
                                      "pa obrišite pogrešan (ili ga ispravite sa „Izmeni“).")
            now = self.clock()
            row.deleted_at, row.updated_by, row.version = now, ctx.user_id, row.version + 1
            self._bump(c, ctx, expected_version)
            s.add(ComplaintStatusHistory(tenant_id=c.tenant_id, complaint_id=c.id, from_status=c.status,
                                         to_status=c.status, user_id=ctx.user_id, changed_at=now, seller_name=ctx.seller,
                                         note=f"{DELETED_NOTE}{_describe(row)}. {REASON_MARK}{reason}"[:2000]))
            audit.record(s, now, user_id=ctx.user_id, tenant_id=c.tenant_id, action="artikal.obrisan",
                         object_type="complaint_item", object_id=row.id,
                         details={"reklamacija": str(c.id), "razlog": reason[:200]})

    def deleted_items(self, ctx: AuthContext, complaint_id: uuid.UUID) -> list[DeletedItem]:
        """Obrisani artikli reklamacije – vidljivi svakom ko vidi reklamaciju (brisanje se ne može sakriti)."""
        with self.store.session() as s:
            c = self._load(s, ctx, complaint_id, Action.VIEW)
            rows = list(s.scalars(select(ComplaintItem).where(
                ComplaintItem.complaint_id == c.id, ComplaintItem.deleted_at.is_not(None))
                .order_by(ComplaintItem.deleted_at)))
            notes: dict[tuple[Any, Any], str] = {(h.changed_at, h.user_id): h.note for h in s.scalars(select(ComplaintStatusHistory).where(
                ComplaintStatusHistory.complaint_id == c.id,
                ComplaintStatusHistory.note.like(f"{DELETED_NOTE}%")))}
            names: dict[uuid.UUID, str] = {uid: name for uid, name in s.execute(
                select(User.id, User.display_name).where(User.id.in_({r.updated_by for r in rows if r.updated_by})))}
        out = []
        for r in rows:
            note = notes.get((r.deleted_at, r.updated_by), "")
            reason = note.split(REASON_MARK, 1)[1] if REASON_MARK in note else ""
            out.append(DeletedItem(r, names.get(r.updated_by, "") if r.updated_by else "", reason))
        return out

    def restore_item(self, ctx: AuthContext, complaint_id: uuid.UUID, item_id: uuid.UUID,
                     expected_version: int | None = None) -> None:
        """Vraćanje obrisanog artikla – odlučuje administrator firme; upisuje se u istoriju i evidenciju."""
        ctx.require(Action.MANAGE_ORG)
        with self.store.session() as s, s.begin():
            c = self._load(s, ctx, complaint_id, Action.EDIT)
            if Status(c.status) in FINAL:
                raise ValidationError("Zatvorena ili stornirana reklamacija se ne može menjati.")
            row = s.get(ComplaintItem, item_id)
            if (row is None or row.complaint_id != c.id or row.tenant_id != c.tenant_id
                    or row.deleted_at is None):
                raise NotFound("Obrisan artikal nije pronađen.")
            now = self.clock()
            row.deleted_at, row.updated_by, row.version = None, ctx.user_id, row.version + 1
            self._bump(c, ctx, expected_version)
            s.add(ComplaintStatusHistory(tenant_id=c.tenant_id, complaint_id=c.id, from_status=c.status,
                                         to_status=c.status, user_id=ctx.user_id, changed_at=now, seller_name=ctx.seller,
                                         note=f"Vraćen obrisan artikal: {_describe(row)}."[:2000]))
            audit.record(s, now, user_id=ctx.user_id, tenant_id=c.tenant_id, action="artikal.vracen",
                         object_type="complaint_item", object_id=row.id, details={"reklamacija": str(c.id)})

    def years(self, ctx: AuthContext, business_entity_id: uuid.UUID, module: Module) -> list[int]:
        """Godine u kojima postoje reklamacije (koje korisnik vidi), od najnovije."""
        q = self._scoped(ctx, select(Complaint.number_year).distinct()).where(
            Complaint.business_entity_id == business_entity_id, Complaint.module == module)
        with self.store.session() as s:
            return sorted({int(y) for y in s.scalars(q)}, reverse=True)

    def open_in_other_years(self, ctx: AuthContext, business_entity_id: uuid.UUID, module: Module,
                            store_id: uuid.UUID | None, year: int) -> int:
        """Otvorene reklamacije (nisu zatvorene ni stornirane) iz drugih godina – da se ne previde."""
        open_ = [st for st in Status if st not in FINAL]
        base = SearchFilter(business_entity_id=business_entity_id, module=module, store_id=store_id,
                            statuses=open_, page_size=1)
        every = self.search(ctx, base)[1]
        this = self.search(ctx, SearchFilter(**{**base.__dict__, "year": year}))[1]
        return every - this

    def dashboard(self, ctx: AuthContext, business_entity_id: uuid.UUID, module: Module,
                  store_id: uuid.UUID | None = None, soon_days: int = 3, year: int | None = None) -> dict[str, int]:
        base = SearchFilter(business_entity_id=business_entity_id, module=module, store_id=store_id,
                            year=year, page_size=1)
        def count(**kw: Any) -> int:
            return self.search(ctx, SearchFilter(**{**base.__dict__, **kw}))[1]
        return {
            "ukupno": count(),
            "nove": count(statuses=[Status.PRIMLJENA]),
            "u_obradi": count(statuses=[Status.CEKA_PREGLED, Status.U_OBRADI, Status.CEKA_DOKUMENTACIJU,
                                        Status.CEKA_IZJASNJENJE, Status.CEKA_REALIZACIJU]),
            "prihvacene": count(statuses=[Status.PRIHVACENA, Status.DELIMICNO_PRIHVACENA]),
            "odbijene": count(statuses=[Status.ODBIJENA]),
            "istekao_rok": count(overdue_only=True),
            "rok_uskoro": count(due_within_days=soon_days),
            "zavrsene": count(statuses=[Status.REALIZOVANA, Status.ZATVORENA]),
        }
