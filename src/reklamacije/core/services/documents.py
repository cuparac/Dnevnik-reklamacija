"""Izrada i izdavanje dokumenata reklamacije (spec §13, ADR-022).

* ``prepare`` – sadržaj dokumenta (pravo pregleda), u pismu pravnog lica;
* ``render`` – PDF bajtovi (bez upisa na disk);
* ``issue`` – izdavanje: kopija se čuva šifrovana uz reklamaciju (prilog „generisan“), zapis u
  auditu, a izdavanje potvrde o prijemu upisuje datum potvrde u zakonsku evidenciju.
"""

from __future__ import annotations

import uuid
from dataclasses import replace
from datetime import UTC, date

from sqlalchemy import select

from reklamacije.core.complaints.enums import GoodsCategory
from reklamacije.core.complaints.status import FINAL, LABELS, Status
from reklamacije.core.deadlines.calculator import DeadlineKind
from reklamacije.core.documents.model import Document, in_script
from reklamacije.core.documents.style import DocumentStyle, stored_style
from reklamacije.core.documents.templates import BUILDERS, KINDS, DocInput, RuleInfo, build, store_notice, style_preview
from reklamacije.core.errors import ValidationError
from reklamacije.core.security.permissions import Action, AuthContext
from reklamacije.core.services import audit
from reklamacije.core.services.base import Clock, ServiceBase, Store, utc_clock
from reklamacije.core.services.complaints import SNAP_ENTITY, SNAP_STORE, AttachmentInput, ComplaintService
from reklamacije.infrastructure.database.models import BusinessEntity, LegalRule, User
from reklamacije.infrastructure.database.models import Store as StoreRow

from reklamacije.core.services.deadlines import find_rule


def rule_basis(r: LegalRule) -> RuleInfo:
    return RuleInfo(days=r.days, basis=f"{r.legal_basis}, {r.article}".strip(", "))


class DocumentService(ServiceBase):
    def __init__(self, store: Store, clock: Clock = utc_clock) -> None:
        super().__init__(store, clock)
        self.complaints = ComplaintService(store, clock)

    def _today(self) -> date:
        return self.clock().astimezone().date()

    def prepare(self, ctx: AuthContext, complaint_id: uuid.UUID, kind: str, *, extra_text: str = "",
                extra_due: date | None = None) -> Document:
        if kind not in BUILDERS:
            raise ValidationError("Nepoznata vrsta dokumenta.")
        data = self.complaints.get(ctx, complaint_id)  # proverava pravo pregleda i opseg
        c = data["complaint"]
        with self.store.session() as s:
            entity = s.get(BusinessEntity, c.business_entity_id)
            rules = {r.code: rule_basis(r) for r in s.scalars(select(LegalRule))}
            reply = s.scalars(select(LegalRule).where(
                LegalRule.kind == "izjasnjenje", LegalRule.module == "B2C",
                LegalRule.valid_from <= c.received_at.date()).order_by(LegalRule.valid_from.desc())).first()
            issued_by = s.scalar(select(User.display_name).where(User.id == ctx.user_id)) or ""
        logo = None
        if entity is not None and entity.logo_ref:
            logo = self.blobs.get(uuid.UUID(entity.logo_ref))
        users = data["users"]
        history = [(h.changed_at.replace(tzinfo=UTC).astimezone() if h.changed_at.tzinfo is None
                    else h.changed_at.astimezone(),
                    LABELS.get(Status(h.from_status), "") if h.from_status else "",
                    LABELS.get(Status(h.to_status), str(h.to_status)), str(users.get(h.user_id, "")))
                   for h in data["history"]]
        inp = DocInput(complaint=c, items=data["items"], deadlines=data["deadlines"], rules=rules,
                       reply_rule=rule_basis(reply) if reply else None, today=self._today(), logo=logo,
                       issued_by=issued_by, history=history,
                       attachments=[d.filename for d in data["documents"]],
                       extra_text=extra_text, extra_due=extra_due,
                       style=stored_style(entity.document_style if entity is not None else None))
        doc = build(kind, inp)
        script = entity.document_script if entity is not None else "latinica"
        return in_script(doc, script)

    def preview_style(self, ctx: AuthContext, entity_id: uuid.UUID, style: DocumentStyle) -> Document:
        """Primer dokumenta sa šablonom (pre uvoza) – sa podacima i logom pravnog lica, u njegovom pismu."""
        ctx.require_any(Action.VIEW)
        with self.store.session() as s:
            e = s.get(BusinessEntity, entity_id)
            if e is None or e.tenant_id != ctx.tenant_id:
                raise ValidationError("Pravno lice nije pronađeno.")
            snap = {k: getattr(e, k) for k in SNAP_ENTITY}
            logo_ref, script = e.logo_ref, e.document_script
        logo = self.blobs.get(uuid.UUID(logo_ref)) if logo_ref else None
        return in_script(style_preview(style, snap, logo, self._today()), script)

    def store_notice(self, ctx: AuthContext, store_id: uuid.UUID) -> Document:
        """Obaveštenje o reklamacijama za isticanje u prodavnici, sa rokovima koji važe danas."""
        today = self._today()
        with self.store.session() as s:
            st = s.get(StoreRow, store_id)
            if st is None or st.tenant_id != ctx.tenant_id or st.deleted_at is not None:
                raise ValidationError("Prodavnica nije pronađena.")
            ctx.require(Action.VIEW, business_entity_id=st.business_entity_id, store_id=st.id, module="B2C")
            e = s.get(BusinessEntity, st.business_entity_id)
            assert e is not None
            snap, style = {k: getattr(e, k) for k in SNAP_ENTITY}, stored_style(e.document_style)
            shop = {k: getattr(st, k) for k in SNAP_STORE}
            logo_ref, script = e.logo_ref, e.document_script
            rules = {name: rule_basis(r) for name, kind, category in (
                ("odgovor", DeadlineKind.ODGOVOR, GoodsCategory.OSTALO),
                ("resavanje", DeadlineKind.RESAVANJE, GoodsCategory.OSTALO),
                ("resavanje_duze", DeadlineKind.RESAVANJE, GoodsCategory.TEHNICKA_ROBA))
                if (found := find_rule(s, kind, "B2C", category, today))
                and (r := s.scalar(select(LegalRule).where(LegalRule.code == found.code)))}
        logo = self.blobs.get(uuid.UUID(logo_ref)) if logo_ref else None
        return in_script(store_notice(snap, shop, rules, style, logo, today), script)

    @staticmethod
    def render(doc: Document) -> bytes:
        from reklamacije.infrastructure.documents.pdf import render_pdf

        return render_pdf(doc)

    def issue(self, ctx: AuthContext, complaint_id: uuid.UUID, doc: Document, pdf: bytes) -> uuid.UUID:
        """Čuva izdati dokument uz reklamaciju (šifrovano) i beleži izdavanje."""
        ctx.require_any(Action.EDIT)  # tačan opseg (prodavnica reklamacije) proverava add_attachment
        stamp = self.clock().astimezone().strftime("%Y%m%d-%H%M")
        name = doc.filename.removesuffix(".pdf") + f"-{stamp}.pdf"
        doc_id = self.complaints.add_attachment(ctx, complaint_id, AttachmentInput(
            filename=name, data=pdf, kind="generisan", mime_type="application/pdf"))
        with self.store.session() as s, s.begin():
            audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=ctx.tenant_id, action="dokument.izdat",
                         object_type="complaint", object_id=complaint_id,
                         details={"vrsta": doc.kind, "prilog": str(doc_id)})
        if doc.kind == "potvrda_prijema":
            c = self.complaints.get(ctx, complaint_id)["complaint"]
            if c.receipt_confirmation_at is None and Status(c.status) not in FINAL:
                self.complaints.record_receipt_confirmation(ctx, complaint_id, self.clock())
        return doc_id

    @staticmethod
    def kinds() -> dict[str, str]:
        return dict(KINDS)

    @staticmethod
    def with_name(doc: Document, filename: str) -> Document:
        return replace(doc, filename=filename)
