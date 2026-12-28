"""Smanjivanje fotografija pri dodavanju (ADR-033)."""

import io
import struct

import pytest

wx = pytest.importorskip("wx")

from reklamacije.apps.desktop.photos import jpeg_orientation, prepare_photo, shrink_photo  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return wx.App.Get() or wx.App()


def _jpeg(w: int, h: int, orientation: int | None = None, endian: str = ">", noise: bool = False) -> bytes:
    img = wx.Image(w, h)
    img.SetRGB(wx.Rect(0, 0, w, h // 3), 255, 0, 0)  # gornja trećina crvena
    if noise:  # „prava“ fotografija se slabo sažima
        import random

        rnd = random.Random(1)
        img.SetData(bytes(rnd.randrange(256) for _ in range(w * h * 3)))
    buf = io.BytesIO()
    img.SaveFile(buf, wx.BITMAP_TYPE_JPEG)
    raw = buf.getvalue()
    if orientation is None:
        return raw
    mark = b"MM" if endian == ">" else b"II"
    tiff = (mark + struct.pack(endian + "HI", 42, 8) + struct.pack(endian + "H", 1)
            + struct.pack(endian + "HHIHH", 0x0112, 3, 1, orientation, 0) + b"\0\0\0\0")
    app1 = b"Exif\0\0" + tiff
    return raw[:2] + b"\xff\xe1" + struct.pack(">H", len(app1) + 2) + app1 + raw[2:]


def _load(data: bytes):
    return wx.Image(io.BytesIO(data), wx.BITMAP_TYPE_JPEG)


def test_orientation_is_read_from_exif(app):
    assert jpeg_orientation(_jpeg(40, 30, 6)) == 6
    assert jpeg_orientation(_jpeg(40, 30, 8, endian="<")) == 8
    assert jpeg_orientation(_jpeg(40, 30)) == 1
    assert jpeg_orientation(b"nije slika") == 1
    assert jpeg_orientation(b"\xff\xd8\xff\xe1\x00\x08Exif\x00\x00") == 1  # skraćen EXIF


def test_large_photo_is_shrunk_and_turned_upright(app):
    photo = _jpeg(4000, 3000, 6)  # telefon uspravno: snimak je položen, EXIF kaže „okreni“
    out = shrink_photo(photo, "image/jpeg", 1600)
    assert out is not None and len(out) < len(photo)
    img = _load(out)
    assert (img.GetWidth(), img.GetHeight()) == (1200, 1600)
    assert img.GetRed(img.GetWidth() - 5, 800) > 200 and img.GetRed(5, 800) < 50  # vrh snimka je sada desno
    assert jpeg_orientation(out) == 1  # već je uspravna – ne okreće se ponovo


def test_real_photo_size_drops(app):
    photo = _jpeg(3000, 2000, noise=True)
    out = shrink_photo(photo, "image/jpeg", 1600)
    assert out is not None and len(out) < len(photo) / 2
    assert max(_load(out).GetWidth(), _load(out).GetHeight()) == 1600


def test_what_is_not_shrunk(app):
    small = _jpeg(800, 600)
    assert shrink_photo(small, "image/jpeg", 1600) is None            # već mala
    assert shrink_photo(_jpeg(4000, 3000), "image/jpeg", 0) is None  # isključeno
    assert shrink_photo(b"%PDF-1.4", "application/pdf", 1600) is None
    assert shrink_photo(b"\x89PNG\r\n", "image/png", 1600) is None    # snimci ekrana ostaju oštri
    assert shrink_photo(b"\xff\xd8 pokvaren", "image/jpeg", 1600) is None
    out = shrink_photo(_jpeg(4000, 3000), "image/jpeg", 100)          # premalo – tumači se kao 800
    assert out is not None and _load(out).GetWidth() == 800


def _png(w: int, h: int, noise: bool = False, alpha: int | None = None) -> bytes:
    import random

    img = wx.Image(w, h)
    img.SetRGB(wx.Rect(0, 0, w, h // 3), 255, 0, 0)
    if noise:
        img.SetData(random.Random(1).randbytes(w * h * 3))
    if alpha is not None:
        img.SetAlpha(bytes([alpha]) * (w * h))
    buf = io.BytesIO()
    img.SaveFile(buf, wx.BITMAP_TYPE_PNG)
    return buf.getvalue()


def test_large_png_photo_becomes_smaller_jpeg(app):
    for alpha in (None, 255):  # providnost koja se ne koristi ne smeta
        photo = _png(2000, 1500, noise=True, alpha=alpha)
        name, data, mime = prepare_photo("guma.bok.PNG", photo, "image/png", 1600)
        assert (name, mime) == ("guma.bok.jpg", "image/jpeg") and len(data) < len(photo) / 2
        assert (_load(data).GetWidth(), _load(data).GetHeight()) == (1600, 1200)


def test_png_that_stays_as_it_is(app):
    broken = _png(2000, 1500, noise=True)
    for data in (_png(2700, 1700),                          # snimak ekrana: ravne površine
                 _png(400, 400, noise=True),                # mala
                 _png(2000, 1500, noise=True, alpha=100),   # providna
                 broken[:len(broken) // 3],                 # nepotpun fajl
                 b"\x89PNG\r\n\x1a\n"):
        assert prepare_photo("a.png", data, "image/png", 1600) == ("a.png", data, "image/png")
    assert prepare_photo("a.png", broken, "image/png", 0)[1] is broken  # isključeno u podešavanjima


def test_jpeg_keeps_its_name(app):
    name, data, mime = prepare_photo("racun.jpeg", _jpeg(3000, 2000, noise=True), "image/jpeg", 1600)
    assert (name, mime) == ("racun.jpeg", "image/jpeg") and _load(data).GetWidth() == 1600


@pytest.mark.parametrize(("kind", "mime"), [("JPEG", "image/jpeg"), ("PNG", "image/png")])
def test_place_time_and_phone_are_kept(app, kind, mime):
    """Podaci o snimanju ostaju u smanjenoj fotografiji (ADR-062); čita ih nezavisna biblioteka."""
    from PIL import Image

    exif = Image.Exif()
    exif[0x0112], exif[0x010F], exif[0x0110] = 6, "Proba", "Telefon 1"
    exif.get_ifd(0x8769).update({0x9003: "2026:12:28 10:00:00", 0x927C: b"beleska" * 50})
    exif.get_ifd(0x8825).update({1: "N", 2: (44.0, 48.0, 36.5), 3: "E", 4: (20.0, 27.0, 1.25)})
    noisy = _load(_jpeg(2000, 1500, noise=True))
    buf = io.BytesIO()
    Image.frombytes("RGB", (2000, 1500), bytes(noisy.GetData())).save(buf, kind, exif=exif)
    _name, out, out_mime = prepare_photo("a.x", buf.getvalue(), mime, 1600)
    img = Image.open(io.BytesIO(out))
    img.load()
    kept = img.getexif()
    assert out_mime == "image/jpeg" and img.size == (1200, 1600) and len(out) < len(buf.getvalue())
    assert (kept[0x0112], kept[0x010F], kept[0x0110]) == (1, "Proba", "Telefon 1")
    assert kept.get_ifd(0x8769)[0x9003] == "2026:12:28 10:00:00" and kept.get_ifd(0x8769)[0x927C] == b"beleska" * 50
    assert [float(x) for x in kept.get_ifd(0x8825)[2]] == [44.0, 48.0, 36.5] and kept.get_ifd(0x8825)[3] == "E"


def test_broken_recording_details_do_not_stop_the_photo(app):
    good = _jpeg(4000, 3000, 6)
    for bad in (good[:12] + b"XX" + good[14:], good[:16] + b"\xff\xff\xff\xff" + good[20:], good[:20] + b"\xff\xff" + good[22:]):
        out = shrink_photo(bad, "image/jpeg", 1600)
        assert out is not None and max(_load(out).GetWidth(), _load(out).GetHeight()) == 1600
