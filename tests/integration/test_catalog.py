"""Katalog artikala i uvoz šifara/naziva iz Excel-a (ADR-025)."""

import io

import pytest
from openpyxl import Workbook

from reklamacije.core.errors import PermissionDenied, ValidationError
from reklamacije.core.security.permissions import Role
from reklamacije.core.services.audit import AuditService
from reklamacije.core.services.catalog import ProductRow
from reklamacije.infrastructure.documents.product_excel import example_xlsx, read_products

from conftest import PASSWORD


def xlsx(rows: list[list[object]], title: str = "List1") -> bytes:
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = title
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_example_file_reads_back():
    got = read_products(example_xlsx())
    assert got.sheet == "Artikli" and len(got.rows) == 4 and not got.warnings
    assert got.rows[0] == ProductRow("Frižider kombinovani 300 l", "10025", "tehnicka_roba")
    assert got.rows[1].category == "namestaj" and got.rows[3].code == ""


def test_header_found_anywhere_with_synonyms_and_numbers():
    data = xlsx([["Cenovnik 2026"], [], ["Naziv artikla", "Cena", "ŠIFRA ARTIKLA", "Grupa"],
                 ["Šporet", 30000, 1234.0, "tehnička roba"], [None, None, None, None],
                 ["Bez šifre", 1, None, "xyz"], [None, None, "999", None]])
    got = read_products(data)
    assert [(r.code, r.name, r.category) for r in got.rows] == [
        ("1234", "Šporet", "tehnicka_roba"), ("", "Bez šifre", "ostalo")]
    assert any("Red 7" in w for w in got.warnings) and any("Nepoznata vrsta" in w for w in got.warnings)


def test_bad_files_rejected():
    with pytest.raises(ValidationError, match="xlsx"):
        read_products(b"not a zip")
    with pytest.raises(ValidationError, match="Naziv"):
        read_products(xlsx([["a", "b"], ["1", "2"]]))


def test_import_matches_by_code_never_deletes_and_is_audited(world):
    cat = world.svc["catalog"]
    old = cat.create_product(world.admin, "Stari naziv", "A1")
    cat.create_product(world.admin, "Ostaje", "B2")
    res = cat.import_products(world.admin, [
        ProductRow("Novi naziv", "a1"), ProductRow("Ostaje", "B2"), ProductRow("Treći", "C3"),
        ProductRow("Treći duplikat", "C3"), ProductRow("Usluga montaže", "", "usluga")])
    assert (res.added, res.updated, res.unchanged, res.duplicates) == (2, 1, 1, 1)
    assert cat.count_products(world.admin) == 4
    assert cat.search_products(world.admin, "a1")[0].id == old
    assert cat.search_products(world.admin, "a1")[0].name == "Novi naziv"
    again = cat.import_products(world.admin, [ProductRow("Usluga montaže", "", "usluga")])
    assert again.unchanged == 1 and cat.count_products(world.admin) == 4
    assert AuditService(world.store).verify_chain() == []


def test_import_all_or_nothing_and_only_admin(world):
    cat = world.svc["catalog"]
    with pytest.raises(ValidationError, match="Artikal 2"):
        cat.import_products(world.admin, [ProductRow("Dobar", "1"), ProductRow("x" * 201, "2")])
    with pytest.raises(ValidationError):
        cat.import_products(world.admin, [])
    assert cat.count_products(world.admin) == 0
    uid = world.svc["users"].create_user(world.admin, "operater", "Op", PASSWORD, Role.OPERATOR)
    op = world.svc["auth"].context(uid, world.tenant)
    with pytest.raises(PermissionDenied):
        cat.import_products(op, [ProductRow("A", "1")])
    pid = cat.create_product(op, "Ručno", "R1")  # operater može da doda jedan artikal pri unosu
    cat.update_product(world.admin, pid, ProductRow("Ručno ispravljeno", "R1", "namestaj"))
    assert cat.search_products(op, "R1")[0].category == "namestaj"
