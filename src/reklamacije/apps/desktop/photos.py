"""Smanjivanje fotografija pri dodavanju priloga (ADR-033).

Fotografija sa telefona (2–5 MB) smanjuje se tako da duža strana ima najviše ``max_px`` piksela
(JPEG kvalitet 85) – obično 300–600 KB, dovoljno za čitanje oštećenja, natpisa i serijskog broja.
Smanjuju se JPEG fotografije i velike PNG fotografije (postaju JPEG, ADR-056). Snimci ekrana, providne
slike, PDF i ostalo ostaju kakvi jesu – JPEG bi zamutio tekst. Položaj iz
EXIF-a (uspravna fotografija) se primenjuje, a EXIF se ne prenosi (bez GPS lokacije i podataka
o telefonu). Ako smanjena fotografija ne bi bila manja – zadržava se original.
"""

from __future__ import annotations

import io
import struct
from pathlib import PurePath

MIN_PX = 800          # manja vrednost podešavanja se tumači kao 800 (čitljivost)
QUALITY = 85
SMALL_ENOUGH = 700 * 1024  # fotografija ovolike veličine i dimenzija u granici se ne dira
PNG = b"\x89PNG\r\n\x1a\n"
# PNG bez gubitka: fotografija zauzima više od 1 bajta po pikselu, snimak ekrana manje od pola (izmereno, ADR-056)
PNG_PHOTO = 0.8
MAX_PNG_PIXELS = 60_000_000  # veća slika se ne učitava (memorija na 32-bitnom Windows-u)


def jpeg_orientation(data: bytes) -> int:
    """EXIF položaj (1–8) iz JPEG-a; 1 ako ga nema ili nije čitljiv."""
    if data[:2] != b"\xff\xd8":
        return 1
    i = 2
    while i + 4 <= len(data) and data[i] == 0xFF:
        marker = data[i + 1]
        if marker in (0xD9, 0xDA):  # kraj slike / početak podataka slike – EXIF je pre toga
            break
        size = struct.unpack(">H", data[i + 2:i + 4])[0]
        seg = data[i + 4:i + 2 + size]
        if marker == 0xE1 and seg[:6] == b"Exif\x00\x00":
            return _tiff_orientation(seg[6:])
        i += 2 + size
    return 1


def _tiff_orientation(t: bytes) -> int:
    try:
        endian = {b"II": "<", b"MM": ">"}[t[:2]]
        (ifd,) = struct.unpack(endian + "I", t[4:8])
        (count,) = struct.unpack(endian + "H", t[ifd:ifd + 2])
        for n in range(count):
            e = ifd + 2 + n * 12
            tag, typ = struct.unpack(endian + "HH", t[e:e + 4])
            if tag == 0x0112 and typ == 3:
                (value,) = struct.unpack(endian + "H", t[e + 8:e + 10])
                return value if 1 <= value <= 8 else 1
    except (KeyError, struct.error):
        pass
    return 1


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
    result = _encode(_upright(img, orientation), max_px)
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
    result = _encode(img, max(max_px, MIN_PX))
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
