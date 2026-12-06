from reportlab.pdfbase.ttfonts import TTFont

from reklamacije.infrastructure.documents.fonts import find_unicode_font

SERBIAN = (
    "AaBbCcČčĆćDdDžDžĐđEeFfGgHhIiJjKkLlLjljMmNnNjnjOoPpRrSsŠšTtUuVvZzŽž"
    "АаБбВвГгДдЂђЕеЖжЗзИиЈјКкЛлЉљМмНнЊњОоПпРрСсТтЋћУуФфХхЦцЧчЏџШш"
    "0123456789.,;:–—„“”‘’%/-"
)


def test_bundled_font_covers_serbian_latin_and_cyrillic():
    for path in find_unicode_font():
        face = TTFont("probe", str(path)).face
        missing = [ch for ch in SERBIAN if ord(ch) not in face.charToGlyph]
        assert not missing, f"{path.name} nema znakove: {missing}"


def test_font_license_is_shipped():
    regular, _ = find_unicode_font()
    assert (regular.parent / "OFL.txt").exists()
