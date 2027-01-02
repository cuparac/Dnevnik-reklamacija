"""Katalog artikala i uvoz šifara/naziva iz Excel-a (ADR-025)."""

import io
import re
import zipfile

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
        ("1234", "Šporet", "tehnicka_roba"), ("", "Bez šifre", "")]
    assert any("Red 7" in w for w in got.warnings) and any("Nepoznata vrsta" in w for w in got.warnings)


@pytest.mark.parametrize("size", ["A1", "A1:C2"])
def test_wrong_sheet_size_does_not_drop_rows(size):
    """Neki programi upišu pogrešnu veličinu lista (ADR-084)."""
    data = xlsx([["Šifra", "Naziv", "Vrsta robe"], ["1", "Prvi", ""], [], ["2", "Drugi", ""], ["3", "", ""]])
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as src, zipfile.ZipFile(out, "w") as dst:
        for name in src.namelist():
            part = src.read(name)
            if name == "xl/worksheets/sheet1.xml":
                part, n = re.subn(rb'<dimension ref="[^"]*"', f'<dimension ref="{size}"'.encode(), part)
                assert n == 1
            dst.writestr(name, part)
    got = read_products(out.getvalue())
    assert [r.name for r in got.rows] == ["Prvi", "Drugi"]
    assert any("Red 5" in w for w in got.warnings)  # broj reda je kao u Excel-u


def test_partner_registration_number_gets_lost_zero_back():
    from reklamacije.infrastructure.documents.partner_excel import read_partners

    numbers = (7123456, "07123456", 20123456, 123456)
    got = read_partners(xlsx([["Naziv", "PIB", "Matični broj"],
                              *([f"Firma {i}", 100000001 + i, mb] for i, mb in enumerate(numbers))]))
    assert [r.maticni_broj for r in got.rows] == ["07123456", "07123456", "20123456", ""]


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


def test_import_without_category_keeps_existing(world):
    """Prazna vrsta ili šifra grupe iz knjigovodstva ne menja vrstu postojećeg artikla; upisana je menja."""
    cat = world.svc["catalog"]
    cat.create_product(world.admin, "Frižider", "10", "tehnicka_roba")

    def load(*rows):  # noqa: ANN002, ANN202
        res = cat.import_products(world.admin, read_products(xlsx([["Šifra", "Naziv", "Vrsta robe"], *rows])).rows)
        return res, {p.code: (p.name, p.category) for p in cat.search_products(world.admin)}

    res, now = load(["10", "Frižider", None], ["20", "Novo", None])
    assert (res.added, res.updated, res.unchanged) == (1, 0, 1)
    assert now == {"10": ("Frižider", "tehnicka_roba"), "20": ("Novo", "ostalo")}
    assert load(["10", "Frižider 2", "855"])[1]["10"] == ("Frižider 2", "tehnicka_roba")
    assert load(["10", "Frižider 2", "Ostala roba"])[1]["10"] == ("Frižider 2", "ostalo")
    with pytest.raises(ValidationError, match="vrsta robe"):
        cat.create_product(world.admin, "Bez vrste", "30", "")


def test_exact_code_survives_limit(world):
    cat = world.svc["catalog"]
    cat.import_products(world.admin, [ProductRow(f"A {i}", f"a5{i}") for i in range(5)] + [ProductRow("Z", "A5")])
    assert [p.code for p in cat.search_products(world.admin, "a5", limit=3)] == ["A5", "a50", "a51"]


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


def test_numeric_group_column_is_not_goods_category():
    data = xlsx([["*", "Naziv", "Šifra", "Grupa", "JM"], [None, "SPG. 155/80-13 TIGAR", 138, 101, "KOM"],
                 [None, "AK 12V 55Ah MONBAT", 139, "Tehnička roba", "KOM"]])
    got = read_products(data)
    assert [(r.code, r.category) for r in got.rows] == [("138", ""), ("139", "tehnicka_roba")]
    assert len(got.warnings) == 1 and "šifre grupa" in got.warnings[0]


def test_partners_from_accounting_export(world):
    """Komitenti iz knjigovodstva: samo firme sa PIB-om, bez JMBG-a; „Mesto“ = poštanski broj; nula u telefonu."""
    from reklamacije.core.services.catalog import PartnerData
    from reklamacije.infrastructure.documents.partner_excel import example_xlsx as partner_example
    from reklamacije.infrastructure.documents.partner_excel import read_partners

    data = xlsx([["*", "Naziv", "Šifra", "PIB", "Tekući račun", "Mesto", "Adresa", "Tel", "Fax", "Mob"],
                 [None, "Firma A d.o.o.", 1, 100000001, "325-1", 16000, "Ulica 1", 16215862, None, "063/111"],
                 [None, "Petar Petrović", 2, 1234567890123, None, 16000, "Ulica 2", None, None, None],
                 [None, "Kupac bez PIB-a", 3, None, None, 11000, "Ulica 3", None, None, None],
                 [None, "Firma A ponovo", 4, 100000001, None, 16000, "", None, None, None]])
    got = read_partners(data)
    assert got.skipped_jmbg == 1 and got.skipped_no_pib == 1 and len(got.rows) == 2
    a = got.rows[0]
    assert (a.pib, a.postal_code, a.city, a.phone) == ("100000001", "16000", "", "016215862, 063/111")
    assert not any("Petar" in r.name for r in got.rows)
    cat = world.svc["catalog"]
    before = cat.count_partners(world.admin)
    res = cat.import_partners(world.admin, got.rows)
    assert (res.added, res.duplicates) == (1, 1) and cat.count_partners(world.admin) == before + 1
    # postojeći partner: novi kontakt, ali ugovoreni rokovi i ručno uneti podaci ostaju
    pid = world.partner
    res = cat.import_partners(world.admin, [PartnerData(name="Kupac d.o.o. (novo ime)", pib="987654321",
                                                        phone="011/999")])
    p = cat.get_partner(world.admin, pid)
    assert res.updated == 1 and p.name == "Kupac d.o.o. (novo ime)" and p.phone == "011/999"
    assert p.agreed_response_days == 5 and p.agreed_resolution_days == 20
    assert read_partners(partner_example()).rows[0].pib == "100000001"
    with pytest.raises(ValidationError, match="Partner 1"):
        cat.import_partners(world.admin, [PartnerData(name="Loš", pib="123")])
    assert AuditService(world.store).verify_chain() == []


def test_suggestions_by_code_or_name(world):
    cat = world.svc["catalog"]
    cat.import_products(world.admin, [ProductRow("SPG. 205/55-16 TIGAR", "1380", "ostalo"),
                                      ProductRow("SPG. 205/55-16 SAVA", "13801", "ostalo"),
                                      ProductRow("AK 12V 55Ah MONBAT", "138", "ostalo"),
                                      ProductRow("Ulje 10W40", "5_0", "ostalo")])
    assert [p.code for p in cat.suggest_products(world.admin, "138")] == ["138", "1380", "13801"]
    assert [p.code for p in cat.suggest_products(world.admin, "205 tigar")] == ["1380"]
    assert [p.code for p in cat.suggest_products(world.admin, "monbat")] == ["138"]
    assert [p.code for p in cat.suggest_products(world.admin, "5_")] == ["5_0"]  # „_“ doslovno
    assert cat.suggest_products(world.admin, "  ") == []


def test_layout_own_format_and_foreign_file_with_user_mapping():
    """Sopstveni format se prepoznaje odmah; tuđ fajl dobija predlog koji korisnik može da ispravi."""
    from reklamacije.infrastructure.documents.partner_excel import FIELDS, detect_partners, read_partners
    from reklamacije.infrastructure.documents.partner_excel import example_xlsx as partner_example
    from reklamacije.infrastructure.documents.product_excel import detect_products

    assert detect_partners(partner_example()).own_format and detect_products(example_xlsx()).own_format
    # nepoznata zaglavlja: PIB i e-mail se prepoznaju po sadržaju, naziv ne – korisnik ga bira
    data = xlsx([["Spisak kupaca"], ["Ime firme", "Poreski br. firme", "Kontakt", "Grad firme"],
                 ["Alfa d.o.o.", "100000001", "alfa@primer.rs", "Niš"],
                 ["Beta d.o.o.", "100000002", "beta@primer.rs", "Leskovac"],
                 ["Gama d.o.o.", "100000003", "", "Beograd"],
                 ["Delta d.o.o.", "100000004", "delta@primer.rs", "Novi Sad"]], title="Kupci")
    lay = detect_partners(data)
    assert not lay.own_format and lay.mapping["pib"] == 1 and lay.mapping["email"] == 2
    assert set(lay.guessed_by_content) == {"pib", "email"}
    assert [f.key for f in lay.missing(FIELDS)] == ["name"] and lay.column_label(0) == "A: Ime firme"
    assert lay.preview[0][:2] == ["Alfa d.o.o.", "100000001"]
    with pytest.raises(ValidationError, match="Naziv"):
        read_partners(data, lay)
    lay.mapping |= {"name": 0, "city": 3}  # izbor korisnika u prozoru
    got = read_partners(data, lay)
    assert [(r.name, r.pib, r.city, r.email) for r in got.rows][:2] == [
        ("Alfa d.o.o.", "100000001", "Niš", "alfa@primer.rs"), ("Beta d.o.o.", "100000002", "Leskovac",
                                                                 "beta@primer.rs")]
    assert len(got.rows) == 4


def test_layout_picks_sheet_and_lets_user_choose_another():
    from reklamacije.infrastructure.documents.product_excel import detect_products

    wb = Workbook()
    a = wb.active
    assert a is not None
    a.title = "Napomene"
    a.append(["Izvoz iz programa XY"])
    b = wb.create_sheet("Roba")
    b.append(["Šifra artikla", "Naziv artikla"])
    b.append([1, "Guma"])
    buf = io.BytesIO()
    wb.save(buf)
    data = buf.getvalue()
    lay = detect_products(data)
    assert lay.sheet == "Roba" and lay.sheets == ["Napomene", "Roba"] and lay.mapping["name"] == 1
    assert read_products(data, lay).rows == [ProductRow("Guma", "1", "")]
    other = detect_products(data, "Napomene")
    assert other.mapping["name"] is None and other.headers[0] == "Izvoz iz programa XY"


@pytest.mark.parametrize(("text", "expected"), [
    ("Guma – traktorska", "guma_traktorska"), ("traktorske gume", "guma_traktorska"),
    ("Guma – moto", "guma_moto"), ("Moto guma", "guma_moto"),
    ("Guma – unutrašnja", "guma_unutrasnja"), ("UNUTRAŠNJE GUME", "guma_unutrasnja"),
    ("Guma – bicikl", "guma_bicikl"), ("gume za bicikl", "guma_bicikl"),
    ("Guma – viljuškar", "guma_viljuskar"), ("Viljuškarske gume", "guma_viljuskar")])
def test_import_recognizes_tyre_kinds(text, expected):
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.append(["Šifra", "Naziv", "Vrsta robe"])
    ws.append(["1", "Primer gume", text])
    buf = io.BytesIO()
    wb.save(buf)
    got = read_products(buf.getvalue())
    assert [r.category for r in got.rows] == [expected] and not got.warnings
