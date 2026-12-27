"""Logo za dokumente: bez praznih ivica i u veličini koja popunjava mesto u zaglavlju (ADR-057).

Pillow dolazi uz ReportLab (isti paket čita slike i u PDF-u), pa radi i u programu i na serveru.
"""

from __future__ import annotations

import io
from functools import lru_cache

from PIL import Image, ImageChops, ImageOps

MAX_SIDE = 1600        # piksela; za štampu na 60 mm je i pola od toga dovoljno
NEAR_WHITE = 235       # ivica je „bela“ ako su sve tri boje iznad ovoga
CONTENT = 24           # razlika od podloge koja se računa kao deo logotipa (šum JPEG-a je manji)
MAX_WIDTH_MM = 60.0
MIN_DPI = 150          # ispod ovoga je logo na papiru mutan


def _above(limit: int) -> list[int]:
    return [0] * (limit + 1) + [255] * (255 - limit)


def _content_box(img: Image.Image) -> tuple[int, int, int, int] | None:
    """Okvir vidljivog dela: bez providnih, pa bez belih ivica. Obojena podloga je deo logotipa."""
    visible = img.getchannel("A").point(_above(16)).getbbox()
    if visible is None:
        return None
    flat = Image.new("RGB", img.size, "white")
    flat.paste(img, mask=img.getchannel("A"))
    left, top, right, bottom = visible
    corners = [flat.getpixel(p) for p in ((left, top), (right - 1, top), (left, bottom - 1), (right - 1, bottom - 1))]
    if any(min(c) < NEAR_WHITE for c in corners if isinstance(c, tuple)):
        return visible
    background = Image.new("RGB", img.size, min(corners))  # type: ignore[type-var]
    r, g, b = ImageChops.difference(flat, background).split()
    drawn = ImageChops.lighter(ImageChops.lighter(r, g), b).point(_above(CONTENT)).getbbox()
    return drawn or visible  # beo logo na providnoj podlozi


@lru_cache(maxsize=16)
def prepare_logo(data: bytes) -> tuple[bytes, int, int]:
    """Logo bez praznih ivica (PNG), širina i visina u pikselima. ``ValueError`` ako slika nije čitljiva."""
    try:
        with Image.open(io.BytesIO(data)) as src:
            img = ImageOps.exif_transpose(src).convert("RGBA")
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
        raise ValueError("Slika logotipa nije čitljiva.") from exc
    box = _content_box(img)
    if box:
        img = img.crop(box)
    img.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue(), img.width, img.height


def logo_size(width: int, height: int, height_mm: float) -> tuple[float, float]:
    """Širina i visina u mm: puna visina zaglavlja, a širok logo sme da zauzme do ``MAX_WIDTH_MM``."""
    limit = max(2.2 * height_mm, min(3.2 * height_mm, MAX_WIDTH_MM))
    w = min(limit, height_mm * width / height)
    return w, w * height / width


def is_blurry(width: int, height: int, height_mm: float) -> bool:
    """Premalo piksela za štampu u toj veličini."""
    return width / (logo_size(width, height, height_mm)[0] / 25.4) < MIN_DPI
