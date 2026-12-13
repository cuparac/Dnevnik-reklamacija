"""Opis izdanja programa ``IZDANJE.json`` i potpis vlasnika (ADR-031).

``IZDANJE.json`` pravi CI za oznaku ``vX.Y.Z``: verzija, oznaka, commit i za svaku platformu ime,
veličina i SHA-256 Portable ZIP-a. Vlasnik ga potpisuje na svom računaru (Ed25519) – potpis je u
``IZDANJE.json.sig`` (64 bajta, heksadecimalno). Program prihvata izdanje samo ako je potpis ispravan
za jedan od javnih ključeva u ``RELEASE_KEYS``, a ZIP samo ako mu se SHA-256 poklapa.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from reklamacije.infrastructure.security import ed25519
from reklamacije.infrastructure.update import UpdateError

FORMAT = "dnevnik-reklamacija-izdanje"
MANIFEST_NAME = "IZDANJE.json"
SIGNATURE_NAME = "IZDANJE.json.sig"
MAX_MANIFEST = 64 * 1024
ZIP_PATTERN = re.compile(r"^DnevnikReklamacija-(?P<target>[A-Za-z0-9-]+)-Portable\.zip$")
# paketi servera (ADR-037) – u posebnom delu opisa („server_paketi“): stariji programi ga ne čitaju
SERVER_PATTERN = re.compile(r"^DnevnikServer-(?P<target>Linux|Windows-x64)\.(?:tar\.gz|zip)$")
VERSION_PATTERN = re.compile(r"^\d+\.\d+\.\d+$")

# Javni ključevi vlasnika izdanja (Ed25519, heksadecimalno). Novi ključ (npr. posle gubitka starog)
# ulazi u program novom verzijom koja se jednom instalira ručno iz ZIP-a (ADR-031).
RELEASE_KEYS: tuple[str, ...] = ()


@dataclass(frozen=True)
class ReleaseFile:
    name: str
    size: int
    sha256: str


@dataclass(frozen=True)
class ReleaseManifest:
    version: str
    tag: str
    created: str
    commit: str
    packages: dict[str, ReleaseFile]
    server_packages: dict[str, ReleaseFile] = field(default_factory=dict)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def build_manifest(version: str, commit: str, folder: Path, now: datetime | None = None) -> bytes:
    """``IZDANJE.json`` za sve Portable ZIP-ove u folderu (CI, posle izrade svih platformi)."""
    if not VERSION_PATTERN.match(version):
        raise UpdateError(f"Verzija „{version}“ nije oblika X.Y.Z.")
    packages = {}
    for f in sorted(folder.glob("DnevnikReklamacija-*-Portable.zip")):
        m = ZIP_PATTERN.match(f.name)
        if m:
            packages[m["target"]] = {"fajl": f.name, "velicina": f.stat().st_size, "sha256": sha256_file(f)}
    if not packages:
        raise UpdateError(f"U folderu {folder} nema Portable ZIP-ova.")
    servers = {}
    for f in sorted(folder.glob("DnevnikServer-*")):
        m = SERVER_PATTERN.match(f.name)
        if m:
            servers[m["target"]] = {"fajl": f.name, "velicina": f.stat().st_size, "sha256": sha256_file(f)}
    data: dict[str, object] = {"format": FORMAT, "verzija": version, "oznaka": f"v{version}", "commit": commit,
                               "napravljeno": (now or datetime.now(UTC)).isoformat(timespec="seconds"),
                               "paketi": packages}
    if servers:
        data["server_paketi"] = servers
    return (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def parse_manifest(data: bytes) -> ReleaseManifest:
    try:
        d = json.loads(data.decode("utf-8"))
        if d.get("format") != FORMAT or not VERSION_PATTERN.match(str(d["verzija"])):
            raise ValueError
        packages = _files(dict(d["paketi"]), ZIP_PATTERN)
        servers = _files(dict(d.get("server_paketi") or {}), SERVER_PATTERN)
        manifest = ReleaseManifest(str(d["verzija"]), str(d["oznaka"]), str(d.get("napravljeno", "")),
                                   str(d.get("commit", "")), packages, servers)
    except (ValueError, KeyError, TypeError, AttributeError, UnicodeDecodeError):
        raise UpdateError("Opis izdanja (IZDANJE.json) nije ispravan.") from None
    if manifest.tag != f"v{manifest.version}":
        raise UpdateError("Opis izdanja (IZDANJE.json) nije ispravan.")
    return manifest


def _files(section: dict[str, Any], pattern: re.Pattern[str]) -> dict[str, ReleaseFile]:
    out = {}
    for target, p in section.items():
        name, size, digest = str(p["fajl"]), int(p["velicina"]), str(p["sha256"]).lower()
        m = pattern.match(name)
        if not m or m["target"] != target or size <= 0 or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError
        out[target] = ReleaseFile(name, size, digest)
    return out


def sign_manifest(seed: bytes, data: bytes) -> str:
    return ed25519.sign(seed, data).hex() + "\n"


def verify_manifest(data: bytes, signature: str | bytes, keys: tuple[str, ...] | None = None) -> ReleaseManifest:
    """Proverava potpis vlasnika, pa tek onda čita opis izdanja."""
    keys = RELEASE_KEYS if keys is None else keys
    if not keys:
        raise UpdateError("U ovu verziju programa nije ugrađen ključ za proveru izdanja – online "
                          "nadogradnja nije moguća (nadogradite ručno iz ZIP fajla).")
    if len(data) > MAX_MANIFEST:
        raise UpdateError("Opis izdanja je prevelik.")
    text = signature.decode("ascii", "replace") if isinstance(signature, bytes) else signature
    try:
        sig = bytes.fromhex(text.strip())
    except ValueError:
        sig = b""
    if not any(ed25519.verify(bytes.fromhex(k), data, sig) for k in keys):
        raise UpdateError("Potpis izdanja NIJE ispravan – izdanje nije od vlasnika programa ili je izmenjeno. "
                          "Ne nadograđujte; javite vlasniku programa.")
    return parse_manifest(data)
