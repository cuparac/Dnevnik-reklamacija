"""Kupci, poslovni partneri, dobavljači i artikli."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import or_, select

from reklamacije.core.errors import ValidationError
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
        if not d.name.strip():
            raise ValidationError("Naziv partnera je obavezan.")
        if d.pib and not (d.pib.isdigit() and len(d.pib) == 9):
            raise ValidationError("PIB mora imati tačno 9 cifara.")
        if d.agreed_day_type not in ("calendar", "working"):
            raise ValidationError("Vrsta dana mora biti kalendarski ili radni.")
        with self.store.session() as s, s.begin():
            c = Customer(tenant_id=tid, kind="company", created_by=ctx.user_id, **d.__dict__)
            s.add(c)
            s.flush()
            audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=tid,
                         action="partner.kreiran", object_type="customer", object_id=c.id)
            return c.id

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
