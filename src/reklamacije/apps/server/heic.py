# pyright: reportMissingImports=false
"""HEIC fotografije (iPhone, noviji Samsung) → JPEG, da se vide na svakom računaru i telefonu (ADR-063).

Radi na serveru, za sve priloge: iz programa, pregledača i Android aplikacije. Ako pretvaranje ne uspe, čuva se original.
"""

from __future__ import annotations

import io
import logging
import threading
from dataclasses import replace
from pathlib import PurePath

from reklamacije.core.exif import with_exif
from reklamacije.core.services.complaints import AttachmentInput

log = logging.getLogger(__name__)
BRANDS = {b"heic", b"heix", b"heim", b"heis", b"mif1", b"msf1"}
MAX_PIXELS = 100_000_000
_one_at_a_time = threading.Lock()  # slika od 48 megapiksela zauzme oko 150 MB memorije


def is_heic(data: bytes) -> bool:
    return data[4:8] == b"ftyp" and data[8:12] in BRANDS


def to_jpeg(a: AttachmentInput, max_px: int) -> AttachmentInput:
    """JPEG sa podacima o snimanju, smanjen po podešavanju firme (0 = puna veličina); ostalo se ne menja."""
    if not is_heic(a.data):
        return a
    try:
        import pi_heif
        from PIL import Image

        with _one_at_a_time:
            heif = pi_heif.open_heif(io.BytesIO(a.data), convert_hdr_to_8bit=True)
            if heif.size[0] * heif.size[1] > MAX_PIXELS:
                raise ValueError("prevelika slika")
            exif, icc = heif.info.get("exif") or b"", heif.info.get("icc_profile")
            img: Image.Image = heif.to_pillow()  # već uspravna
            if img.mode != "RGB":
                full = img.convert("RGBA")
                img = Image.new("RGB", full.size, "white")
                img.paste(full, mask=full.getchannel("A"))
            if max_px > 0:
                side = max(max_px, 800)
                img.thumbnail((side, side), Image.Resampling.LANCZOS)
            out = io.BytesIO()
            img.save(out, "JPEG", quality=85 if max_px > 0 else 92, icc_profile=icc)
    except Exception as exc:  # noqa: BLE001 – prilog se nikad ne gubi zbog pretvaranja
        log.warning("HEIC slika nije pretvorena u JPG (%s); sačuvan je original.", type(exc).__name__)
        return a
    data = with_exif(out.getvalue(), exif.removeprefix(b"Exif\0\0")) or out.getvalue()
    return replace(a, filename=str(PurePath(a.filename).with_suffix(".jpg")), data=data, mime_type="image/jpeg",
                   kind="foto" if a.kind == "dokument" else a.kind)
