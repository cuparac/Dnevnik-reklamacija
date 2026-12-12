"""Smanjivanje fotografija pri dodavanju (ADR-033)."""

import io
import struct

import pytest

wx = pytest.importorskip("wx")

from reklamacije.apps.desktop.photos import jpeg_orientation, shrink_photo  # noqa: E402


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
    assert jpeg_orientation(out) == 1  # EXIF (i GPS) se ne prenosi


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
