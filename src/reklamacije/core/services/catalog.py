"""Kupci, poslovni partneri, dobavljači i artikli."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import or_, select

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


class CatalogService(ServiceBase):
    def _tid(self, ctx: AuthContext, action: Action = Action.CREATE) -> uuid.UUID:
        if ctx.tenant_id is None:
            raise ValidationError("Izaberite firmu.")
        ctx.require(action)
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
        tid = self._tid(ctx, Action.EDIT)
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
        if not name.strip():
            raise ValidationError("Naziv artikla je obavezan.")
        with self.store.session() as s, s.begin():
            p = Product(tenant_id=tid, name=name.strip(), code=code.strip(), category=category,
                        supplier_id=supplier_id, created_by=ctx.user_id)
            s.add(p)
            s.flush()
            audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=tid,
                         action="artikal.kreiran", object_type="product", object_id=p.id)
            return p.id
