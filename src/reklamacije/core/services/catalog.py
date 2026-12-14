"""Kupci, poslovni partneri, dobavljači i artikli."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import func, or_, select

from reklamacije.core.contact import sort_contact
from reklamacije.core.complaints.enums import GoodsCategory
from reklamacije.core.errors import NotFound, ValidationError
from reklamacije.core.security.permissions import Action, AuthContext
from reklamacije.core.services import audit
from reklamacije.core.services.base import ServiceBase
from reklamacije.infrastructure.database.models import Customer, Product, Supplier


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


class CatalogService(ServiceBase):
    def _tid(self, ctx: AuthContext, action: Action = Action.CATALOG) -> uuid.UUID:
        if ctx.tenant_id is None:
            raise ValidationError("Izaberite firmu.")
        ctx.require_any(action)  # šifarnik je zajednički za celu firmu (i korisniku sa opsegom prodavnice)
        return ctx.tenant_id

    def create_partner(self, ctx: AuthContext, d: PartnerData) -> uuid.UUID:
        tid = self._tid(ctx)
        self._validate_partner(d)
        with self.store.session() as s, s.begin():
            c = Customer(tenant_id=tid, kind="company", created_by=ctx.user_id, **d.__dict__)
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
            if c is None or c.tenant_id != tid or c.kind != "company":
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
            if c is None or c.tenant_id != tid or c.kind != "company":
                raise NotFound("Poslovni partner nije pronađen.")
            return c

    def search_partners(self, ctx: AuthContext, text: str, limit: int = 50) -> list[Customer]:
        tid = self._tid(ctx, Action.VIEW)
        like = f"%{text.strip()}%"
        with self.store.session() as s:
            return list(s.scalars(select(Customer).where(
                Customer.tenant_id == tid, Customer.kind == "company",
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
                       supplier_id: uuid.UUID | None = None) -> uuid.UUID:
        tid = self._tid(ctx)
        self._validate_product(ProductRow(name, code, category))
        with self.store.session() as s, s.begin():
            p = Product(tenant_id=tid, name=name.strip(), code=code.strip(), category=category,
                        supplier_id=supplier_id, created_by=ctx.user_id)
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
            if p is None or p.tenant_id != tid or p.deleted_at is not None:
                raise NotFound("Artikal nije pronađen.")
            p.name, p.code, p.category = d.name.strip(), d.code.strip(), d.category
            p.updated_by, p.version = ctx.user_id, p.version + 1
            audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=tid,
                         action="artikal.izmenjen", object_type="product", object_id=p.id)

    def search_products(self, ctx: AuthContext, text: str = "", limit: int = 200) -> list[Product]:
        """Pretraga po šifri ili nazivu; tačna šifra je prva."""
        tid = self._tid(ctx, Action.VIEW)
        t = text.strip()
        q = select(Product).where(Product.tenant_id == tid, Product.deleted_at.is_(None))
        if t:
            like = f"%{t}%"
            q = q.where(or_(Product.code.ilike(like), Product.name.ilike(like)))
        with self.store.session() as s:
            rows = list(s.scalars(q.order_by(Product.name).limit(limit)))
        return sorted(rows, key=lambda p: (p.code.casefold() != t.casefold(), p.name.casefold()))

    def suggest_products(self, ctx: AuthContext, text: str, limit: int = 12) -> list[Product]:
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
            codes, names = list(s.scalars(by_code)), list(s.scalars(by_name))
        looks_like_code = " " not in t and any(ch.isdigit() for ch in t)
        first, second = (codes, names) if looks_like_code else (names, codes)
        out: list[Product] = []
        for p in sorted(first, key=lambda p: p.code.casefold() != t.casefold()) + second:
            if p not in out:
                out.append(p)
        return out[:limit]

    def count_products(self, ctx: AuthContext) -> int:
        tid = self._tid(ctx, Action.VIEW)
        with self.store.session() as s:
            return s.scalar(select(func.count()).select_from(Product).where(
                Product.tenant_id == tid, Product.deleted_at.is_(None))) or 0

    def import_products(self, ctx: AuthContext, rows: list[ProductRow]) -> ProductImportResult:
        """Uvoz šifara i naziva (npr. iz Excel-a). Postojeći artikal se prepoznaje po šifri (bez šifre – po
        nazivu) i dobija novi naziv/vrstu; ništa se ne briše. Sve ili ništa (jedna transakcija)."""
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
            existing = list(s.scalars(select(Product).where(Product.tenant_id == tid,
                                                            Product.deleted_at.is_(None))))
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
                    p = Product(tenant_id=tid, name=name, code=code, category=r.category, created_by=ctx.user_id)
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
    def import_partners(self, ctx: AuthContext, rows: list[PartnerData]) -> ProductImportResult:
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
            existing = list(s.scalars(select(Customer).where(Customer.tenant_id == tid, Customer.kind == "company",
                                                             Customer.deleted_at.is_(None))))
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
                    c = Customer(tenant_id=tid, kind="company", created_by=ctx.user_id, **values)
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

    def count_partners(self, ctx: AuthContext) -> int:
        tid = self._tid(ctx, Action.VIEW)
        with self.store.session() as s:
            return s.scalar(select(func.count()).select_from(Customer).where(
                Customer.tenant_id == tid, Customer.kind == "company", Customer.deleted_at.is_(None))) or 0


def _like_escape(text: str) -> str:
    """Znakovi % i _ u unetom tekstu se traže doslovno."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
