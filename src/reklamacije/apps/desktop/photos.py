"""Smanjivanje fotografija pri dodavanju priloga (ADR-033).

Fotografija sa telefona (2–5 MB) smanjuje se tako da duža strana ima najviše ``max_px`` piksela
(JPEG kvalitet 85) – obično 300–600 KB, dovoljno za čitanje oštećenja, natpisa i serijskog broja.
Smanjuju se JPEG fotografije i velike PNG fotografije (postaju JPEG, ADR-056). Snimci ekrana, providne
slike, PDF i ostalo ostaju kakvi jesu – JPEG bi zamutio tekst. Položaj iz EXIF-a (uspravna fotografija) se
primenjuje, a ostali podaci o snimanju (mesto, vreme, telefon) prenose se u smanjenu fotografiju (ADR-062). Ako smanjena fotografija ne bi bila manja – zadržava se original.
"""

from __future__ import annotations

import io
import struct
from pathlib import PurePath

from reklamacije.core.exif import PNG, jpeg_orientation, read_tiff, tiff_orientation, with_exif

MIN_PX = 800          # manja vrednost podešavanja se tumači kao 800 (čitljivost)
QUALITY = 85
SMALL_ENOUGH = 700 * 1024  # fotografija ovolike veličine i dimenzija u granici se ne dira
# PNG bez gubitka: fotografija zauzima više od 1 bajta po pikselu, snimak ekrana manje od pola (izmereno, ADR-056)
PNG_PHOTO = 0.8
MAX_PNG_PIXELS = 60_000_000  # veća slika se ne učitava (memorija na 32-bitnom Windows-u)


def shrink_photo(data: bytes, mime: str, max_px: int) -> bytes | None:
    """Smanjena fotografija ili ``None`` (ne smanjuje se: isključeno, nije JPEG, već je mala, greška)."""
    if max_px <= 0 or mime not in ("image/jpeg", "image/pjpeg"):
        return None
    import wx

    max_px = max(max_px, MIN_PX)
    img = wx.Image()
    with wx.LogNull():  # neispravan fajl – bez prozora sa greškom; prilog se dodaje kakav jeste
        if not img.LoadFile(io.BytesIO(data), wx.BITMAP_TYPE_JPEG) or not img.IsOk():  # pyright: ignore[reportCallIssue,reportArgumentType]
            return None
    w, h = img.GetWidth(), img.GetHeight()
    orientation = jpeg_orientation(data)
    if max(w, h) <= max_px and len(data) <= SMALL_ENOUGH and orientation == 1:
        return None
    result = with_exif(_encode(_upright(img, orientation), max_px), read_tiff(data))
    return result if result and len(result) < len(data) else None


def shrink_png_photo(data: bytes, max_px: int) -> bytes | None:
    """Velika PNG fotografija kao smanjen JPEG, ili ``None`` (snimak ekrana, providna, mala, isključeno, greška)."""
    if max_px <= 0 or len(data) <= SMALL_ENOUGH or not data.startswith(PNG):
        return None
    w, h = struct.unpack(">II", data[16:24])
    if not 0 < w * h <= MAX_PNG_PIXELS or len(data) / (w * h) < PNG_PHOTO:
        return None
    import wx

    img = wx.Image()
    with wx.LogNull():
        if not img.LoadFile(io.BytesIO(data), wx.BITMAP_TYPE_PNG) or not img.IsOk():  # pyright: ignore[reportCallIssue,reportArgumentType]
            return None
    if img.HasMask() or (img.HasAlpha() and min(img.GetAlphaBuffer()) < 255):
        return None
    tiff = read_tiff(data)
    result = with_exif(_encode(_upright(img, tiff_orientation(tiff)), max(max_px, MIN_PX)), tiff)
    return result if result and len(result) < len(data) else None


def prepare_photo(name: str, data: bytes, mime: str, max_px: int) -> tuple[str, bytes, str]:
    """Naziv, sadržaj i vrsta priloga za čuvanje – smanjeno ako je fotografija, inače kakvo jeste."""
    if mime == "image/png":
        small = shrink_png_photo(data, max_px)
        return (str(PurePath(name).with_suffix(".jpg")), small, "image/jpeg") if small else (name, data, mime)
    return name, shrink_photo(data, mime, max_px) or data, mime


def _encode(img, max_px: int) -> bytes | None:  # noqa: ANN001 – wx.Image
    """JPEG čija duža strana ima najviše ``max_px``."""
    import wx

    w, h = img.GetWidth(), img.GetHeight()
    scale = min(1.0, max_px / max(w, h))
    if scale < 1.0:
        img = img.Scale(max(1, round(w * scale)), max(1, round(h * scale)), wx.IMAGE_QUALITY_HIGH)
    img.SetOption(wx.IMAGE_OPTION_QUALITY, QUALITY)
    out = io.BytesIO()
    if not img.SaveFile(out, wx.BITMAP_TYPE_JPEG):  # pyright: ignore[reportCallIssue,reportArgumentType] – wxPython prima i Python tok
        return None
    return out.getvalue()


def _upright(img, orientation: int):  # noqa: ANN001, ANN202 – wx.Image
    """EXIF položaj → uspravna slika (2/4/5/7 su ogledalske varijante)."""
    if orientation in (2, 4, 5, 7):
        img = img.Mirror(True)
    if orientation in (3, 4):
        img = img.Rotate180()
    elif orientation in (5, 6):
        img = img.Rotate90(True)
    elif orientation in (7, 8):
        img = img.Rotate90(False)
    return img
