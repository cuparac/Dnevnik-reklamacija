# pyright: reportMissingImports=false
"""HEIC fotografija postaje JPEG na serveru, sa podacima o snimanju (ADR-063)."""

import base64
import io
from pathlib import Path

from PIL import Image

from reklamacije.apps.server.heic import to_jpeg
from reklamacije.core.services.complaints import AttachmentInput

from .test_phone import Env, T
from .test_server_services import new_complaint

HEIC = (Path(__file__).parents[2] / "android/test/slike/a.heic").read_bytes()  # napravio macOS; uspravna, EXIF položaj 6


def check(data: bytes, size: tuple[int, int]) -> None:
    img = Image.open(io.BytesIO(data))
    img.load()
    exif = img.getexif()
    assert (img.format, img.size, exif[0x0112], exif[0x0110]) == ("JPEG", size, 1, "Telefon 1")
    assert exif.get_ifd(0x8769)[0x9003] == "2026:12:28 10:00:00"
    assert [float(x) for x in exif.get_ifd(0x8825)[2]] == [44.0, 48.0, 36.5]


def test_conversion():
    for px, size in ((1600, (900, 1200)), (800, (600, 800)), (100, (600, 800)), (0, (900, 1200))):
        a = to_jpeg(AttachmentInput("IMG_1.HEIC", HEIC, "dokument"), px)
        assert (a.filename, a.mime_type, a.kind) == ("IMG_1.jpg", "image/jpeg", "foto")
        check(a.data, size)
    assert to_jpeg(AttachmentInput("racun.heic", HEIC, "racun"), 800).kind == "racun"


def test_original_is_kept_when_conversion_is_not_possible():
    for data in (HEIC[:2000], HEIC[:40], b"%PDF-1.7", HEIC[:8] + b"avif" + HEIC[12:]):
        a = AttachmentInput("a.heic", data)
        assert to_jpeg(a, 1600) is a


def test_program_and_browser(server_db):
    env = Env(server_db)
    cid = new_complaint(env.svc, env.store).complaint_id
    env.svc["complaints"].add_attachment(None, cid, AttachmentInput("IMG_1.heic", HEIC, "foto", "image/heic"))
    web = env.signed_in()
    r = web.post(f"{T}/reklamacije/{cid}/prilozi", json={"fajlovi": [{"naziv": "IMG_2.heic", "sadrzaj": base64.b64encode(HEIC).decode()}]})
    assert r.status_code == 200, r.text
    docs = env.svc["complaints"].get(None, cid)["documents"]
    assert [d.filename for d in docs if d.filename.startswith("IMG")] == ["IMG_1.jpg", "IMG_2.jpg"]
    for d in docs:
        if d.filename.startswith("IMG"):
            data = env.svc["complaints"].open_attachment(None, d.id)[1]
            assert d.size == len(data) and d.mime_type == "image/jpeg"
            check(data, (900, 1200))
