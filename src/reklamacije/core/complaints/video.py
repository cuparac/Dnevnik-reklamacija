"""Video snimci kao prilog (ADR-061): koje vrste se primaju i kako se prepoznaju po sadržaju."""

from __future__ import annotations

from pathlib import PurePath

EXTENSIONS = (".mp4", ".mov", ".m4v", ".3gp", ".webm")
HEIGHTS = {1080: "Full HD (1080p) – bolja slika", 720: "HD (720p) – upola manje mesta"}
PART = 8 * 1024 * 1024  # snimak se šalje i preuzima u delovima
KIND = "video"
_IMAGES = {b"heic", b"heix", b"hevc", b"hevx", b"heim", b"heis", b"mif1", b"msf1", b"avif", b"avis"}  # isti omot kao mp4


def is_video(filename: str) -> bool:
    return PurePath(filename).suffix.lower() in EXTENSIONS


def video_type(data: bytes) -> tuple[str, str] | None:
    """(vrsta, nastavak) po sadržaju – nazivu fajla se ne veruje."""
    if data[4:8] == b"ftyp":
        brand = data[8:12]
        if brand in _IMAGES or brand.startswith(b"M4A"):
            return None
        if brand == b"qt  ":
            return "video/quicktime", ".mov"
        return ("video/3gpp", ".3gp") if brand.startswith(b"3g") else ("video/mp4", ".mp4")
    if data.startswith(b"\x1a\x45\xdf\xa3") and b"webm" in data[:64]:
        return "video/webm", ".webm"
    return None
