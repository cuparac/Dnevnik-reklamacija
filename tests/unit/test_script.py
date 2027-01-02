from reklamacije.core.documents.model import Document, Fields, Paragraph, Party, Table, in_script
from reklamacije.core.reports.model import Column, Report, in_script_report, to_document
from reklamacije.core.script import Raw, to_cyrillic


def test_digraphs_and_letters():
    assert to_cyrillic("Ljubljana Njegoš Džemper đak") == "Љубљана Његош Џемпер ђак"
    assert to_cyrillic("LJILJA") == "ЉИЉА"


def test_kept_parts_stay_latin():
    text = "Pišite na info@firma.rs ili www.firma.rs, artikal P01, SN-2026-00999, Xiaomi"
    out = to_cyrillic(text)
    for kept in ("info@firma.rs", "www.firma.rs,", "P01", "SN-2026-00999", "Xiaomi"):
        assert kept in out
    assert out.startswith("Пишите на ")


def test_raw_never_converted():
    assert to_cyrillic(Raw("ABC-1 broj")) == "ABC-1 broj"


def test_number_stays_as_typed_inside_sentence():
    assert to_cyrillic("Broj NS 1/2026 je primljen.", "NS 1/2026") == "Број NS 1/2026 је примљен."
    assert to_cyrillic("Artikal P10, P-1", "1") == "Артикал P10, P-1"  # kratak broj ne razbija ostale oznake


def test_report_columns_as_typed():
    rep = Report("x", "Izveštaj", "", (Column("Broj"), Column("Roba"), Column("Status")), (("NS 1", "Bosch", "Primljena"),))
    doc = to_document(rep, None, logo=None, script="cirilica", place_date="")
    assert next(b for b in doc.blocks if isinstance(b, Table)).rows == (("NS 1", "Bosch", "Примљена"),)
    assert in_script_report(rep, "cirilica").rows == (("NS 1", "Bosch", "Примљена"),)


def test_in_script_converts_whole_document():
    doc = Document(kind="odgovor", title="Odgovor na reklamaciju", filename="odgovor.pdf",
                   issuer=Party("Trgovina", ("Beograd", Raw("PIB 123"))),
                   blocks=(Paragraph("Reklamacija je prihvaćena."), Fields((("Šifra", Raw("abc")),))))
    out = in_script(doc, "cirilica")
    assert out.title == "Одговор на рекламацију"
    assert out.filename == "odgovor.pdf" and out.kind == "odgovor"
    assert out.issuer is not None and out.issuer.lines == ("Београд", "PIB 123")
    assert out.blocks[1] == Fields((("Шифра", "abc"),))
    assert out.page_labels == ("Страна", "од", "Израђено")
    assert in_script(doc, "latinica") is doc
