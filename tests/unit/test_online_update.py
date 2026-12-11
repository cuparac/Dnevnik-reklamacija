"""Online nadogradnja (ADR-031): potpisan opis izdanja, provera i preuzimanje – bez interneta."""

from __future__ import annotations

import hashlib
import io
import json
import os
import urllib.error
from pathlib import Path

import pytest

from reklamacije.infrastructure import online_update, release
from reklamacije.infrastructure.security import ed25519
from reklamacije.infrastructure.update import UpdateError

SEED = bytes(range(32))
KEY = (ed25519.public_key(SEED).hex(),)
API = "https://api.github.com/repos/x/y/releases/latest"
CI = {"login": "github-actions[bot]", "id": 41898282, "type": "Bot"}


class FakeResponse(io.BytesIO):
    status = 200


class FakeGitHub:
    """Mesto GitHub-a: URL → sadržaj; beleži svaki zahtev."""

    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}
        self.requests: list[str] = []
        self.fail: set[str] = set()

    def __call__(self, url: str) -> FakeResponse:
        self.requests.append(url)
        if url in self.fail:
            raise OSError("mreža")
        if url not in self.files:
            raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)  # type: ignore[arg-type]
        return FakeResponse(self.files[url])

    def publish(self, tmp: Path, version: str, *, sign_with: bytes = SEED, zip_bytes: bytes | None = None,
                tamper: bool = False, tag: str | None = None,
                author: dict | None = None) -> bytes:
        zip_bytes = zip_bytes if zip_bytes is not None else os.urandom(300_000)
        folder = tmp / f"izdanje-{version}-{len(self.files)}-{os.urandom(4).hex()}"
        folder.mkdir()
        (folder / "DnevnikReklamacija-macOS-ARM64-Portable.zip").write_bytes(zip_bytes)
        (folder / "DnevnikReklamacija-Windows-x64-Portable.zip").write_bytes(b"w" * 1000)
        manifest = release.build_manifest(version, "abc1234", folder)
        sig = release.sign_manifest(sign_with, manifest)
        if tamper:
            manifest = manifest.replace(b"abc1234", b"abc9999")
        base = f"https://github.com/x/y/releases/download/{tag or 'v' + version}/"
        assets = [{"name": n, "browser_download_url": base + n, "size": len(b)} for n, b in
                  [(release.MANIFEST_NAME, manifest), (release.SIGNATURE_NAME, sig.encode()),
                   ("DnevnikReklamacija-macOS-ARM64-Portable.zip", zip_bytes),
                   ("DnevnikReklamacija-Windows-x64-Portable.zip", b"w" * 1000)]]
        for a, b in zip(assets, [manifest, sig.encode(), zip_bytes, b"w" * 1000], strict=True):
            self.files[a["browser_download_url"]] = b
        self.files[API] = json.dumps({"tag_name": tag or f"v{version}", "assets": assets, "body": "Novo: X",
                                      "published_at": "2026-12-11T10:00:00Z",
                                      "author": author if author is not None else CI}).encode()
        return zip_bytes


def _check(gh: FakeGitHub, current: str = "0.1.0", target: str = "macOS-ARM64", keys=KEY):
    return online_update.check(current, target, opener=gh, api_url=API, keys=keys)


def test_offer_and_download(tmp_path):
    gh = FakeGitHub()
    payload = gh.publish(tmp_path, "0.2.0")
    offer = _check(gh)
    assert offer is not None and offer.version == "0.2.0" and offer.notes == "Novo: X"
    assert offer.file.sha256 == hashlib.sha256(payload).hexdigest()
    seen: list[int] = []
    path = online_update.download(offer, tmp_path / "preuzeto", lambda d, t: seen.append(d) or True, opener=gh)
    assert path.read_bytes() == payload and seen[-1] == len(payload)
    assert not list((tmp_path / "preuzeto").glob("*.preuzimanje"))
    # ništa osim GitHub adresa izdanja
    assert all(u == API or u.startswith("https://github.com/x/y/releases/download/") for u in gh.requests)


def test_not_newer_or_no_release(tmp_path):
    gh = FakeGitHub()
    assert _check(gh) is None  # 404 – nema objavljenog izdanja
    gh.publish(tmp_path, "0.1.0")
    assert _check(gh) is None
    assert _check(gh, current="0.3.0") is None


def test_signature_rules(tmp_path):
    gh = FakeGitHub()
    gh.publish(tmp_path, "0.2.0", sign_with=os.urandom(32))  # tuđi ključ
    with pytest.raises(UpdateError, match="Potpis izdanja NIJE ispravan"):
        _check(gh)
    gh = FakeGitHub()
    gh.publish(tmp_path, "0.2.0", tamper=True)
    with pytest.raises(UpdateError, match="NIJE ispravan"):
        _check(gh)
    gh = FakeGitHub()
    gh.publish(tmp_path, "0.2.0", tag="v0.3.0")
    with pytest.raises(UpdateError, match="ne odgovara izdanju"):
        _check(gh)


def test_unsigned_release_and_missing_platform(tmp_path):
    gh = FakeGitHub()
    gh.publish(tmp_path, "0.2.0")
    rel = json.loads(gh.files[API])
    rel["assets"] = [a for a in rel["assets"] if a["name"] != release.SIGNATURE_NAME]
    gh.files[API] = json.dumps(rel).encode()
    with pytest.raises(UpdateError, match="nije potpisano"):
        _check(gh)
    gh = FakeGitHub()
    gh.publish(tmp_path, "0.2.0")
    with pytest.raises(UpdateError, match="nema paket za ovu platformu"):
        _check(gh, target="Windows-ARM64")


def test_download_rejects_changed_zip_and_cancel(tmp_path):
    gh = FakeGitHub()
    gh.publish(tmp_path, "0.2.0")
    offer = _check(gh)
    assert offer is not None
    gh.files[offer.url] = os.urandom(offer.file.size)  # ista veličina, drugi sadržaj
    with pytest.raises(UpdateError, match="ne poklapa"):
        online_update.download(offer, tmp_path / "p", opener=gh)
    gh.files[offer.url] = os.urandom(offer.file.size + 10)
    with pytest.raises(UpdateError, match="veći od opisanog"):
        online_update.download(offer, tmp_path / "p", opener=gh)
    with pytest.raises(online_update.UpdateCancelled):
        online_update.download(offer, tmp_path / "p", lambda d, t: False, opener=gh)
    assert not list((tmp_path / "p").iterdir())  # ništa nije ostalo


def test_offline(tmp_path):
    gh = FakeGitHub()
    gh.fail.add(API)
    with pytest.raises(UpdateError, match="Nema veze"):
        _check(gh)


def test_manifest_format(tmp_path):
    with pytest.raises(UpdateError):
        release.build_manifest("0.2", "", tmp_path)
    with pytest.raises(UpdateError, match="nema Portable"):
        release.build_manifest("0.2.0", "", tmp_path)
    (tmp_path / "DnevnikReklamacija-macOS-ARM64-Portable.zip").write_bytes(b"z")
    data = release.build_manifest("0.2.0", "c", tmp_path)
    m = release.parse_manifest(data)
    assert m.tag == "v0.2.0" and list(m.packages) == ["macOS-ARM64"]
    bad = json.loads(data)
    bad["paketi"]["macOS-ARM64"]["fajl"] = "../zlo.zip"
    with pytest.raises(UpdateError):
        release.parse_manifest(json.dumps(bad).encode())


def test_owner_tool_key_sign_check(tmp_path, monkeypatch, capsys):
    """Alat vlasnika: šifrovan ključ → opis izdanja → potpis → provera (kao u uputstvu)."""
    pytest.importorskip("cryptography")
    import getpass
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "izdanje", Path(__file__).resolve().parents[2] / "installers" / "release" / "izdanje.py")
    assert spec is not None and spec.loader is not None
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    monkeypatch.setattr(getpass, "getpass", lambda prompt="": "duga-lozinka-123")
    key = tmp_path / "kljuc.pem"
    assert tool.main(["novi-kljuc", str(key)]) == 0
    pub = capsys.readouterr().out.strip().splitlines()[-1]
    assert len(pub) == 64 and b"ENCRYPTED" in key.read_bytes()
    assert tool.main(["novi-kljuc", str(key)]) == 1  # ne prepisuje postojeći ključ
    zips = tmp_path / "dist"
    zips.mkdir()
    (zips / "DnevnikReklamacija-Windows-x64-Portable.zip").write_bytes(b"paket")
    manifest = tmp_path / "IZDANJE.json"
    assert tool.main(["opis", "--verzija", "v0.2.0", "--commit", "abc", "--folder", str(zips),
                      "--izlaz", str(manifest)]) == 0
    monkeypatch.setattr(release, "RELEASE_KEYS", (pub,))
    monkeypatch.setattr("builtins.input", lambda prompt="": "ne")
    assert tool.main(["potpisi", str(manifest), "--kljuc", str(key)]) == 1
    monkeypatch.setattr("builtins.input", lambda prompt="": "POTPIŠI")
    assert tool.main(["potpisi", str(manifest), "--kljuc", str(key)]) == 0
    assert tool.main(["proveri", str(manifest), "--zipovi", str(zips)]) == 0
    (zips / "DnevnikReklamacija-Windows-x64-Portable.zip").write_bytes(b"izmenjen")
    assert tool.main(["proveri", str(manifest), "--zipovi", str(zips)]) == 1
    monkeypatch.setattr(getpass, "getpass", lambda prompt="": "pogresna-lozinka")
    with pytest.raises(SystemExit):
        tool.main(["potpisi", str(manifest), "--kljuc", str(key)])



def test_without_keys_only_releases_made_by_ci(tmp_path):
    """Izmena ADR-031: bez ugrađenog ključa program prihvata samo izdanje koje je napravio CI ovog
    repozitorijuma (posle odobrenja vlasnika), sa fajlovima iz tog izdanja; zbirovi i dalje važe."""
    gh = FakeGitHub()
    payload = gh.publish(tmp_path, "0.2.0")
    rel = json.loads(gh.files[API])
    rel["assets"] = [a for a in rel["assets"] if a["name"] != release.SIGNATURE_NAME]
    gh.files[API] = json.dumps(rel).encode()
    # u izdanju su i paketi servera i kontrolni zbirovi – program ih ne preuzima
    base = "https://github.com/x/y/releases/download/v0.2.0/"
    rel["assets"] += [{"name": n, "browser_download_url": base + n, "size": 10}
                      for n in ("DnevnikServer-Linux.tar.gz", "DnevnikServer-Windows-x64.zip", "KONTROLNI-ZBIROVI.txt")]
    gh.files[API] = json.dumps(rel).encode()
    offer = _check(gh, keys=())
    assert offer is not None and offer.version == "0.2.0"
    assert not any("DnevnikServer" in u or "KONTROLNI" in u for u in gh.requests)
    assert online_update.download(offer, tmp_path / "p", opener=gh).read_bytes() == payload
    assert not any(u.endswith(release.SIGNATURE_NAME) for u in gh.requests)
    with pytest.raises(UpdateError, match="nije potpisano"):  # ugrađen ključ → potpis obavezan
        _check(gh, keys=KEY)

    for author in ({"login": "cuparac", "id": 123, "type": "User"},          # ručno postavljeno izdanje
                   {"login": "github-actions[bot]", "id": 999, "type": "Bot"},  # lažno ime
                   {}):
        gh = FakeGitHub()
        gh.publish(tmp_path, "0.2.0", author=author)
        with pytest.raises(UpdateError, match="nije napravio postupak izdanja"):
            _check(gh, keys=())
        with pytest.raises(UpdateError, match="nije napravio postupak izdanja"):
            _check(gh)  # ni sa potpisom

    gh = FakeGitHub()
    gh.publish(tmp_path, "0.2.0")
    rel = json.loads(gh.files[API])
    rel["assets"][2]["browser_download_url"] = "https://zlo.example/DnevnikReklamacija-macOS-ARM64-Portable.zip"
    gh.files[API] = json.dumps(rel).encode()
    with pytest.raises(UpdateError, match="sa druge adrese"):
        _check(gh, keys=())
    rel["assets"] = [a for a in rel["assets"] if a["name"] == "DnevnikReklamacija-Windows-x64-Portable.zip"]
    gh.files[API] = json.dumps(rel).encode()
    with pytest.raises(UpdateError, match="nema opis paketa"):
        _check(gh, keys=())


def test_ci_tool_check_without_signature(tmp_path, monkeypatch, capsys):
    """CI: „opis“ + „proveri“ bez potpisa (dok u programu nema ključa); sa ključem potpis je obavezan."""
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "izdanje", Path(__file__).resolve().parents[2] / "installers" / "release" / "izdanje.py")
    assert spec is not None and spec.loader is not None
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    zips = tmp_path / "dist"
    zips.mkdir()
    (zips / "DnevnikReklamacija-Windows-x64-Portable.zip").write_bytes(b"paket")
    manifest = tmp_path / "IZDANJE.json"
    assert tool.main(["opis", "--verzija", "v1.0.0", "--folder", str(zips), "--izlaz", str(manifest)]) == 0
    monkeypatch.setattr(release, "RELEASE_KEYS", ())
    assert tool.main(["proveri", str(manifest), "--zipovi", str(zips)]) == 0
    assert "bez potpisa" in capsys.readouterr().out
    (zips / "DnevnikReklamacija-Windows-x64-Portable.zip").write_bytes(b"izmenjen")
    assert tool.main(["proveri", str(manifest), "--zipovi", str(zips)]) == 1
    monkeypatch.setattr(release, "RELEASE_KEYS", KEY)
    assert tool.main(["proveri", str(manifest)]) == 1  # ključ u programu → bez potpisa ne prolazi
