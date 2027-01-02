"""Pravna lica, prodavnice i podešavanja numeracije."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, fields
from datetime import date

from sqlalchemy import delete, select

from reklamacije.core.contact import sort_contact
from reklamacije.core.complaints import activities
from reklamacije.core.complaints.enums import DocumentScript
from reklamacije.core.documents.style import DEFAULT_STYLE, DocumentStyle, parse_style, stored_style, style_to_json
from reklamacije.core.errors import NotFound, ValidationError
from reklamacije.core.numbering.format import validate_pattern
from reklamacije.core.security.permissions import Action, AuthContext
from reklamacije.core.services import audit, numbering
from reklamacije.core.services.base import ServiceBase
from reklamacije.core.text import natural_key
from reklamacije.infrastructure.database.models import (
    AuditLog, BusinessEntity, Complaint, NumberingSequence, Store, TenantUser, User, UserPermission,
)


@dataclass
class EntityData:
    name: str
    full_name: str = ""
    pib: str = ""
    maticni_broj: str = ""
    address: str = ""
    city: str = ""
    postal_code: str = ""
    phone: str = ""
    email: str = ""
    website: str = ""
    responsible_person: str = ""
    document_script: str = "latinica"  # pismo PDF dokumenata (DocumentScript)

    def __post_init__(self) -> None:  # e-mail upisan u polje za telefon (ili obrnuto) – na svoje mesto
        self.phone, self.email = sort_contact(self.phone, self.email)


@dataclass
class StoreData:
    name: str
    code: str = ""
    address: str = ""
    city: str = ""
    postal_code: str = ""
    phone: str = ""
    email: str = ""
    responsible_person: str = ""

    def __post_init__(self) -> None:  # e-mail upisan u polje za telefon (ili obrnuto) – na svoje mesto
        self.phone, self.email = sort_contact(self.phone, self.email)


@dataclass
class NumberingSettings:
    pattern: str = "{broj}"
    prefix: str = ""
    suffix: str = ""
    digits: int = 0
    start_number: int = 1
    next_number: int | None = None  # None = ne menja se
    yearly_reset: bool = False


def _validate_entity(d: EntityData) -> None:
    if not d.name.strip():
        raise ValidationError("Naziv firme je obavezan.")
    if d.pib and not (d.pib.isdigit() and len(d.pib) == 9):
        raise ValidationError("PIB mora imati tačno 9 cifara.")
    if d.maticni_broj and not (d.maticni_broj.isdigit() and len(d.maticni_broj) == 8):
        raise ValidationError("Matični broj mora imati tačno 8 cifara.")
    if d.document_script not in {s.value for s in DocumentScript}:
        raise ValidationError("Pismo dokumenata mora biti latinica ili ćirilica.")


def _as_dict(obj: object) -> dict[str, object]:
    return {f.name: getattr(obj, f.name) for f in fields(obj)}  # type: ignore[arg-type]


class OrgService(ServiceBase):
    def _tid(self, ctx: AuthContext) -> uuid.UUID:
        if ctx.tenant_id is None:
            raise ValidationError("Izaberite firmu.")
        ctx.require(Action.MANAGE_ORG)
        return ctx.tenant_id

    def create_business_entity(self, ctx: AuthContext, data: EntityData) -> uuid.UUID:
        tid = self._tid(ctx)
        _validate_entity(data)
        with self.store.session() as s, s.begin():
            e = BusinessEntity(tenant_id=tid, created_by=ctx.user_id, **_as_dict(data))
            s.add(e)
            s.flush()
            s.add(NumberingSequence(tenant_id=tid, business_entity_id=e.id, store_id=None,
                                    module="B2B", created_by=ctx.user_id))
            audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=tid,
                         action="pravno_lice.kreirano", object_type="business_entity", object_id=e.id)
            return e.id

    def update_business_entity(self, ctx: AuthContext, entity_id: uuid.UUID, data: EntityData) -> None:
        tid = self._tid(ctx)
        _validate_entity(data)
        with self.store.session() as s, s.begin():
            e = self._entity(s, tid, entity_id)
            for k, v in _as_dict(data).items():
                setattr(e, k, v)
            e.updated_by, e.version = ctx.user_id, e.version + 1
            audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=tid,
                         action="pravno_lice.izmenjeno", object_type="business_entity", object_id=e.id)

    def set_activities(self, ctx: AuthContext, entity_id: uuid.UUID, values: list[str]) -> None:
        """Delatnosti pravnog lica (ADR-041) – određuju koje se vrste robe nude pri unosu."""
        tid = self._tid(ctx)
        if set(values) - {v for v, _name, _cats in activities.ACTIVITIES}:
            raise ValidationError("Nepoznata delatnost – izaberite je sa liste.")
        stored = activities.pack(values)
        with self.store.session() as s, s.begin():
            e = self._entity(s, tid, entity_id)
            if e.activities == stored:
                return
            e.activities, e.updated_by, e.version = stored, ctx.user_id, e.version + 1
            audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=tid,
                         action="pravno_lice.delatnosti", object_type="business_entity", object_id=e.id,
                         details={"delatnosti": stored})

    def set_document_style(self, ctx: AuthContext, entity_id: uuid.UUID, style_json: str | None) -> DocumentStyle:
        """Uvoz šablona izgleda dokumenata (strogo proveren JSON); ``None`` vraća podrazumevani izgled."""
        tid = self._tid(ctx)
        style = DEFAULT_STYLE if style_json is None else parse_style(style_json)
        stored = "" if style.is_default else style_to_json(style)
        with self.store.session() as s, s.begin():
            e = self._entity(s, tid, entity_id)
            e.document_style, e.updated_by, e.version = stored, ctx.user_id, e.version + 1
            audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=tid,
                         action="pravno_lice.sablon" if stored else "pravno_lice.sablon_podrazumevani",
                         object_type="business_entity", object_id=e.id, details={"naziv": style.name[:60]})
        return style

    def document_style(self, ctx: AuthContext, entity_id: uuid.UUID) -> DocumentStyle:
        if ctx.tenant_id is None:
            raise ValidationError("Izaberite firmu.")
        ctx.require_any(Action.VIEW)
        with self.store.session() as s:
            e = self._entity(s, ctx.tenant_id, entity_id)
            return stored_style(e.document_style)

    def set_logo(self, ctx: AuthContext, entity_id: uuid.UUID, data: bytes | None) -> None:
        """Logo za dokumente (PNG ili JPEG, najviše 2 MB). ``None`` uklanja logo."""
        tid = self._tid(ctx)
        ref = None
        if data is not None:
            if len(data) > 2 * 1024 * 1024:
                raise ValidationError("Logo može imati najviše 2 MB.")
            if not (data.startswith(b"\x89PNG\r\n\x1a\n") or data.startswith(b"\xff\xd8\xff")):
                raise ValidationError("Logo mora biti slika u PNG ili JPEG formatu.")
            ref = self.blobs.put(data)[0].hex
        with self.store.session() as s, s.begin():
            e = self._entity(s, tid, entity_id)
            e.logo_ref, e.updated_by, e.version = ref, ctx.user_id, e.version + 1
            audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=tid,
                         action="pravno_lice.logo" if ref else "pravno_lice.logo_uklonjen",
                         object_type="business_entity", object_id=e.id)

    def get_logo(self, ctx: AuthContext, entity_id: uuid.UUID) -> bytes | None:
        if ctx.tenant_id is None:
            return None
        ctx.require_any(Action.VIEW)
        with self.store.session() as s:
            e = s.get(BusinessEntity, entity_id)
            if e is None or e.tenant_id != ctx.tenant_id or not e.logo_ref:
                return None
            ref = e.logo_ref
        return self.blobs.get(uuid.UUID(ref))

    def get_business_entity(self, ctx: AuthContext, entity_id: uuid.UUID) -> BusinessEntity:
        if ctx.tenant_id is None:
            raise ValidationError("Izaberite firmu.")
        ctx.require_any(Action.VIEW)
        with self.store.session() as s:
            return self._entity(s, ctx.tenant_id, entity_id)

    def get_store(self, ctx: AuthContext, store_id: uuid.UUID) -> Store:
        if ctx.tenant_id is None:
            raise ValidationError("Izaberite firmu.")
        ctx.require_any(Action.VIEW)
        with self.store.session() as s:
            st = s.get(Store, store_id)
            if st is None or st.tenant_id != ctx.tenant_id:
                raise NotFound("Prodavnica nije pronađena.")
            return st

    def archive_business_entity(self, ctx: AuthContext, entity_id: uuid.UUID) -> None:
        tid = self._tid(ctx)
        with self.store.session() as s, s.begin():
            e = self._entity(s, tid, entity_id)
            e.archived_at = self.clock()
            audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=tid,
                         action="pravno_lice.arhivirano", object_type="business_entity", object_id=e.id)

    def _entity(self, s, tid: uuid.UUID, entity_id: uuid.UUID) -> BusinessEntity:  # noqa: ANN001
        e = s.get(BusinessEntity, entity_id)
        if e is None or e.tenant_id != tid:
            raise NotFound("Pravno lice nije pronađeno.")
        return e

    def list_business_entities(self, ctx: AuthContext) -> list[BusinessEntity]:
        if ctx.tenant_id is None:
            return []
        ctx.require_any(Action.VIEW)
        with self.store.session() as s:
            return sorted(s.scalars(select(BusinessEntity).where(
                BusinessEntity.tenant_id == ctx.tenant_id, BusinessEntity.archived_at.is_(None))),
                key=lambda e: natural_key(e.name))

    def create_store(self, ctx: AuthContext, entity_id: uuid.UUID, data: StoreData,
                     numbering_settings: NumberingSettings | None = None) -> uuid.UUID:
        tid = self._tid(ctx)
        if not data.name.strip():
            raise ValidationError("Naziv prodavnice je obavezan.")
        ns = numbering_settings or NumberingSettings()
        validate_pattern(ns.pattern)
        with self.store.session() as s, s.begin():
            self._entity(s, tid, entity_id)
            st = Store(tenant_id=tid, business_entity_id=entity_id, created_by=ctx.user_id, **_as_dict(data))
            s.add(st)
            s.flush()
            start = max(1, ns.start_number)
            s.add(NumberingSequence(tenant_id=tid, business_entity_id=entity_id, store_id=st.id,
                                    module="B2C", pattern=ns.pattern, prefix=ns.prefix,
                                    suffix=ns.suffix, digits=ns.digits, start_number=start,
                                    next_number=ns.next_number or start, yearly_reset=ns.yearly_reset,
                                    created_by=ctx.user_id))
            audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=tid,
                         action="prodavnica.kreirana", object_type="store", object_id=st.id)
            return st.id

    def update_store(self, ctx: AuthContext, store_id: uuid.UUID, data: StoreData,
                     active: bool = True) -> None:
        """Izmena ne menja već evidentirane reklamacije (one čuvaju snimak podataka)."""
        tid = self._tid(ctx)
        if not data.name.strip():
            raise ValidationError("Naziv prodavnice je obavezan.")
        with self.store.session() as s, s.begin():
            st = s.get(Store, store_id)
            if st is None or st.tenant_id != tid:
                raise NotFound("Prodavnica nije pronađena.")
            for k, v in _as_dict(data).items():
                setattr(st, k, v)
            st.is_active, st.updated_by, st.version = active, ctx.user_id, st.version + 1
            audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=tid,
                         action="prodavnica.izmenjena", object_type="store", object_id=st.id)

    def delete_store(self, ctx: AuthContext, store_id: uuid.UUID) -> None:
        """Brisanje samo prodavnice bez ijedne reklamacije (npr. unete greškom – ADR-069); ostale se isključuju."""
        tid = self._tid(ctx)
        with self.store.session() as s, s.begin():
            st = s.get(Store, store_id)
            if st is None or st.tenant_id != tid:
                raise NotFound("Prodavnica nije pronađena.")
            # isti redosled brava kao pri unosu (numeracija, pa prodavnica): unos koji je u toku prvo se završi
            seq = numbering.lock(s, numbering.sequence_for(s, tid, "B2C", st.business_entity_id, st.id).id)
            if seq is None:  # u međuvremenu ju je obrisao neko drugi
                raise NotFound("Prodavnica nije pronađena.")
            s.refresh(st, with_for_update=True)
            if s.scalar(select(Complaint.id).where(Complaint.store_id == st.id).limit(1)) is not None:
                raise ValidationError("Prodavnica ima reklamacije, pa se ne može obrisati. Isključite je: Izmeni prodavnicu "
                                      "i numeraciju… → skinite „Aktivna“.")
            # i računar koji više nije određen može da ima neposlate reklamacije: server to ne zna, a brisanje bi mu
            # zaustavilo sinhronizaciju
            if st.device_id is not None or s.scalar(select(AuditLog.id).where(
                    AuditLog.tenant_id == tid, AuditLog.action == "prodavnica.racunar",
                    AuditLog.object_id == str(st.id)).limit(1)) is not None:
                raise ValidationError("Prodavnica je imala računar za unos, a na njemu mogu biti neposlate reklamacije, pa se ne može "
                                      "obrisati. Isključite je: Izmeni prodavnicu i numeraciju… → skinite „Aktivna“.")
            # bez opsega bi korisnik video celu firmu, zato se važeći opseg ne briše sam
            users = s.scalars(select(User.username).join(TenantUser, TenantUser.user_id == User.id).join(
                UserPermission, UserPermission.tenant_user_id == TenantUser.id).where(
                UserPermission.store_id == st.id, UserPermission.deleted_at.is_(None)).distinct().order_by(User.username)).all()
            if users:
                raise ValidationError(f"Prodavnica je u opsegu korisnika: {', '.join(users)}. U delu Korisnici prvo promenite opseg "
                                      "(isključeni se vide uz „Prikaži i neaktivne“).")
            name = st.name
            s.execute(delete(UserPermission).where(UserPermission.store_id == st.id))  # ostali su samo nekadašnji opsezi
            s.delete(seq)
            s.flush()  # redom: numeracija, prodavnica (strani ključevi)
            s.delete(st)
            s.flush()
            audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=tid, action="prodavnica.obrisana",
                         object_type="store", object_id=store_id, details={"naziv": name})

    def assign_device(self, ctx: AuthContext, store_id: uuid.UUID, device_id: uuid.UUID | None, device_name: str,
                      next_number: int | None = None) -> None:
        """Računar koji jedini unosi nove reklamacije prodavnice, i bez veze (ADR-045); ``None`` – svi, uz vezu.

        Poziva ga server pošto proveri računar. ``next_number`` – sledeći broj kada se menja računar (veći od
        poslednjeg na papirnim potvrdama), da se ne ponovi broj koji je stari računar dodelio bez veze."""
        tid = self._tid(ctx)
        with self.store.session() as s, s.begin():
            st = s.get(Store, store_id)
            if st is None or st.tenant_id != tid:
                raise NotFound("Prodavnica nije pronađena.")
            seq = numbering.lock(s, numbering.sequence_for(s, tid, "B2C", st.business_entity_id, st.id).id)
            assert seq is not None
            s.refresh(st)
            if next_number is not None:
                year = self.clock().astimezone().year  # brojač može još da stoji u prošloj godini (ADR-081)
                expected = numbering.next_for(s, seq, year)
                if next_number < expected:
                    raise ValidationError(f"Sledeći broj ne može biti manji od {expected}.")
                seq.next_number, seq.current_year, seq.version = next_number, year, seq.version + 1
            old = st.device_id
            st.device_id, st.device_name = device_id, (device_name[:200] if device_id else None)
            st.updated_by, st.version = ctx.user_id, st.version + 1
            audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=tid, action="prodavnica.racunar",
                         object_type="store", object_id=st.id,
                         details={"stari": str(old) if old else "", "novi": str(device_id) if device_id else "",
                                  "sledeci": seq.next_number})

    def list_stores(self, ctx: AuthContext, entity_id: uuid.UUID) -> list[Store]:
        if ctx.tenant_id is None:
            return []
        ctx.require_any(Action.VIEW)
        with self.store.session() as s:
            return sorted(s.scalars(select(Store).where(Store.tenant_id == ctx.tenant_id,
                                                        Store.business_entity_id == entity_id)),
                          key=lambda st: natural_key(st.name))

    def set_numbering(self, ctx: AuthContext, sequence_id: uuid.UUID, ns: NumberingSettings,
                      today: date | None = None) -> None:
        tid = self._tid(ctx)
        validate_pattern(ns.pattern)
        if ns.digits < 0 or ns.digits > 10 or ns.start_number < 1:
            raise ValidationError("Neispravna podešavanja numeracije.")
        year = (today or self.today()).year
        with self.store.session() as s, s.begin():
            seq = numbering.lock(s, sequence_id)
            if seq is None or seq.tenant_id != tid:
                raise NotFound("Numeracija nije pronađena.")
            # bez godišnjeg početka broj ne sme da se ponovi ni iz ranijih godina (ADR-081)
            used = numbering.max_used(s, seq.id, year if seq.yearly_reset and ns.yearly_reset else None)
            if ns.next_number is not None:
                if ns.next_number <= used:
                    raise ValidationError(
                        f"Sledeći broj mora biti veći od poslednjeg iskorišćenog ({used}). "
                        "Već dodeljeni brojevi se ne mogu ponovo koristiti.")
                seq.next_number = ns.next_number
                seq.current_year = year  # ručno podešen broj važi za tekuću godinu
            elif not ns.yearly_reset:
                seq.next_number = max(seq.next_number, used + 1)
            seq.pattern, seq.prefix, seq.suffix, seq.digits = ns.pattern, ns.prefix, ns.suffix, ns.digits
            seq.start_number, seq.yearly_reset, seq.updated_by = ns.start_number, ns.yearly_reset, ctx.user_id
            audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=tid,
                         action="numeracija.izmenjena", object_type="numbering_sequence",
                         object_id=seq.id, details={"sledeci": seq.next_number, "format": ns.pattern})

    def sequence_of(self, ctx: AuthContext, module: str, entity_id: uuid.UUID,
                    store_id: uuid.UUID | None = None) -> NumberingSequence:
        tid = self._tid(ctx)
        with self.store.session() as s:
            return numbering.sequence_for(s, tid, module, entity_id, store_id)
