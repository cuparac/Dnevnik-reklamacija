"""ORM modeli (SQLAlchemy 2.x). Šemu u bazi kreira i menja isključivo Alembic.

Pravila:
* UUID v7 ključevi; svaka poslovna tabela ima ``tenant_id``.
* Složeni strani ključevi ``(tenant_id, X_id)`` sprečavaju vezu zapisa različitih firmi.
* Polja za buduću sinhronizaciju: created_at, updated_at, version, created_by, updated_by,
  deleted_at.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON, Boolean, CheckConstraint, Date, DateTime, ForeignKey, ForeignKeyConstraint, Index,
    Integer, LargeBinary, Numeric, String, Text, UniqueConstraint, Uuid, event, inspect, text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from reklamacije.core.errors import ValidationError


def utcnow() -> datetime:
    return datetime.now(UTC)


def new_id() -> uuid.UUID:
    return uuid.uuid7()


class Base(DeclarativeBase):
    type_annotation_map = {dict[str, Any]: JSON}


class AppMeta(Base):
    __tablename__ = "app_meta"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(String(255))


class SyncMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow,
                                                 onupdate=utcnow)
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_by: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


FIELD_NAMES = {
    "name": "Naziv ili ime", "full_name": "Puno poslovno ime", "display_name": "Ime i prezime", "username": "Korisničko ime",
    "phone": "Telefon", "email": "E-mail", "website": "Internet adresa", "address": "Adresa", "city": "Mesto",
    "postal_code": "Poštanski broj", "pib": "PIB", "maticni_broj": "Matični broj", "contact_person": "Kontakt osoba",
    "responsible_person": "Odgovorno lice", "code": "Šifra ili oznaka", "serial_number": "Serijski brojevi",
    "proof_of_purchase": "Račun / dokaz kupovine", "invoice_number": "Broj fakture", "delivery_note_number": "Broj otpremnice",
    "price": "Cena", "purchase_price": "Nabavna cena", "quantity": "Količina", "prefix": "Prefiks", "suffix": "Sufiks",
}


@event.listens_for(SyncMixin, "before_insert", propagate=True)
@event.listens_for(SyncMixin, "before_update", propagate=True)
def _fits_server(_mapper: Any, _connection: Any, row: Any) -> None:
    """SQLite ne sprovodi dužinu polja, a PostgreSQL sprovodi: bez ove provere server bi odbio ono što je računar sačuvao
    bez veze (ADR-074). Gleda se samo ono što se menja, da stariji predugačak podatak ne smeta drugim izmenama."""
    state = inspect(row)
    for attr in state.mapper.column_attrs:
        value, kind = state.dict.get(attr.key), attr.columns[0].type
        if not isinstance(value, (str, Decimal)) or not state.attrs[attr.key].history.has_changes():
            continue
        name = FIELD_NAMES.get(attr.key, "Podatak")
        if isinstance(value, Decimal):
            if isinstance(kind, Numeric) and kind.precision and abs(value) >= 10 ** (kind.precision - (kind.scale or 0)):
                raise ValidationError(f"{name}: broj je prevelik. Proverite da nije upisan bar-kod ili serijski broj.")
            continue
        if "\0" in value:  # PostgreSQL ne prima nulti znak (nevidljiv, iz nalepljenog teksta)
            value = value.replace("\0", "")
            setattr(row, attr.key, value)
        if isinstance(kind, String) and kind.length and len(value) > kind.length:
            raise ValidationError(f"{name}: najviše {kind.length} znakova, a upisano je {len(value)}.")


def tenant_fk(col: str, table: str, name: str) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(["tenant_id", col], [f"{table}.tenant_id", f"{table}.id"],
                                name=name)


# --------------------------------------------------------------------------- platforma
class Tenant(SyncMixin, Base):
    __tablename__ = "tenants"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20), default="active")
    __table_args__ = (CheckConstraint("status IN ('active','suspended')", name="ck_tenant_status"),)


class User(SyncMixin, Base):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    username: Mapped[str] = mapped_column(String(80), unique=True)
    display_name: Mapped[str] = mapped_column(String(200))
    password_hash: Mapped[str] = mapped_column(String(255))
    is_platform_owner: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Role(Base):
    __tablename__ = "roles"
    code: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(100))


class Permission(Base):
    __tablename__ = "permissions"
    code: Mapped[str] = mapped_column(String(40), primary_key=True)
    description: Mapped[str] = mapped_column(String(200))


class RolePermission(Base):
    __tablename__ = "role_permissions"
    role_code: Mapped[str] = mapped_column(ForeignKey("roles.code"), primary_key=True)
    permission_code: Mapped[str] = mapped_column(ForeignKey("permissions.code"), primary_key=True)


class TenantUser(SyncMixin, Base):
    __tablename__ = "tenant_users"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    role_code: Mapped[str] = mapped_column(ForeignKey("roles.code"))  # šablon prava (radno mesto)
    # pojedinačna prava, npr. „create,edit,export“; NULL = prava šablona (ADR-032)
    permissions: Mapped[str | None] = mapped_column(String(200), nullable=True, default=None)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # nalog prodavnice (ADR-038): imena prodavaca koji rade pod ovim nalogom, jedno po redu; NULL = lični nalog
    sellers: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)
    __table_args__ = (UniqueConstraint("tenant_id", "user_id", name="uq_tenant_user"),
                      UniqueConstraint("tenant_id", "id", name="uq_tenant_users_tid"))


class UserPermission(SyncMixin, Base):
    """Opseg korisnika u firmi (pravno lice / prodavnica / modul). Bez zapisa = cela firma."""

    __tablename__ = "user_permissions"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    tenant_user_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    business_entity_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    store_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    module: Mapped[str | None] = mapped_column(String(3))
    __table_args__ = (
        tenant_fk("tenant_user_id", "tenant_users", "fk_up_tenant_user"),
        tenant_fk("business_entity_id", "business_entities", "fk_up_entity"),
        tenant_fk("store_id", "stores", "fk_up_store"),
    )


class SupportAccessGrant(Base):
    """Vremenski ograničeno odobrenje pristupa vlasnika platforme podacima firme."""

    __tablename__ = "support_access_grants"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"))
    granted_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    grantee_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    reason: Mapped[str] = mapped_column(String(500))
    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    valid_until: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# --------------------------------------------------------------------------- organizacija
class BusinessEntity(SyncMixin, Base):
    __tablename__ = "business_entities"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"))
    name: Mapped[str] = mapped_column(String(200))
    full_name: Mapped[str] = mapped_column(String(300), default="")
    pib: Mapped[str] = mapped_column(String(13), default="")
    maticni_broj: Mapped[str] = mapped_column(String(13), default="")
    address: Mapped[str] = mapped_column(String(200), default="")
    city: Mapped[str] = mapped_column(String(100), default="")
    postal_code: Mapped[str] = mapped_column(String(10), default="")
    phone: Mapped[str] = mapped_column(String(50), default="")
    email: Mapped[str] = mapped_column(String(200), default="")
    website: Mapped[str] = mapped_column(String(200), default="")
    responsible_person: Mapped[str] = mapped_column(String(200), default="")
    logo_ref: Mapped[str | None] = mapped_column(String(64))
    # pismo PDF dokumenata: latinica | cirilica (ADR-022)
    document_script: Mapped[str] = mapped_column(String(10), default="latinica", server_default="latinica")
    # šablon izgleda dokumenata, JSON po docs/documents/SABLON-DOKUMENATA.md; prazno = podrazumevani (ADR-025)
    document_style: Mapped[str] = mapped_column(Text, default="", server_default="")
    # delatnosti (ADR-041), razdvojene zarezom – određuju koje se vrste robe nude; prazno = samo osnovne
    activities: Mapped[str] = mapped_column(Text, default="", server_default="")
    extra: Mapped[dict[str, Any]] = mapped_column(default=dict)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (UniqueConstraint("tenant_id", "id", name="uq_business_entities_tid"),)


class Store(SyncMixin, Base):
    __tablename__ = "stores"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    business_entity_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    name: Mapped[str] = mapped_column(String(200))
    code: Mapped[str] = mapped_column(String(20), default="")
    address: Mapped[str] = mapped_column(String(200), default="")
    city: Mapped[str] = mapped_column(String(100), default="")
    postal_code: Mapped[str] = mapped_column(String(10), default="")
    phone: Mapped[str] = mapped_column(String(50), default="")
    email: Mapped[str] = mapped_column(String(200), default="")
    responsible_person: Mapped[str] = mapped_column(String(200), default="")
    extra: Mapped[dict[str, Any]] = mapped_column(default=dict)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # računar koji jedini unosi nove reklamacije prodavnice, i bez veze (ADR-045); prazno = svi, uz vezu
    device_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    device_name: Mapped[str | None] = mapped_column(String(200))
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_stores_tid"),
        tenant_fk("business_entity_id", "business_entities", "fk_store_entity"),
    )


class NumberingSequence(SyncMixin, Base):
    """B2C: jedna sekvenca po prodavnici. B2B: jedna sekvenca po pravnom licu."""

    __tablename__ = "numbering_sequences"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    business_entity_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    store_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    module: Mapped[str] = mapped_column(String(3))
    pattern: Mapped[str] = mapped_column(String(60), default="{broj}")
    prefix: Mapped[str] = mapped_column(String(20), default="")
    suffix: Mapped[str] = mapped_column(String(20), default="")
    digits: Mapped[int] = mapped_column(Integer, default=0)
    start_number: Mapped[int] = mapped_column(Integer, default=1)
    next_number: Mapped[int] = mapped_column(Integer, default=1)
    yearly_reset: Mapped[bool] = mapped_column(Boolean, default=False)
    current_year: Mapped[int | None] = mapped_column(Integer)
    __table_args__ = (
        tenant_fk("business_entity_id", "business_entities", "fk_seq_entity"),
        tenant_fk("store_id", "stores", "fk_seq_store"),
        CheckConstraint("module IN ('B2B','B2C')", name="ck_seq_module"),
        CheckConstraint("(module='B2C' AND store_id IS NOT NULL) OR "
                        "(module='B2B' AND store_id IS NULL)", name="ck_seq_scope"),
        CheckConstraint("next_number >= 1 AND start_number >= 1", name="ck_seq_positive"),
        Index("uq_seq_b2c_store", "store_id", unique=True,
              sqlite_where=text("module='B2C'"), postgresql_where=text("module='B2C'")),
        Index("uq_seq_b2b_entity", "business_entity_id", unique=True,
              sqlite_where=text("module='B2B'"), postgresql_where=text("module='B2B'")),
    )


# --------------------------------------------------------------------------- šifarnici
class Customer(SyncMixin, Base):
    __tablename__ = "customers"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"))
    # poslovni partner pripada pravnom licu (ADR-042); prazno = zajednički (unet ranije) ili potrošač
    business_entity_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    kind: Mapped[str] = mapped_column(String(10))  # person | company
    name: Mapped[str] = mapped_column(String(200))
    address: Mapped[str] = mapped_column(String(200), default="")
    city: Mapped[str] = mapped_column(String(100), default="")
    postal_code: Mapped[str] = mapped_column(String(10), default="")
    phone: Mapped[str] = mapped_column(String(50), default="")
    email: Mapped[str] = mapped_column(String(200), default="")
    pib: Mapped[str] = mapped_column(String(13), default="")
    maticni_broj: Mapped[str] = mapped_column(String(13), default="")
    contact_person: Mapped[str] = mapped_column(String(200), default="")
    contract_terms: Mapped[str] = mapped_column(Text, default="")
    agreed_response_days: Mapped[int | None] = mapped_column(Integer)
    agreed_resolution_days: Mapped[int | None] = mapped_column(Integer)
    agreed_day_type: Mapped[str] = mapped_column(String(10), default="calendar")
    __table_args__ = (UniqueConstraint("tenant_id", "id", name="uq_customers_tid"),
                      tenant_fk("business_entity_id", "business_entities", "fk_customer_entity"),
                      CheckConstraint("kind IN ('person','company')", name="ck_customer_kind"),
                      Index("ix_customers_name", "tenant_id", "name"))


class Supplier(SyncMixin, Base):
    __tablename__ = "suppliers"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"))
    name: Mapped[str] = mapped_column(String(200))
    pib: Mapped[str] = mapped_column(String(13), default="")
    address: Mapped[str] = mapped_column(String(200), default="")
    phone: Mapped[str] = mapped_column(String(50), default="")
    email: Mapped[str] = mapped_column(String(200), default="")
    __table_args__ = (UniqueConstraint("tenant_id", "id", name="uq_suppliers_tid"),)


class Product(SyncMixin, Base):
    __tablename__ = "products"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    business_entity_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)  # prazno = zajednički (unet pre ADR-042)
    code: Mapped[str] = mapped_column(String(60), default="")
    name: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(20), default="ostalo")
    supplier_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_products_tid"),
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_product_tenant"),
        tenant_fk("supplier_id", "suppliers", "fk_product_supplier"),
        tenant_fk("business_entity_id", "business_entities", "fk_product_entity"),
        Index("ix_products_name", "tenant_id", "name"),
        Index("ix_products_code", "tenant_id", "code"),
    )


# --------------------------------------------------------------------------- reklamacije
class Complaint(SyncMixin, Base):
    __tablename__ = "complaints"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    business_entity_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    store_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    customer_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    sequence_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("numbering_sequences.id"))
    module: Mapped[str] = mapped_column(String(3))
    number: Mapped[int] = mapped_column(Integer)
    number_year: Mapped[int] = mapped_column(Integer)
    number_display: Mapped[str] = mapped_column(String(60))
    status: Mapped[str] = mapped_column(String(30))
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    receipt_method: Mapped[str] = mapped_column(String(20))
    proof_of_purchase: Mapped[str] = mapped_column(String(200), default="")
    purchase_date: Mapped[date | None] = mapped_column(Date)
    goods_category: Mapped[str] = mapped_column(String(20), default="ostalo")
    defect_description: Mapped[str] = mapped_column(Text, default="")
    consumer_statement: Mapped[str] = mapped_column(Text, default="")
    consumer_request: Mapped[str | None] = mapped_column(String(20))
    consumer_request_note: Mapped[str] = mapped_column(Text, default="")
    employee_note: Mapped[str] = mapped_column(Text, default="")
    seller_name: Mapped[str | None] = mapped_column(String(200))  # prodavac koji je primio (nalog prodavnice)
    # roba poslata na pregled (servis / magacin) – ADR-038
    inspection_place: Mapped[str | None] = mapped_column(String(200))
    inspection_sent_on: Mapped[date | None] = mapped_column(Date)
    inspection_returned_on: Mapped[date | None] = mapped_column(Date)
    # snimci podataka u trenutku prijema (istorija se ne menja izmenom šifarnika)
    entity_snapshot: Mapped[dict[str, Any]] = mapped_column(default=dict)
    store_snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    customer_snapshot: Mapped[dict[str, Any]] = mapped_column(default=dict)
    # B2B
    invoice_number: Mapped[str] = mapped_column(String(60), default="")
    delivery_note_number: Mapped[str] = mapped_column(String(60), default="")
    delivery_date: Mapped[date | None] = mapped_column(Date)
    contract_terms: Mapped[str] = mapped_column(Text, default="")
    agreed_response_days: Mapped[int | None] = mapped_column(Integer)
    agreed_resolution_days: Mapped[int | None] = mapped_column(Integer)
    agreed_day_type: Mapped[str | None] = mapped_column(String(10))
    # zakonska evidencija (čl. 63 ZZP 35/2026)
    resolved_on_receipt: Mapped[bool] = mapped_column(Boolean, default=False)
    receipt_confirmation_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision: Mapped[str | None] = mapped_column(String(30))
    decision_reason: Mapped[str] = mapped_column(Text, default="")
    proposed_resolution: Mapped[str] = mapped_column(Text, default="")
    response_sent_at: Mapped[date | None] = mapped_column(Date)
    response_delivered_at: Mapped[date | None] = mapped_column(Date)
    response_delivery_method: Mapped[str | None] = mapped_column(String(30))  # lično | pošta | e-mail | …
    consumer_reply_received_at: Mapped[date | None] = mapped_column(Date)
    consumer_agreed: Mapped[bool | None] = mapped_column(Boolean)
    extension_until: Mapped[date | None] = mapped_column(Date)
    extension_reason: Mapped[str] = mapped_column(Text, default="")
    extension_consent_at: Mapped[date | None] = mapped_column(Date)
    resolution_method: Mapped[str] = mapped_column(Text, default="")
    resolved_at: Mapped[date | None] = mapped_column(Date)
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_complaints_tid"),
        UniqueConstraint("sequence_id", "number_year", "number", name="uq_complaint_number"),
        tenant_fk("business_entity_id", "business_entities", "fk_complaint_entity"),
        tenant_fk("store_id", "stores", "fk_complaint_store"),
        tenant_fk("customer_id", "customers", "fk_complaint_customer"),
        CheckConstraint("module IN ('B2B','B2C')", name="ck_complaint_module"),
        CheckConstraint("(module='B2C' AND store_id IS NOT NULL) OR module='B2B'",
                        name="ck_complaint_b2c_store"),
        Index("ix_complaints_lookup", "tenant_id", "business_entity_id", "module", "store_id"),
        Index("ix_complaints_number", "tenant_id", "number_display"),
        Index("ix_complaints_status", "tenant_id", "status"),
        Index("ix_complaints_received", "tenant_id", "received_at"),
        Index("ix_complaints_purchase", "tenant_id", "purchase_date"),
    )


class ComplaintItem(SyncMixin, Base):
    __tablename__ = "complaint_items"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    complaint_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    product_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    name: Mapped[str] = mapped_column(String(200))
    code: Mapped[str] = mapped_column(String(60), default="")
    serial_number: Mapped[str] = mapped_column(String(2000), default="")  # jedan po redu (ADR-026)
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), default=Decimal(1))
    price: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    purchase_price: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    defect_description: Mapped[str] = mapped_column(Text, default="")
    __table_args__ = (
        tenant_fk("complaint_id", "complaints", "fk_item_complaint"),
        tenant_fk("product_id", "products", "fk_item_product"),
        CheckConstraint("quantity > 0", name="ck_item_qty"),
        Index("ix_items_complaint", "complaint_id"),
        Index("ix_items_name", "tenant_id", "name"),
        Index("ix_items_serial", "tenant_id", "serial_number"),
    )


class ComplaintStatusHistory(Base):
    __tablename__ = "complaint_status_history"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    complaint_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    from_status: Mapped[str | None] = mapped_column(String(30))
    to_status: Mapped[str] = mapped_column(String(30))
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    note: Mapped[str] = mapped_column(Text, default="")
    seller_name: Mapped[str | None] = mapped_column(String(200))  # izabrani prodavac (nalog prodavnice)
    __table_args__ = (tenant_fk("complaint_id", "complaints", "fk_hist_complaint"),
                      Index("ix_hist_complaint", "complaint_id"))


class ComplaintDocument(SyncMixin, Base):
    __tablename__ = "complaint_documents"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    complaint_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    kind: Mapped[str] = mapped_column(String(20))  # foto | racun | dokument | generisan | video
    filename: Mapped[str] = mapped_column(String(255))
    mime_type: Mapped[str] = mapped_column(String(100), default="application/octet-stream")
    size: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    blob_id: Mapped[uuid.UUID] = mapped_column(Uuid)  # ID u bazi priloga
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (tenant_fk("complaint_id", "complaints", "fk_doc_complaint"),
                      Index("ix_docs_complaint", "complaint_id"))


class ComplaintDeadline(Base):
    __tablename__ = "complaint_deadlines"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    complaint_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    kind: Mapped[str] = mapped_column(String(20))
    due_date: Mapped[date] = mapped_column(Date)
    rule_code: Mapped[str | None] = mapped_column(String(60))
    fulfilled_at: Mapped[date | None] = mapped_column(Date)
    requires_legal_review: Mapped[bool] = mapped_column(Boolean, default=False)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    note: Mapped[str] = mapped_column(Text, default="")
    __table_args__ = (tenant_fk("complaint_id", "complaints", "fk_deadline_complaint"),
                      UniqueConstraint("complaint_id", "kind", name="uq_deadline_kind"),
                      Index("ix_deadlines_due", "tenant_id", "due_date"))


class LegalRule(Base):
    """Zakonska pravila – podaci, ne kod. Globalna (važe za sve firme)."""

    __tablename__ = "legal_rules"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    code: Mapped[str] = mapped_column(String(60), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(20))
    legal_basis: Mapped[str] = mapped_column(String(200))
    article: Mapped[str] = mapped_column(String(60))
    days: Mapped[int] = mapped_column(Integer)
    day_type: Mapped[str] = mapped_column(String(10), default="calendar")
    shift_if_nonworking: Mapped[bool] = mapped_column(Boolean, default=False)
    category: Mapped[str | None] = mapped_column(String(20))  # None = sve kategorije
    module: Mapped[str] = mapped_column(String(3), default="B2C")
    valid_from: Mapped[date] = mapped_column(Date)
    valid_to: Mapped[date | None] = mapped_column(Date)
    requires_legal_review: Mapped[bool] = mapped_column(Boolean, default=True)
    note: Mapped[str] = mapped_column(Text, default="")


class Holiday(Base):
    __tablename__ = "holidays"
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    name: Mapped[str] = mapped_column(String(100))


class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    complaint_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    kind: Mapped[str] = mapped_column(String(40))
    remind_on: Mapped[date] = mapped_column(Date)
    due_date: Mapped[date] = mapped_column(Date)
    message: Mapped[str] = mapped_column(String(300))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # staro (zajedničko); ne koristi se – ADR-039
    __table_args__ = (tenant_fk("complaint_id", "complaints", "fk_notif_complaint"),
                      UniqueConstraint("complaint_id", "kind", "remind_on", name="uq_notification"),
                      Index("ix_notif_remind", "tenant_id", "remind_on"))


class NotificationRead(Base):
    """Ko je pročitao koji podsetnik (ADR-039) – svaki korisnik za sebe. Vezano za reklamaciju, vrstu i dan,
    ne za ``notifications.id``: podsetnici se pri svakom preračunavanju rokova prave iznova."""

    __tablename__ = "notification_reads"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    complaint_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    kind: Mapped[str] = mapped_column(String(40))
    remind_on: Mapped[date] = mapped_column(Date)
    read_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    __table_args__ = (tenant_fk("complaint_id", "complaints", "fk_notif_read_complaint"),
                      UniqueConstraint("user_id", "complaint_id", "kind", "remind_on", name="uq_notification_read"))


class AuditLog(Base):
    """Append-only (trigeri u migraciji zabranjuju UPDATE i DELETE) + heš lanac."""

    __tablename__ = "audit_logs"
    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id: Mapped[uuid.UUID] = mapped_column(Uuid, unique=True, default=new_id)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    action: Mapped[str] = mapped_column(String(60))
    object_type: Mapped[str] = mapped_column(String(60))
    object_id: Mapped[str | None] = mapped_column(String(64))
    details: Mapped[dict[str, Any]] = mapped_column(default=dict)
    prev_hash: Mapped[str] = mapped_column(String(64))
    hash: Mapped[str] = mapped_column(String(64))
    __table_args__ = (Index("ix_audit_object", "object_type", "object_id"),
                      Index("ix_audit_tenant_time", "tenant_id", "occurred_at"))


# --------------------------------------------------------------------------- budućnost (samo šema)
class License(SyncMixin, Base):
    __tablename__ = "licenses"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"))
    plan: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(20))
    valid_from: Mapped[date] = mapped_column(Date)
    valid_to: Mapped[date | None] = mapped_column(Date)
    max_users: Mapped[int | None] = mapped_column(Integer)
    max_devices: Mapped[int | None] = mapped_column(Integer)


class Subscription(SyncMixin, Base):
    __tablename__ = "subscriptions"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"))
    plan: Mapped[str] = mapped_column(String(40))
    period: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20))
    started_at: Mapped[date] = mapped_column(Date)
    ends_at: Mapped[date | None] = mapped_column(Date)


class Device(SyncMixin, Base):
    __tablename__ = "devices"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    name: Mapped[str] = mapped_column(String(200))
    os: Mapped[str] = mapped_column(String(100))
    app_version: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), default="active")
    registered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    offline_access_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SyncState(Base):
    __tablename__ = "sync_state"
    scope: Mapped[str] = mapped_column(String(60), primary_key=True)
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cursor: Mapped[str | None] = mapped_column(String(200))
    last_error: Mapped[str | None] = mapped_column(Text)


class PendingChange(Base):
    __tablename__ = "pending_changes"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    entity: Mapped[str] = mapped_column(String(60))
    entity_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    operation: Mapped[str] = mapped_column(String(10))
    base_version: Mapped[int | None] = mapped_column(Integer)
    payload: Mapped[dict[str, Any]] = mapped_column(default=dict)
    user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# --------------------------------------------------------------------------- baza priloga
class AttachmentBase(DeclarativeBase):
    pass


class BlobChunk(AttachmentBase):
    """Sadržaj priloga u zasebnoj (šifrovanoj) bazi, u blokovima od 1 MB."""

    __tablename__ = "blob_chunks"
    blob_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    chunk_index: Mapped[int] = mapped_column(Integer, primary_key=True)
    data: Mapped[bytes] = mapped_column(LargeBinary)


class Blob(AttachmentBase):
    __tablename__ = "blobs"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    sha256: Mapped[str] = mapped_column(String(64))
    size: Mapped[int] = mapped_column(Integer)
    chunks: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
