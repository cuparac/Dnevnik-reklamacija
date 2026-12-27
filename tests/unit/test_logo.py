"""Logo na dokumentima: prazne ivice i veličina (ADR-057)."""

import io

import pytest
from PIL import Image

from reklamacije.infrastructure.documents.logo import is_blurry, logo_size, prepare_logo

RED = (200, 40, 50)


def _img(size, box, background, mode="RGB", fmt="PNG", color=RED) -> bytes:
    img = Image.new(mode, size, background)
    img.paste(color if mode == "RGB" else (*color, 255), box)
    out = io.BytesIO()
    img.save(out, fmt)
    return out.getvalue()


@pytest.mark.parametrize("data", [
    _img((1000, 1000), (250, 400, 750, 600), "white"),
    _img((1000, 1000), (250, 400, 750, 600), (0, 0, 0, 0), "RGBA"),
    _img((1000, 1000), (250, 400, 750, 600), (255, 255, 255, 0), "RGBA", color=(255, 255, 255)),  # beo logo, providno
])
def test_empty_edges_are_cut(data):
    assert prepare_logo(data)[1:] == (500, 200)


def test_jpeg_noise_is_not_content():
    _png, w, h = prepare_logo(_img((1000, 1000), (250, 400, 750, 600), "white", fmt="JPEG"))
    assert abs(w - 500) <= 16 and abs(h - 200) <= 16


def test_coloured_background_belongs_to_logo():
    assert prepare_logo(_img((600, 300), (200, 100, 400, 200), (20, 60, 120), color=(255, 255, 255)))[1:] == (600, 300)


def test_odd_images():
    assert prepare_logo(_img((100, 50), (0, 0, 0, 0), "white"))[1:] == (100, 50)       # sve belo
    assert prepare_logo(_img((4000, 1000), (0, 0, 4000, 1000), "white"))[1:] == (1600, 400)
    for bad in (b"nije slika", b"\x89PNG\r\n\x1a\nskraceno", b""):
        with pytest.raises(ValueError):
            prepare_logo(bad)


def test_size_keeps_proportions_and_fits():
    assert logo_size(100, 100, 18) == (18, 18)
    assert logo_size(200, 100, 18) == (36, 18)
    w, h = logo_size(600, 100, 18)
    assert w == pytest.approx(57.6) and h == pytest.approx(9.6)
    for ratio in (0.2, 1, 3, 12):
        for height in (10, 18, 35):
            w, h = logo_size(round(1000 * ratio), 1000, height)
            assert h <= height + 1e-9 and w <= 77 and w / h == pytest.approx(ratio)


def test_small_picture_is_reported():
    assert is_blurry(100, 40, 18) and not is_blurry(600, 240, 18)
