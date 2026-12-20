"""Izveštaji i evidencija (spec §14): brojevi, opseg, prava, PDF i Excel."""

import io
from datetime import date, datetime

import pypdfium2 as pdfium
import pytest
from openpyxl import load_workbook
from sqlalchemy import select

from conftest import PASSWORD
from reklamacije.core.complaints.enums import Decision, Module
from reklamacije.core.complaints.status import Status
from reklamacije.core.errors import PermissionDenied, ValidationError
from reklamacije.core.security.permissions import Role, Scope
from reklamacije.core.services.documents import DocumentService
from reklamacije.core.services.reports import REPORTS, ReportFilter, ReportService
from reklamacije.infrastructure.database.models import AuditLog
from reklamacije.infrastructure.documents.excel import render_xlsx

from integration.test_complaints import b2b, b2c

F = dict(date_from=date(2026, 1, 1), date_to=date(2026, 12, 31))


def flt(world, module=Module.B2C, **kw):
    return ReportFilter(business_entity_id=world.entity, module=module, **{**F, **kw})


def data(world):
    cs = world.svc["complaints"]
    a = b2c(world)                              # Prodavnica Centar
    b = b2c(world, store=world.store_b)          # Prodavnica Novi Sad
    c = b2c(world)
    b2c(world, received=datetime(2025, 3, 10, 10, 0))  # prethodna godina
    cs.record_response(world.admin, a.complaint_id, sent_on=date(2026, 12, 8), delivered_on=None,
                       decision=Decision.PRIHVACENA, proposed_resolution="Zamena do 11.12.2026.")
    cs.record_response(world.admin, b.complaint_id, sent_on=date(2026, 12, 8), delivered_on=None,
                       decision=Decision.ODBIJENA, decision_reason="Oštećenje.")
    cs.resolve(world.admin, a.complaint_id, resolved_on=date(2026, 12, 11), method="Zamena")
    cs.change_status(world.admin, c.complaint_id, Status.STORNIRANA, note="Greška")
    return a, b, c


def test_grouped_reports_and_totals(world):
    data(world)
    rs = world.svc["reports"]
    by_store = rs.build(world.admin, "prodavnica", flt(world))
    assert dict((r[0], r[1]) for r in by_store.rows) == {"Prodavnica Centar": 1, "Prodavnica Novi Sad": 1}
    assert by_store.totals is not None and by_store.totals[1:5] == (2, 1, 0, 1)  # storno nije uključen
    period = rs.build(world.admin, "period", flt(world))
    assert [r[0] for r in period.rows] == ["2026-12"]
    status = rs.build(world.admin, "status", flt(world))
    assert ("Stornirana", 1) in [(r[0], r[1]) for r in status.rows]
    odluke = rs.build(world.admin, "odluke", flt(world))
    assert [r[1] for r in odluke.rows] == [1, 0, 1]
    vreme = rs.build(world.admin, "vreme", flt(world))
    assert vreme.totals == ("Ukupno", 1, 4.0, 4, 4)  # 07.12. → 11.12.
    art = rs.build(world.admin, "artikal", flt(world))
    assert art.rows[0][0] == "Usisivač X1" and art.rows[0][2] == 2
    emp = rs.build(world.admin, "zaposleni", flt(world))
    assert emp.rows[0][0] == "Admin A"
    years = rs.build(world.admin, "godine", flt(world))
    assert [c.title for c in years.columns] == ["Mesec", "2025", "2026"]
    assert years.totals == ("Ukupno", 1, 2)


def test_store_filter_and_scope(world):
    data(world)
    rs = world.svc["reports"]
    rep = rs.build(world.admin, "kupac", flt(world, store_id=world.store_b))
    assert rep.totals is not None and rep.totals[1] == 1
    uid = world.svc["users"].create_user(world.admin, "menadzer", "Menadžer", PASSWORD, Role.MANAGER)
    world.svc["users"].set_scopes(world.admin, uid, [Scope(world.entity, world.store_a, "B2C")])
    mgr = world.svc["auth"].context(uid, world.tenant)
    own = rs.build(mgr, "prodavnica", flt(world))  # „sve prodavnice“ → samo njegova
    assert [r[0] for r in own.rows] == ["Prodavnica Centar"]
    with pytest.raises(PermissionDenied):
        rs.build(mgr, "prodavnica", flt(world, store_id=world.store_b))


def test_overdue_and_register(world):
    a, b, _c = data(world)
    rs = world.svc["reports"]
    world.clock.advance(days=20)  # 27.12. – istekao rok za rešavanje (22.12.) kod nerešenih
    late = rs.build(world.admin, "rokovi", flt(world))
    assert late.rows and all(isinstance(r[6], int) and r[6] > 0 for r in late.rows)
    assert "Stanje na dan 27.12.2026" in late.subtitle
    reg = rs.build(world.admin, "evidencija", flt(world, date_from=date(2026, 12, 1)))
    assert len(reg.rows) == 3 and reg.landscape  # i stornirana je u evidenciji
    assert any("Prihvaćena" in r for r in reg.rows)
    assert "Prodavnica" in [c.title for c in reg.columns]  # sve prodavnice → kolona prodavnice


def test_register_has_fields_required_by_law(world):
    """Čl. 63 st. 8: opis nedostatka, datum dostavljanja odluke, ugovoreni rok i podaci o produženju."""
    cs, rs = world.svc["complaints"], world.svc["reports"]
    r = b2c(world, defect_description="Ne usisava. " * 60)
    cs.record_response(world.admin, r.complaint_id, sent_on=date(2026, 12, 8), delivered_on=date(2026, 12, 10),
                       decision=Decision.PRIHVACENA, proposed_resolution="Opravka do 20.12.2026.")
    cs.extend_deadline(world.admin, r.complaint_id, new_due=date(2027, 1, 10), reason="čeka se deo",
                       consent_on=date(2026, 12, 14))
    rep = rs.build(world.admin, "evidencija", flt(world, store_id=world.store_a))
    row = dict(zip([c.title for c in rep.columns], rep.rows[0], strict=True))
    assert str(row["Opis nedostatka"]).startswith("Ne usisava.") and len(str(row["Opis nedostatka"])) > 600
    assert row["Odgovor primljen"] == date(2026, 12, 10) and row["Predlog i rok"] == "Opravka do 20.12.2026."
    assert row["Produženje roka"] == "do 10.01.2027, saglasnost 14.12.2026: čeka se deo"
    doc = rs.document(world.admin, rep, flt(world))
    assert "…" in repr(doc.blocks)  # u PDF-u je skraćeno, pa red staje na stranu
    assert len(pdfium.PdfDocument(DocumentService.render(doc))) == 1


def test_permissions_validation_and_audit(world):
    data(world)
    rs = world.svc["reports"]
    op = world.svc["users"].create_user(world.admin, "operater", "Op", PASSWORD, Role.OPERATOR)
    with pytest.raises(PermissionDenied):
        rs.build(world.svc["auth"].context(op, world.tenant), "status", flt(world))
    with pytest.raises(ValidationError):
        rs.build(world.admin, "status", flt(world, date_from=date(2027, 1, 1)))
    with pytest.raises(ValidationError):
        rs.build(world.admin, "prodavnica", flt(world, module=Module.B2B))  # B2B nema prodavnice
    rep = rs.build(world.admin, "status", flt(world))
    rs.record_export(world.admin, rep, flt(world), "xlsx")
    with world.store.session() as s:
        log = s.scalars(select(AuditLog).where(AuditLog.action == "izvestaj.izvezen")).one()
    assert log.details["format"] == "xlsx" and "Petar" not in str(log.details)


def test_pdf_and_excel_output(world):
    data(world)
    b2b(world)
    rs = world.svc["reports"]
    for module in (Module.B2C, Module.B2B):
        for kind in rs.kinds(module):
            f = flt(world, module=module)
            rep = rs.build(world.admin, kind, f)
            pdf = pdfium.PdfDocument(DocumentService.render(rs.document(world.admin, rep, f)))
            assert len(pdf) >= 1
            assert rep.title.split()[0] in pdf[0].get_textpage().get_text_range()
            xrep, issuer = rs.excel_report(world.admin, rep, f)
            wb = load_workbook(io.BytesIO(render_xlsx(xrep, issuer)))
            assert wb.active is not None and wb.active["A1"].value == "Trgovina d.o.o."
    rep = rs.build(world.admin, "evidencija", flt(world))
    ws = load_workbook(io.BytesIO(render_xlsx(rep))).active
    assert ws is not None
    header = next(r for r in range(1, 10) if ws.cell(r, 1).value == "Broj")
    assert isinstance(ws.cell(header + 1, 2).value, datetime)  # datum ostaje datum
    assert ws.cell(header + 1, 2).number_format == "DD.MM.YYYY"


def test_all_report_kinds_listed():
    assert set(ReportService.kinds(Module.B2C)) == set(REPORTS)
    assert "prodavnica" not in ReportService.kinds(Module.B2B)
