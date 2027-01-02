# pyright: reportMissingImports=false
"""Video snimci (ADR-061): slanje u delovima, nastavak, kompresija u pozadini, puštanje, stariji program."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import uuid
from datetime import timedelta
from pathlib import Path

import pytest

from reklamacije.apps.server import video
from reklamacije.apps.server.app import API
from reklamacije.core.security.permissions import Role
from reklamacije.core.services.complaints import AttachmentInput
from reklamacije.core.services.settings import VIDEO_HEIGHT_KEY
from reklamacije.infrastructure.database.attachments import CHUNK

from .test_phone import Env, T
from .test_server_services import new_complaint

MP4 = b"\0\0\0\x18ftypisom" + os.urandom(3 * CHUNK)
MOV = b"\0\0\0\x14ftypqt  " + os.urandom(2 * CHUNK)
SMALL = b"\0\0\0\x18ftypisom" + b"smanjeno" * 100


@pytest.fixture
def env(server_db, monkeypatch):
    monkeypatch.setattr(video, "ffmpeg", lambda: None)
    monkeypatch.setattr(video, "PART", CHUNK)
    e = Env(server_db)
    yield e
    e.app.state.videos.wait_idle()


def fake_ffmpeg(monkeypatch, code: int = 0) -> list[list[str]]:
    """Umesto pravog ffmpeg-a: upiše mali snimak na mesto rezultata. Pravi proverava ``proba_ffmpeg.py``."""
    calls: list[list[str]] = []

    def run(args, **_kw):  # noqa: ANN001, ANN202
        calls.append(args)
        Path(args[-1]).write_bytes(SMALL if code == 0 else b"")
        return subprocess.CompletedProcess(args, code)

    monkeypatch.setattr(video, "ffmpeg", lambda: "/usr/bin/ffmpeg")
    monkeypatch.setattr(video.subprocess, "run", run)
    return calls


def send(p, cid, data: bytes, name: str = "VID.mp4", base: str = T, headers: dict | None = None) -> str:
    r = p.post(f"{base}/reklamacije/{cid}/snimak", json={"naziv": name, "velicina": len(data)}, headers=headers)
    assert r.status_code == 200, r.text
    d = r.json()
    at = d["primljeno"]
    while at < len(data):
        r = p.post(f"{base}/snimci/{d['id']}/deo?od={at}", content=data[at:at + d["deo"]], headers=headers)
        assert r.status_code == 200, r.text
        at = r.json()["primljeno"]
    assert p.post(f"{base}/snimci/{d['id']}/kraj", headers=headers).status_code == 200
    return d["id"]


def videos(p, cid) -> list[dict]:
    return [x for x in p.get(f"{T}/reklamacije/{cid}").json()["prilozi"] if x["video"]]


def test_video_without_ffmpeg_is_kept_whole_and_streamed(env):
    p = env.signed_in()
    cid = new_complaint(env.svc, env.store).complaint_id
    send(p, cid, MOV)
    env.app.state.videos.wait_idle()
    (doc,) = videos(p, cid)
    assert doc["naziv"].startswith("snimak-") and doc["naziv"].endswith(".mov") and doc["velicina"] == len(MOV)
    link = f"{T}/prilozi/{doc['id']}"
    whole = p.get(link)
    assert whole.content == MOV and whole.headers["content-type"] == "video/quicktime"
    assert whole.headers["accept-ranges"] == "bytes" and int(whole.headers["content-length"]) == len(MOV)
    last = len(MOV) - 1
    for asked, start, end in (("bytes=0-1", 0, 1), ("bytes=10-", 10, last), ("bytes=-5", last - 4, last),
                              (f"bytes={CHUNK - 3}-{CHUNK + 3}", CHUNK - 3, CHUNK + 3), ("bytes=0-999999999", 0, last)):
        r = p.get(link, headers={"Range": asked})
        assert (r.status_code, r.content) == (206, MOV[start:end + 1])
        assert r.headers["content-range"] == f"bytes {start}-{end}/{len(MOV)}"
    assert p.get(link, headers={"Range": f"bytes={len(MOV)}-"}).status_code == 416
    assert not list(env.app.state.videos.folder.iterdir())  # original i zapis su obrisani


def test_long_part_is_split(env, monkeypatch):
    monkeypatch.setattr(video, "STREAM_PART", 1000)
    p = env.signed_in()
    cid = new_complaint(env.svc, env.store).complaint_id
    send(p, cid, MP4)
    env.app.state.videos.wait_idle()
    r = p.get(f"{T}/prilozi/{videos(p, cid)[0]['id']}", headers={"Range": "bytes=0-"})
    assert r.content == MP4[:1000] and r.headers["content-range"] == f"bytes 0-999/{len(MP4)}"


def test_compression_uses_resolution_chosen_by_admin(env, monkeypatch):
    calls = fake_ffmpeg(monkeypatch)
    p = env.signed_in()
    cid = new_complaint(env.svc, env.store).complaint_id
    send(p, cid, MOV)
    env.app.state.videos.wait_idle()
    env.svc["settings"].set_int(None, VIDEO_HEIGHT_KEY, 720)
    with pytest.raises(Exception, match="ponuđenih"):
        env.svc["settings"].set_int(None, VIDEO_HEIGHT_KEY, 800)
    send(p, cid, MOV)
    env.app.state.videos.wait_idle()
    first, second = (" ".join(c) for c in calls)
    assert "min(1920/max" in first and "4000k" in first and "min(1280/max" in second and "2000k" in second
    docs = videos(p, cid)
    assert [(d["velicina"], d["naziv"][-4:]) for d in docs] == [(len(SMALL), ".mp4")] * 2
    assert p.get(f"{T}/prilozi/{docs[0]['id']}").content == SMALL


def test_failed_compression_keeps_original(env, monkeypatch):
    fake_ffmpeg(monkeypatch, code=1)
    p = env.signed_in()
    cid = new_complaint(env.svc, env.store).complaint_id
    send(p, cid, MOV)
    env.app.state.videos.wait_idle()
    assert [d["velicina"] for d in videos(p, cid)] == [len(MOV)]


def test_interrupted_sending_continues(env):
    p = env.signed_in()
    cid = new_complaint(env.svc, env.store).complaint_id
    begin = {"naziv": "a.mp4", "velicina": len(MP4)}
    d = p.post(f"{T}/reklamacije/{cid}/snimak", json=begin).json()
    part = f"{T}/snimci/{d['id']}/deo"
    assert p.post(f"{part}?od=0", content=MP4[:CHUNK]).json() == {"primljeno": CHUNK}
    assert p.post(f"{part}?od=0", content=MP4[:CHUNK]).json() == {"primljeno": CHUNK}          # ponovljen deo
    assert p.post(f"{part}?od={2 * CHUNK}", content=MP4[:5]).json() == {"primljeno": CHUNK}    # preskočen deo
    assert p.post(f"{T}/snimci/{d['id']}/kraj").status_code == 400                             # nije stigao ceo
    assert p.post(f"{T}/reklamacije/{cid}/snimak", json=begin).json()["primljeno"] == CHUNK    # isti fajl kasnije
    assert send(p, cid, MP4, "a.mp4") == d["id"]
    env.app.state.videos.wait_idle()
    assert p.get(f"{T}/prilozi/{videos(p, cid)[0]['id']}").content == MP4
    # nedovršeno slanje ističe
    d = p.post(f"{T}/reklamacije/{cid}/snimak", json=begin).json()
    env.clock.now += timedelta(hours=25)
    p = env.signed_in()
    assert p.post(f"{T}/snimci/{d['id']}/deo?od=0", content=MP4[:CHUNK]).status_code == 404
    assert not list(env.app.state.videos.folder.iterdir())


def test_waiting_video_survives_restart(env, monkeypatch):
    jobs = env.app.state.videos
    monkeypatch.setattr(jobs, "_wake", lambda: None)  # server stao pre obrade
    p = env.signed_in()
    cid = new_complaint(env.svc, env.store).complaint_id
    send(p, cid, MOV)
    (shown,) = p.get(f"{T}/reklamacije/{cid}").json()["snimci_u_obradi"]
    assert shown["greska"] == "" and shown["moj"] and not videos(p, cid)
    again = video.VideoJobs(jobs.folder, env.clock, jobs.complaints, jobs.settings, jobs.store)
    again.wait_idle()
    assert len(videos(p, cid)) == 1 and not p.get(f"{T}/reklamacije/{cid}").json()["snimci_u_obradi"]


def test_error_is_shown_and_can_be_dismissed(env, monkeypatch):
    jobs = env.app.state.videos
    monkeypatch.setattr(video, "RETRY", 0.0)
    monkeypatch.setattr(jobs.store, "put_file", lambda *_a: (_ for _ in ()).throw(OSError("pun disk")))
    p = env.signed_in()
    cid = new_complaint(env.svc, env.store).complaint_id
    job = send(p, cid, MOV)
    jobs.wait_idle()
    (shown,) = p.get(f"{T}/reklamacije/{cid}").json()["snimci_u_obradi"]
    assert shown["greska"] == video.NOT_SAVED and not jobs.raw(jobs._jobs()[0]).exists()
    assert p.post(f"{T}/snimci/{job}/odustani").status_code == 200
    assert not p.get(f"{T}/reklamacije/{cid}").json()["snimci_u_obradi"]


def test_rights_and_limits(env, monkeypatch):
    cid = new_complaint(env.svc, env.store).complaint_id
    begin = {"naziv": "a.mp4", "velicina": len(MP4)}
    assert env.phone().post(f"{T}/reklamacije/{cid}/snimak", json=begin).status_code == 401
    assert env.phone().post(f"{T}/snimci/{uuid.uuid4().hex}/deo?od=0", content=MP4[:2 * CHUNK]).status_code == 401
    p = env.signed_in()
    d = p.post(f"{T}/reklamacije/{cid}/snimak", json=begin).json()
    env.user("jug", Role.OPERATOR, env.other)
    other = env.signed_in("jug")
    assert other.post(f"{T}/reklamacije/{cid}/snimak", json=begin).status_code in (403, 404)
    assert other.post(f"{T}/snimci/{d['id']}/deo?od=0", content=MP4[:CHUNK]).status_code == 404
    assert other.post(f"{T}/snimci/{d['id']}/kraj").status_code == 404
    # nije snimak: prvi deo se odbija i ništa ne ostaje
    r = p.post(f"{T}/snimci/{d['id']}/deo?od=0", content=b"<html>" + b"0" * 100)
    assert r.status_code == 400 and "nije video" in r.json()["greska"]
    assert not list(env.app.state.videos.folder.iterdir())
    # pun disk: odbija se pre slanja
    monkeypatch.setattr(video.shutil, "disk_usage", lambda _p: shutil._ntuple_diskusage(10, 9, video.SERVER_RESERVE))
    r = p.post(f"{T}/reklamacije/{cid}/snimak", json=begin)
    assert r.status_code == 400 and "prostora" in r.json()["greska"]


def test_computer_sends_and_downloads_in_parts(env):
    """Adrese za program; stariji program umesto velikog snimka dobija kratak tekst, da mu sinhronizacija ne stane."""
    pc, auth = env.pc, {"Authorization": f"Bearer {env.token}"}
    cid = new_complaint(env.svc, env.store).complaint_id
    send(pc, cid, MP4, "Oštećena guma.MP4", API, auth)
    assert isinstance(pc.get(f"{API}/reklamacije/{cid}/snimci", headers=auth).json(), list)
    env.app.state.videos.wait_idle()
    doc = env.svc["complaints"].get(None, cid)["documents"][-1]
    assert doc.filename == "Oštećena guma.mp4" and doc.kind == "video"
    got = b""
    while len(got) < doc.size:
        r = pc.get(f"{API}/prilozi/{doc.id}/deo?od={len(got)}", headers=auth)
        assert r.status_code == 200
        got += r.content
    assert got == MP4 and pc.get(f"{API}/prilozi/{doc.id}/deo?od={doc.size}", headers=auth).status_code == 400
    assert pc.get(f"{API}/prilozi/{doc.id}/deo?od=0").status_code == 401
    assert env.svc["complaints"].open_attachment(None, doc.id) == (doc.filename, MP4)


def test_older_program_does_not_load_big_video(env, monkeypatch):
    from reklamacije.apps.server import app

    monkeypatch.setattr(app, "MAX_ATTACHMENT", CHUNK)
    cid = new_complaint(env.svc, env.store).complaint_id
    env.svc["complaints"].add_attachment(None, cid, AttachmentInput("v.mp4", MP4, "video", "video/mp4"))
    doc = env.svc["complaints"].get(None, cid)["documents"][-1]
    assert env.svc["complaints"].open_attachment(None, doc.id) == ("v.mp4", video.FOR_OLD_PROGRAM)


def test_recording_details_are_kept():
    """Mesto, vreme i uređaj ostaju u smanjenom snimku (ADR-062)."""
    args = video.command("ffmpeg", Path("a"), Path("b"), 1080, "video/mp4")
    assert args[args.index("-map_metadata") + 1] == "0" and "use_metadata_tags" in args[args.index("-movflags") + 1]


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="nema ffmpeg-a – proverava posao „server“ na GitHub-u")
def test_real_ffmpeg():
    script = Path(__file__).with_name("proba_ffmpeg.py")
    subprocess.run([sys.executable, str(script)], check=True, env={**os.environ, "PYTHONPATH": "src"})


def test_admin_is_warned_about_disk_space(env, monkeypatch):
    """Upozorenje dobija samo administrator, pre nego što server prestane da prima snimke."""
    env.user("jug", Role.OPERATOR, env.other)
    admin, seller = env.signed_in(), env.signed_in("jug")
    auth = {"Authorization": f"Bearer {env.token}"}
    for gb, text in ((50, ""), (5, "još 5,0 GB. Oslobodite"), (2, "više ne prima video")):
        monkeypatch.setattr(video.shutil, "disk_usage", lambda _p, gb=gb: shutil._ntuple_diskusage(100, 1, gb * 1024 ** 3))
        shown = admin.get(f"{T}/ja").json()["upozorenje"]
        assert text in shown and bool(text) == bool(shown)
        assert seller.get(f"{T}/ja").json()["upozorenje"] == ""
        assert env.pc.get(f"{API}/mogucnosti", headers=auth).json()["slobodno_na_disku"] == gb * 1024 ** 3


def test_full_disk_does_not_stop_processing(env, monkeypatch):
    """Ni zapis o snimku ne može da se upiše: obrada čeka, pa nastavlja kad bude mesta."""
    monkeypatch.setattr(video, "RETRY", 0.01)
    real, failed = video.VideoJobs._save, []

    def save(self, job):  # noqa: ANN001, ANN202
        if job.pokusaja == 1 and not failed:
            failed.append(1)
            raise OSError("pun disk")
        return real(self, job)

    monkeypatch.setattr(video.VideoJobs, "_save", save)
    p = env.signed_in()
    cid = new_complaint(env.svc, env.store).complaint_id
    send(p, cid, MP4)
    env.app.state.videos.wait_idle()
    assert failed and len(videos(p, cid)) == 1
