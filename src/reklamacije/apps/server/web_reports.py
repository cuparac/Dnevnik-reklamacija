# pyright: reportMissingImports=false
"""Izveštaji u pregledaču (ADR-052): isti servis, prava i zapis o izvozu kao u programu. Na ekranu je do ``MAX_ROWS``
redova; PDF i Excel sadrže sve.

Bez ``from __future__ import annotations``: FastAPI mora da vidi ``user`` iz ``register``."""

import uuid
from collections.abc import Callable
from datetime import date
from typing import Annotated, Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, Field

from reklamacije.core.complaints.enums import Module
from reklamacije.core.errors import ValidationError
from reklamacije.core.reports.model import KIND_DATE, KIND_TEXT, Report, cell_text
from reklamacije.core.security.permissions import Action, AuthContext
from reklamacije.core.services.reports import ReportFilter

MAX_ROWS = 300
MAX_STORES = 500
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
PDF_CSP = "default-src 'none'; style-src 'unsafe-inline'; object-src 'self'; frame-ancestors 'none'"


class Izvestaj(BaseModel):
    vrsta: str = Field(max_length=30)
    firma: uuid.UUID
    modul: Module
    od: date
    do: date
    prodavnice: list[uuid.UUID] = Field(default=[], max_length=MAX_STORES)  # prazno – sve koje korisnik vidi


def exportable(ctx: AuthContext, org: Any) -> list[dict[str, Any]]:
    """Firme, moduli i prodavnice za koje korisnik sme da pravi izveštaje (servis to ponovo proverava)."""
    out = []
    for e in org.list_business_entities(ctx):
        stores = [{"id": str(x.id), "naziv": x.name + ("" if x.is_active else " (neaktivna)")}
                  for x in org.list_stores(ctx, e.id)
                  if ctx.can(Action.EXPORT, business_entity_id=e.id, store_id=x.id, module="B2C")]
        modules = (["B2C"] if stores else []) + (
            ["B2B"] if "B2B" in ctx.modules_in(e.id) and ctx.can(Action.EXPORT, business_entity_id=e.id, module="B2B")
            else [])
        if modules:
            out.append({"id": str(e.id), "naziv": e.name, "moduli": modules, "prodavnice": stores})
    return out


def register(api: APIRouter, user: Callable[..., AuthContext], run: Callable[[AuthContext, Callable[[], Any]], Any],
             reports: Any, org: Any) -> None:
    def build(ctx: AuthContext, z: Izvestaj) -> tuple[ReportFilter, Report]:
        f = ReportFilter(z.firma, z.modul, z.od, z.do, store_ids=tuple(dict.fromkeys(z.prodavnice)))
        return f, (reports.build_selected if f.store_ids else reports.build)(ctx, z.vrsta, f)

    @api.get("/izvestaji")
    def izvestaji(ctx: Annotated[AuthContext, Depends(user)]) -> dict[str, Any]:
        return {"firme": run(ctx, lambda: exportable(ctx, org)),
                "vrste": {m.value: list(reports.kinds(m).items()) for m in Module}}

    @api.post("/izvestaji")
    def prikaz(z: Izvestaj, ctx: Annotated[AuthContext, Depends(user)]) -> dict[str, Any]:
        _f, r = run(ctx, lambda: build(ctx, z))
        kinds = [c.kind for c in r.columns]

        def line(row: Any) -> list[str]:
            return [cell_text(v, k) for v, k in zip(row, kinds, strict=True)]

        return {"naslov": r.title, "podnaslov": r.subtitle, "sazetak": r.summary, "napomene": r.notes,
                "kolone": [{"naziv": c.title, "broj": c.kind not in (KIND_TEXT, KIND_DATE)} for c in r.columns],
                "redovi": [line(x) for x in r.rows[:MAX_ROWS]], "ukupno_redova": len(r.rows),
                "zbir": line(r.totals) if r.totals else None}

    @api.get("/izvestaji/{oblik}")
    def fajl(oblik: str, z: Annotated[Izvestaj, Query()], ctx: Annotated[AuthContext, Depends(user)]) -> Response:
        if oblik not in ("pdf", "excel"):
            raise ValidationError("Nepoznat oblik izveštaja.")

        def make() -> tuple[bytes, str]:
            f, r = build(ctx, z)
            if oblik == "pdf":
                from reklamacije.infrastructure.documents.pdf import render_pdf

                data = render_pdf(reports.document(ctx, r, f))
            else:
                from reklamacije.infrastructure.documents.excel import render_xlsx

                rep, issuer = reports.excel_report(ctx, r, f)
                data = render_xlsx(rep, issuer)
            reports.record_export(ctx, r, f, "pdf" if oblik == "pdf" else "xlsx")
            return data, r.filename

        data, name = run(ctx, make)
        if oblik == "pdf":
            return Response(data, media_type="application/pdf", headers={
                "Content-Disposition": f"inline; filename*=UTF-8''{quote(name, safe='')}.pdf",
                "Content-Security-Policy": PDF_CSP})
        return Response(data, media_type=XLSX, headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(name, safe='')}.xlsx"})
