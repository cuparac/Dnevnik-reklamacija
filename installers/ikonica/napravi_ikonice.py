"""Pravi ikonice aplikacije iz izvorne slike (pokreće se ručno kad se slika promeni).

    uv run python installers/ikonica/napravi_ikonice.py

Izvor: ``ikonica-izvor.png`` (kvadrat, zaobljeni uglovi na crnoj pozadini). Crna pozadina
oko zaobljenih uglova postaje providna (maska zaobljenog kvadrata sa mekom ivicom).
Izlaz u ``src/reklamacije/assets/icons``: ``ikonica.png`` (prozor programa), ``ikonica.ico``
(Windows) i ``ikonica.icns`` (macOS, sa standardnom providnom marginom).
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

HERE = Path(__file__).resolve().parent
OUT = HERE.parents[1] / "src" / "reklamacije" / "assets" / "icons"
SIZE = 1024
SCALE = 4  # maska se crta uvećano pa smanjuje – glatka ivica


def content_box(img: Image.Image, threshold: int = 40) -> tuple[int, int, int, int]:
    """Okvir ne-crnog dela slike (sama ikonica bez crne pozadine)."""
    gray = img.convert("L").point(lambda v: 255 if v > threshold else 0)  # type: ignore[operator]
    box = gray.getbbox()
    if box is None:
        raise SystemExit("Izvorna slika je prazna.")
    return box


def corner_radius(img: Image.Image, box: tuple[int, int, int, int], threshold: int = 40) -> int:
    """Poluprečnik zaobljenja: koliko je crnih piksela na dijagonali od gornjeg levog ugla."""
    left, top, _r, _b = box
    px = img.convert("L").load()
    assert px is not None
    d = 0
    while d < min(img.size) // 2 and px[left + d, top + d] <= threshold:  # type: ignore[operator]
        d += 1
    # na dijagonali kruga: d = r·(1 − 1/√2)
    return round(d / (1 - 2 ** -0.5))


def main() -> None:
    src = Image.open(HERE / "ikonica-izvor.png").convert("RGB")
    box = content_box(src)
    radius = corner_radius(src, box)
    icon = src.crop(box).resize((SIZE, SIZE), Image.Resampling.LANCZOS)
    r = round(radius * SIZE / (box[2] - box[0]))
    big = Image.new("L", (SIZE * SCALE, SIZE * SCALE), 0)
    ImageDraw.Draw(big).rounded_rectangle((0, 0, SIZE * SCALE - 1, SIZE * SCALE - 1), radius=r * SCALE, fill=255)
    mask = big.resize((SIZE, SIZE), Image.Resampling.LANCZOS)
    mask = ImageChops.multiply(mask, mask.filter(ImageFilter.MinFilter(3)))  # bez tamnog oboda
    out = icon.convert("RGBA")
    out.putalpha(mask)
    OUT.mkdir(parents=True, exist_ok=True)
    out.resize((256, 256), Image.Resampling.LANCZOS).save(OUT / "ikonica.png")
    out.save(OUT / "ikonica.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    # macOS: Apple-ov šablon ikonice ima providnu marginu (sadržaj 824 od 1024 px)
    mac = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    inner = round(SIZE * 824 / 1024)
    mac.alpha_composite(out.resize((inner, inner), Image.Resampling.LANCZOS), ((SIZE - inner) // 2,) * 2)
    mac.save(OUT / "ikonica.icns")
    print(f"Okvir {box}, zaobljenje {radius}px → {OUT}")


if __name__ == "__main__":
    main()
