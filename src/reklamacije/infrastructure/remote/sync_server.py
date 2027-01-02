"""Izmene za lokalnu kopiju programa (server, podfaza 7.4).

Izvor je dnevnik ``sync_changes`` (okidači u bazi, migracija ``s0003``), pod RLS-om – samo firma
prijavljenog korisnika. Reklamacije i sve što im pripada (i potrošači) šalju se samo ako ih korisnik vidi po
svom opsegu (isto pravilo kao pretraga), a artikli i partneri samo za njegova pravna lica (ADR-042). Lozinke i drugi tajni podaci se ne šalju.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from reklamacije.core.security.permissions import AuthContext
from reklamacije.core.services.catalog import visible_entities
from reklamacije.core.services.complaints import ComplaintService
from reklamacije.infrastructure.database.models import (
    BusinessEntity, Complaint, ComplaintDeadline, ComplaintDocument, ComplaintItem,
    ComplaintStatusHistory, Customer, Holiday, NumberingSequence, Notification, NotificationRead, Product,
    Store, Supplier,
    Tenant, TenantUser, User, UserPermission,
)
from reklamacije.infrastructure.remote import codec

MODELS: dict[str, Any] = {m.__tablename__: m for m in (
    BusinessEntity, Store, NumberingSequence, Customer, Supplier, Product, TenantUser, UserPermission,
    Complaint, ComplaintItem, ComplaintDocument, ComplaintDeadline, ComplaintStatusHistory, Notification,
    NotificationRead,
)}
COMPLAINT_CHILDREN = {"complaint_items", "complaint_documents", "complaint_deadlines",
                      "complaint_status_history", "notifications", "notification_reads"}
MAX_PAGE = 1000


def changes(s: Session, complaints: ComplaintService, ctx: AuthContext, since: int, limit: int) -> dict[str, Any]:
    if ctx.tenant_id is None or ctx.role is None:  # korisnik firme (opseg proverava upit reklamacija)
        from reklamacije.core.errors import PermissionDenied

        raise PermissionDenied("Lokalna kopija je samo za korisnike firme.")
    limit = max(1, min(limit, MAX_PAGE))
    rows = s.execute(text("SELECT seq, table_name, row_id, deleted FROM sync_changes WHERE seq > :since "
                          "ORDER BY seq LIMIT :n"), {"since": since, "n": limit + 1}).all()
    more = len(rows) > limit
    rows = rows[:limit]
    last: dict[tuple[str, uuid.UUID], bool] = {}  # poslednje stanje zapisa u ovom delu
    for _seq, table, row_id, deleted in rows:
        if table in MODELS:
            last.pop((table, row_id), None)
            last[(table, row_id)] = deleted
    out: list[dict[str, Any]] = []
    present = {table: [rid for (t, rid), d in last.items() if t == table and not d] for table in MODELS}
    fetched: dict[tuple[str, uuid.UUID], Any] = {}
    for table, ids in present.items():
        if ids:
            model = MODELS[table]
            for obj in s.scalars(select(model).where(model.id.in_(ids))):
                fetched[(table, obj.id)] = obj
    visible = _visible_complaints(s, complaints, ctx, [o for (t, _), o in fetched.items()
                                                       if t == "complaints" or t in COMPLAINT_CHILDREN])
    entities = visible_entities(s, ctx)
    people = _visible_people(s, complaints, ctx, [o.id for o in fetched.values()
                                                  if isinstance(o, Customer) and o.kind == "person"])
    needed: set[uuid.UUID] = set()  # pravna lica na koja upućuju artikli i partneri iz ovog dela
    products: set[uuid.UUID] = set()  # artikli iz šifarnika na koje upućuju stavke iz ovog dela
    for (table, row_id), deleted in last.items():
        obj = fetched.get((table, row_id))
        if deleted or obj is None:  # obrisan ili ga u međuvremenu više nema
            out.append({"tabela": table, "id": codec.encode(row_id), "obrisano": True})
            continue
        cid = obj.id if table == "complaints" else getattr(obj, "complaint_id", None)
        if cid is not None and cid not in visible:
            continue  # van opsega korisnika
        if isinstance(obj, Customer) and obj.kind == "person":
            if obj.id not in people:
                continue
        elif isinstance(obj, (Customer, Product)) and obj.business_entity_id is not None:
            if entities is not None and obj.business_entity_id not in entities:
                # dodeljen drugoj firmi – ako je ranije bio zajednički, nestaje iz kopije
                out.append({"tabela": table, "id": codec.encode(row_id), "obrisano": True})
                continue
            needed.add(obj.business_entity_id)
        if isinstance(obj, ComplaintItem) and obj.product_id is not None:
            products.add(obj.product_id)
        out.append({"tabela": table, "id": codec.encode(row_id), "red": codec.encode(obj)})
    # stavka se šalje u sadašnjem stanju, a artikal koji joj je naknadno izabran može biti tek u kasnijem delu (ADR-080)
    products -= {row_id for (t, row_id), d in last.items() if t == "products" and not d}
    for p in s.scalars(select(Product).where(Product.id.in_(products))) if products else ():
        out.append({"tabela": "products", "id": codec.encode(p.id), "red": codec.encode(p)})
        if p.business_entity_id is not None:
            needed.add(p.business_entity_id)
    # pravno lice može biti upisano u kasnijem delu nego artikal koji mu je naknadno dodeljen
    sent = {row_id for (t, row_id), d in last.items() if t == "business_entities" and not d}
    for e in s.scalars(select(BusinessEntity).where(BusinessEntity.id.in_(needed - sent))) if needed - sent else ():
        out.append({"tabela": "business_entities", "id": codec.encode(e.id), "red": codec.encode(e)})
    # poslednja izmena firme (RLS) – program iz nje računa napredak sinhronizacije
    newest = s.execute(text("SELECT coalesce(max(seq), 0) FROM sync_changes")).scalar() or 0
    return {"do": rows[-1][0] if rows else since, "jos": more, "izmene": out, "poslednji": int(newest),
            # druga oznaka = podaci na serveru su zamenjeni (reset ili vraćena kopija), pa kopija kreće iznova (ADR-058)
            "kopija": s.scalar(text("SELECT value FROM app_meta WHERE key = :k"),
                               {"k": f"{ctx.tenant_id.hex}:oznaka_kopije"}) or "",
            # uz svaki deo: zapisi u delu mogu upućivati na korisnike (npr. istorija statusa)
            "zajednicko": _shared(s, ctx.tenant_id)}


def _visible_complaints(s: Session, complaints: ComplaintService, ctx: AuthContext, objs: list[Any]) -> set[uuid.UUID]:
    ids = {o.id if isinstance(o, Complaint) else o.complaint_id for o in objs}
    if not ids:
        return set()
    q = complaints.scoped(ctx, select(Complaint.id).where(Complaint.id.in_(ids)))
    return set(s.scalars(q))


def _visible_people(s: Session, complaints: ComplaintService, ctx: AuthContext, ids: list[uuid.UUID]) -> set[uuid.UUID]:
    """Potrošači iz reklamacija koje korisnik vidi."""
    if not ids:
        return set()
    return set(s.scalars(complaints.scoped(ctx, select(Complaint.customer_id).where(Complaint.customer_id.in_(ids)))))


def _shared(s: Session, tenant_id: uuid.UUID) -> dict[str, Any]:
    """Podaci bez dnevnika izmena (mali, šalju se celi): firma, korisnici firme (bez lozinki), praznici."""
    tenant = s.get(Tenant, tenant_id)
    users = s.execute(select(User.id, User.username, User.display_name, User.is_active)
                      .join(TenantUser, TenantUser.user_id == User.id)
                      .where(TenantUser.tenant_id == tenant_id)).all()
    return {
        "firma": {"id": codec.encode(tenant_id), "naziv": tenant.name if tenant else ""},
        "korisnici": [{"id": codec.encode(u.id), "korisnicko_ime": u.username, "ime": u.display_name,
                       "aktivan": u.is_active} for u in users],
        "praznici": [{"dan": codec.encode(h.day), "naziv": h.name} for h in s.scalars(select(Holiday))],
    }
