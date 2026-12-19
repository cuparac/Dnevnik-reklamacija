"""Poslovni partneri, dobavljači i artikli.

Artikli i partneri pripadaju pravnom licu (ADR-042): svaka firma u programu vidi i unosi svoje. Zapis bez
pravnog lica je zajednički (unet ranije ili starijim programom) – vide ga sve firme dok ga administrator ne
dodeli jednoj. ``entity_id=None`` (stariji program) znači sve firme koje korisnik vidi.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import ColumnElement, func, or_, select
from sqlalchemy.orm import Session

from reklamacije.core.contact import sort_contact
from reklamacije.core.complaints.enums import GoodsCategory
from reklamacije.core.errors import NotFound, PermissionDenied, ValidationError
from reklamacije.core.security.permissions import Action, AuthContext
from reklamacije.core.services import audit
from reklamacije.core.services.base import ServiceBase
from reklamacije.infrastructure.database.models import (
    BusinessEntity, Complaint, ComplaintItem, Customer, Product, Store, Supplier,
)


@dataclass
class PartnerData:
    """Poslovni partner (B2B kupac)."""

    name: str
    pib: str = ""
    maticni_broj: str = ""
    address: str = ""
    city: str = ""
    postal_code: str = ""
    contact_person: str = ""
    phone: str = ""
    email: str = ""
    contract_terms: str = ""
    agreed_response_days: int | None = None
    agreed_resolution_days: int | None = None
    agreed_day_type: str = "calendar"

    def __post_init__(self) -> None:  # e-mail upisan u polje za telefon (ili obrnuto) – na svoje mesto
        self.phone, self.email = sort_contact(self.phone, self.email)


MAX_IMPORT_PRODUCTS = 100_000
# polja partnera koja uvoz iz Excel-a sme da postavi (ugovoreni rokovi i uslovi – nikad)
PARTNER_IMPORT_FIELDS = ("name", "pib", "maticni_broj", "address", "city", "postal_code", "phone", "email")


@dataclass
class ProductRow:
    """Artikal kataloga (red iz Excel-a ili ručni unos)."""

    name: str
    code: str = ""
    category: str = GoodsCategory.OSTALO.value


@dataclass
class ProductImportResult:
    added: int = 0
    updated: int = 0
    unchanged: int = 0
    duplicates: int = 0


@dataclass
class AssignResult:
    assigned: int = 0
    kept: int = 0  # korišćeni u reklamacijama druge firme – ostaju zajednički


def visible_entities(s: Session, ctx: AuthContext) -> set[uuid.UUID] | None:
    """Pravna lica iz opsega korisnika (``None`` = sva)."""
    if not ctx.scopes:
        return None
    out: set[uuid.UUID] = set()
    for sc in ctx.scopes:
        if sc.business_entity_id:
            out.add(sc.business_entity_id)
        elif sc.store_id:
            st = s.get(Store, sc.store_id)
            if st is not None:
                out.add(st.business_entity_id)
        else:
            return None
    return out


class CatalogService(ServiceBase):
    def _tid(self, ctx: AuthContext, action: Action = Action.CATALOG) -> uuid.UUID:
        if ctx.tenant_id is None:
            raise ValidationError("Izaberite firmu.")
        ctx.require_any(action)  # opseg: pravno lice (i korisniku sa opsegom jedne prodavnice)
        return ctx.tenant_id

    # ------------------------------------------------------------ pravno lice (ADR-042)
    @staticmethod
    def _belongs(s: Session, ctx: AuthContext, model: Any, entity_id: uuid.UUID | None) -> list[ColumnElement[bool]]:
        """Uslov za čitanje: zapisi izabranog pravnog lica i zajednički."""
        allowed = visible_entities(s, ctx)
        if entity_id is not None:
            if allowed is not None and entity_id not in allowed:
                raise PermissionDenied("Nemate pristup podacima ovog pravnog lica.")
            allowed = {entity_id}
        if allowed is None:
            return []
        return [or_(model.business_entity_id.in_(allowed), model.business_entity_id.is_(None))]

    @staticmethod
    def _owner(s: Session, ctx: AuthContext, tid: uuid.UUID, entity_id: uuid.UUID | None) -> uuid.UUID | None:
        """Pravno lice za nov zapis. Stariji program ga ne šalje: jedina firma korisnika, inače zajednički."""
        allowed = visible_entities(s, ctx)
        if entity_id is None:
            ids = [e for e in s.scalars(select(BusinessEntity.id).where(
                BusinessEntity.tenant_id == tid, BusinessEntity.archived_at.is_(None)))
                if allowed is None or e in allowed]
            return ids[0] if len(ids) == 1 else None
        e = s.get(BusinessEntity, entity_id)
        if e is None or e.tenant_id != tid:
            raise NotFound("Pravno lice nije pronađeno.")
        if allowed is not None and entity_id not in allowed:
            raise PermissionDenied("Nemate pristup podacima ovog pravnog lica.")
        return entity_id

    @staticmethod
    def _own_or_shared(model: Any, owner: uuid.UUID | None) -> list[ColumnElement[bool]]:
        """Postojeći zapisi koje uvoz sme da menja – nikad zapisi druge firme."""
        shared = model.business_entity_id.is_(None)
        return [shared if owner is None else or_(model.business_entity_id == owner, shared)]

    @staticmethod
    def _hidden(s: Session, ctx: AuthContext, row: Customer | Product) -> bool:
        allowed = visible_entities(s, ctx)
        return allowed is not None and row.business_entity_id is not None and row.business_entity_id not in allowed

    @staticmethod
    def _kind(kind: str) -> tuple[Any, list[ColumnElement[bool]], Any]:
        """Tabela, njeni uslovi i upit: gde je zapis korišćen (ID zapisa, pravno lice reklamacije)."""
        if kind == "products":
            return Product, [Product.deleted_at.is_(None)], select(ComplaintItem.product_id).join(
                Complaint, Complaint.id == ComplaintItem.complaint_id).where(ComplaintItem.product_id.is_not(None))
        if kind == "partners":
            return Customer, [Customer.kind == "company", Customer.deleted_at.is_(None)], select(
                Complaint.customer_id).where(Complaint.customer_id.is_not(None))
        raise ValidationError("Nepoznata vrsta podataka.")

    def count_shared(self, ctx: AuthContext, kind: str) -> int:
        """Koliko je artikala (``products``) ili partnera (``partners``) još zajedničko za sve firme."""
        tid = self._tid(ctx, Action.VIEW)
        model, conds, _used = self._kind(kind)
        with self.store.session() as s:
            return s.scalar(select(func.count()).select_from(model).where(
                model.tenant_id == tid, model.business_entity_id.is_(None), *conds)) or 0

    def assign_to_entity(self, ctx: AuthContext, kind: str, entity_id: uuid.UUID,
                         ids: list[uuid.UUID] | None = None) -> AssignResult:
        """Zajednički artikli ili partneri (svi ili samo ``ids``) postaju podaci jednog pravnog lica. Oni koji su
        korišćeni u reklamacijama druge firme ostaju zajednički; tuđi se ne menjaju."""
        tid = self._tid(ctx, Action.MANAGE_ORG)
        model, conds, used = self._kind(kind)
        res = AssignResult()
        with self.store.session() as s, s.begin():
            self._owner(s, ctx, tid, entity_id)
            elsewhere = set(s.scalars(used.where(Complaint.tenant_id == tid, Complaint.business_entity_id != entity_id)))
            wanted = None if ids is None else set(ids)
            for row in s.scalars(select(model).where(
                    model.tenant_id == tid, model.business_entity_id.is_(None), *conds)):
                if wanted is not None and row.id not in wanted:
                    continue
                if row.id in elsewhere:
                    res.kept += 1
                    continue
                row.business_entity_id = entity_id
                row.updated_by, row.version = ctx.user_id, row.version + 1
                res.assigned += 1
            s.flush()
            audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=tid,
                         action="artikli.dodeljeni" if kind == "products" else "partneri.dodeljeni",
                         object_type="business_entity", object_id=entity_id,
                         details={"dodeljeno": res.assigned, "ostalo_zajednicko": res.kept})
        return res

    def create_partner(self, ctx: AuthContext, d: PartnerData, entity_id: uuid.UUID | None = None) -> uuid.UUID:
        tid = self._tid(ctx)
        self._validate_partner(d)
        with self.store.session() as s, s.begin():
            c = Customer(tenant_id=tid, business_entity_id=self._owner(s, ctx, tid, entity_id), kind="company",
                         created_by=ctx.user_id, **d.__dict__)
            s.add(c)
            s.flush()
            audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=tid,
                         action="partner.kreiran", object_type="customer", object_id=c.id)
            return c.id

    def _validate_partner(self, d: PartnerData) -> None:
        if not d.name.strip():
            raise ValidationError("Naziv partnera je obavezan.")
        if d.pib and not (d.pib.isdigit() and len(d.pib) == 9):
            raise ValidationError("PIB mora imati tačno 9 cifara.")
        if d.maticni_broj and not (d.maticni_broj.isdigit() and len(d.maticni_broj) == 8):
            raise ValidationError("Matični broj mora imati tačno 8 cifara.")
        if d.agreed_day_type not in ("calendar", "working"):
            raise ValidationError("Vrsta dana mora biti kalendarski ili radni.")
        for v in (d.agreed_response_days, d.agreed_resolution_days):
            if v is not None and not 1 <= v <= 365:
                raise ValidationError("Ugovoreni rok mora biti od 1 do 365 dana.")

    def update_partner(self, ctx: AuthContext, partner_id: uuid.UUID, d: PartnerData) -> None:
        """Izmena partnera ne menja već evidentirane reklamacije (snimak podataka)."""
        tid = self._tid(ctx, Action.CATALOG)
        self._validate_partner(d)
        with self.store.session() as s, s.begin():
            c = s.get(Customer, partner_id)
            if c is None or c.tenant_id != tid or c.kind != "company" or self._hidden(s, ctx, c):
                raise NotFound("Poslovni partner nije pronađen.")
            for k, v in d.__dict__.items():
                setattr(c, k, v)
            c.updated_by, c.version = ctx.user_id, c.version + 1
            audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=tid,
                         action="partner.izmenjen", object_type="customer", object_id=c.id)

    def get_partner(self, ctx: AuthContext, partner_id: uuid.UUID) -> Customer:
        tid = self._tid(ctx, Action.VIEW)
        with self.store.session() as s:
            c = s.get(Customer, partner_id)
            if c is None or c.tenant_id != tid or c.kind != "company" or self._hidden(s, ctx, c):
                raise NotFound("Poslovni partner nije pronađen.")
            return c

    def search_partners(self, ctx: AuthContext, text: str, limit: int = 50,
                        entity_id: uuid.UUID | None = None) -> list[Customer]:
        tid = self._tid(ctx, Action.VIEW)
        like = f"%{text.strip()}%"
        with self.store.session() as s:
            return list(s.scalars(select(Customer).where(
                Customer.tenant_id == tid, Customer.kind == "company", *self._belongs(s, ctx, Customer, entity_id),
                or_(Customer.name.ilike(like), Customer.pib.like(like))).order_by(Customer.name).limit(limit)))

    def create_supplier(self, ctx: AuthContext, name: str, pib: str = "") -> uuid.UUID:
        tid = self._tid(ctx)
        if not name.strip():
            raise ValidationError("Naziv dobavljača je obavezan.")
        with self.store.session() as s, s.begin():
            sp = Supplier(tenant_id=tid, name=name.strip(), pib=pib, created_by=ctx.user_id)
            s.add(sp)
            s.flush()
            audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=tid,
                         action="dobavljac.kreiran", object_type="supplier", object_id=sp.id)
            return sp.id

    def create_product(self, ctx: AuthContext, name: str, code: str = "", category: str = "ostalo",
                       supplier_id: uuid.UUID | None = None, entity_id: uuid.UUID | None = None) -> uuid.UUID:
        tid = self._tid(ctx)
        self._validate_product(ProductRow(name, code, category))
        with self.store.session() as s, s.begin():
            p = Product(tenant_id=tid, business_entity_id=self._owner(s, ctx, tid, entity_id), name=name.strip(),
                        code=code.strip(), category=category, supplier_id=supplier_id, created_by=ctx.user_id)
            s.add(p)
            s.flush()
            audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=tid,
                         action="artikal.kreiran", object_type="product", object_id=p.id)
            return p.id

    # ------------------------------------------------------------ katalog artikala (ADR-025)
    def _validate_product(self, d: ProductRow) -> None:
        if not d.name.strip():
            raise ValidationError("Naziv artikla je obavezan.")
        if len(d.name.strip()) > 200 or len(d.code.strip()) > 60:
            raise ValidationError("Naziv artikla može imati najviše 200, a šifra 60 znakova.")
        if d.category not in {c.value for c in GoodsCategory}:
            raise ValidationError("Nepoznata vrsta robe.")

    def update_product(self, ctx: AuthContext, product_id: uuid.UUID, d: ProductRow) -> None:
        """Izmena kataloga ne menja artikle u već evidentiranim reklamacijama."""
        tid = self._tid(ctx, Action.CATALOG)
        self._validate_product(d)
        with self.store.session() as s, s.begin():
            p = s.get(Product, product_id)
            if p is None or p.tenant_id != tid or p.deleted_at is not None or self._hidden(s, ctx, p):
                raise NotFound("Artikal nije pronađen.")
            p.name, p.code, p.category = d.name.strip(), d.code.strip(), d.category
            p.updated_by, p.version = ctx.user_id, p.version + 1
            audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=tid,
                         action="artikal.izmenjen", object_type="product", object_id=p.id)

    def search_products(self, ctx: AuthContext, text: str = "", limit: int = 200,
                        entity_id: uuid.UUID | None = None) -> list[Product]:
        """Pretraga po šifri ili nazivu; tačna šifra je prva."""
        tid = self._tid(ctx, Action.VIEW)
        t = text.strip()
        q = select(Product).where(Product.tenant_id == tid, Product.deleted_at.is_(None))
        if t:
            like = f"%{t}%"
            q = q.where(or_(Product.code.ilike(like), Product.name.ilike(like)))
        with self.store.session() as s:
            q = q.where(*self._belongs(s, ctx, Product, entity_id))
            rows = list(s.scalars(q.order_by(Product.name).limit(limit)))
        return sorted(rows, key=lambda p: (p.code.casefold() != t.casefold(), p.name.casefold()))

    def suggest_products(self, ctx: AuthContext, text: str, limit: int = 12,
                         entity_id: uuid.UUID | None = None) -> list[Product]:
        """Predlozi dok se kuca: šifra (počinje unetim tekstom) ili naziv (sadrži sve unete reči).

        Ako tekst liči na šifru (bez razmaka, ima cifru) prvo idu artikli čija šifra počinje njime,
        inače prvo nazivi; tačna šifra je uvek prva.
        """
        tid = self._tid(ctx, Action.VIEW)
        t = text.strip()
        if not t:
            return []
        base = select(Product).where(Product.tenant_id == tid, Product.deleted_at.is_(None))
        by_code = base.where(Product.code.ilike(f"{_like_escape(t)}%", escape="\\"))
        by_code = by_code.order_by(func.length(Product.code), Product.code).limit(limit)
        by_name = base
        for word in t.split()[:6]:
            by_name = by_name.where(Product.name.ilike(f"%{_like_escape(word)}%", escape="\\"))
        by_name = by_name.order_by(Product.name).limit(limit)
        with self.store.session() as s:
            mine = self._belongs(s, ctx, Product, entity_id)
            codes, names = list(s.scalars(by_code.where(*mine))), list(s.scalars(by_name.where(*mine)))
        looks_like_code = " " not in t and any(ch.isdigit() for ch in t)
        first, second = (codes, names) if looks_like_code else (names, codes)
        out: list[Product] = []
        for p in sorted(first, key=lambda p: p.code.casefold() != t.casefold()) + second:
            if p not in out:
                out.append(p)
        return out[:limit]

    def count_products(self, ctx: AuthContext, entity_id: uuid.UUID | None = None) -> int:
        tid = self._tid(ctx, Action.VIEW)
        with self.store.session() as s:
            return s.scalar(select(func.count()).select_from(Product).where(
                Product.tenant_id == tid, Product.deleted_at.is_(None),
                *self._belongs(s, ctx, Product, entity_id))) or 0

    def import_products(self, ctx: AuthContext, rows: list[ProductRow],
                        entity_id: uuid.UUID | None = None) -> ProductImportResult:
        """Uvoz šifara i naziva (npr. iz Excel-a). Postojeći artikal se prepoznaje po šifri (bez šifre – po
        nazivu) i dobija novi naziv/vrstu; ništa se ne briše. Sve ili ništa (jedna transakcija). Traži se među
        artiklima tog pravnog lica i zajedničkim (zajednički ostaje zajednički)."""
        tid = self._tid(ctx, Action.MANAGE_ORG)
        if not rows:
            raise ValidationError("U fajlu nema nijednog artikla za uvoz.")
        if len(rows) > MAX_IMPORT_PRODUCTS:
            raise ValidationError(f"Najviše {MAX_IMPORT_PRODUCTS} artikala u jednom uvozu.")
        for i, r in enumerate(rows, start=1):
            try:
                self._validate_product(r)
            except ValidationError as exc:
                raise ValidationError(f"Artikal {i} („{r.code or r.name[:40]}“): {exc}") from None
        res = ProductImportResult()
        with self.store.session() as s, s.begin():
            owner = self._owner(s, ctx, tid, entity_id)
            existing = list(s.scalars(select(Product).where(
                Product.tenant_id == tid, Product.deleted_at.is_(None), *self._own_or_shared(Product, owner))))
            existing.sort(key=lambda p: p.business_entity_id is not None)  # sopstveni ima prednost nad zajedničkim
            by_code = {p.code.strip().casefold(): p for p in existing if p.code.strip()}
            by_name = {p.name.strip().casefold(): p for p in existing if not p.code.strip()}
            seen: set[str] = set()
            for r in rows:
                code, name = r.code.strip(), r.name.strip()
                key = code.casefold() if code else "\0" + name.casefold()
                if key in seen:
                    res.duplicates += 1
                    continue
                seen.add(key)
                p = by_code.get(code.casefold()) if code else by_name.get(name.casefold())
                if p is None:
                    p = Product(tenant_id=tid, business_entity_id=owner, name=name, code=code, category=r.category,
                                created_by=ctx.user_id)
                    s.add(p)
                    (by_code if code else by_name)[code.casefold() or name.casefold()] = p
                    res.added += 1
                elif (p.name, p.category) != (name, r.category):
                    p.name, p.category = name, r.category
                    p.updated_by, p.version = ctx.user_id, p.version + 1
                    res.updated += 1
                else:
                    res.unchanged += 1
            s.flush()
            audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=tid, action="artikli.uvezeni",
                         object_type="product", object_id=None,
                         details={"novi": res.added, "izmenjeni": res.updated, "isti": res.unchanged,
                                  "duplikati": res.duplicates})
        return res

    # ------------------------------------------------------------ uvoz poslovnih partnera (ADR-026)
    def import_partners(self, ctx: AuthContext, rows: list[PartnerData],
                        entity_id: uuid.UUID | None = None) -> ProductImportResult:
        """Uvoz poslovnih partnera (npr. komitenti iz knjigovodstvenog programa). Postojeći partner se
        prepoznaje po PIB-u (bez PIB-a po nazivu) i dobija nove podatke za kontakt (prazna ćelija ne briše
        postojeći podatak); ugovoreni rokovi i
        uslovi se NIKAD ne menjaju uvozom. Ništa se ne briše; sve ili ništa."""
        tid = self._tid(ctx, Action.MANAGE_ORG)
        if not rows:
            raise ValidationError("U fajlu nema nijednog partnera za uvoz.")
        if len(rows) > MAX_IMPORT_PRODUCTS:
            raise ValidationError(f"Najviše {MAX_IMPORT_PRODUCTS} partnera u jednom uvozu.")
        for i, r in enumerate(rows, start=1):
            try:
                self._validate_partner(r)
                for key in PARTNER_IMPORT_FIELDS:
                    limit = getattr(Customer.__table__.c[key].type, "length", None)
                    if limit and len(getattr(r, key)) > limit:
                        raise ValidationError(f"polje „{key}“ je duže od {limit} znakova.")
            except ValidationError as exc:
                raise ValidationError(f"Partner {i} („{r.name[:40]}“): {exc}") from None
        res = ProductImportResult()
        with self.store.session() as s, s.begin():
            owner = self._owner(s, ctx, tid, entity_id)
            existing = list(s.scalars(select(Customer).where(
                Customer.tenant_id == tid, Customer.kind == "company", Customer.deleted_at.is_(None),
                *self._own_or_shared(Customer, owner))))
            existing.sort(key=lambda c: c.business_entity_id is not None)
            by_pib = {c.pib: c for c in existing if c.pib}
            by_name = {c.name.strip().casefold(): c for c in existing if not c.pib}
            seen: set[str] = set()
            for r in rows:
                key = r.pib or "\0" + r.name.strip().casefold()
                if key in seen:
                    res.duplicates += 1
                    continue
                seen.add(key)
                c = by_pib.get(r.pib) if r.pib else by_name.get(r.name.strip().casefold())
                values = {k: getattr(r, k).strip() for k in PARTNER_IMPORT_FIELDS}
                if c is None:
                    c = Customer(tenant_id=tid, business_entity_id=owner, kind="company", created_by=ctx.user_id,
                                 **values)
                    s.add(c)
                    (by_pib if r.pib else by_name)[r.pib or values["name"].casefold()] = c
                    res.added += 1
                elif changes := {k: v for k, v in values.items() if v and getattr(c, k) != v}:
                    for k, v in changes.items():  # prazna ćelija ne briše ručno unet podatak
                        setattr(c, k, v)
                    c.updated_by, c.version = ctx.user_id, c.version + 1
                    res.updated += 1
                else:
                    res.unchanged += 1
            s.flush()
            audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=tid, action="partneri.uvezeni",
                         object_type="customer", object_id=None,
                         details={"novi": res.added, "izmenjeni": res.updated, "isti": res.unchanged,
                                  "duplikati": res.duplicates})
        return res

    def count_partners(self, ctx: AuthContext, entity_id: uuid.UUID | None = None) -> int:
        tid = self._tid(ctx, Action.VIEW)
        with self.store.session() as s:
            return s.scalar(select(func.count()).select_from(Customer).where(
                Customer.tenant_id == tid, Customer.kind == "company", Customer.deleted_at.is_(None),
                *self._belongs(s, ctx, Customer, entity_id))) or 0


def _like_escape(text: str) -> str:
    """Znakovi % i _ u unetom tekstu se traže doslovno."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
