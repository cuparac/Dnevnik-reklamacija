"""Online nadogradnja: provera i preuzimanje izdanja sa GitHub-a (ADR-031, izmena 11.12.2026).

* ``check`` – samo kada administrator klikne „Proveri nadogradnju“ ili uz uključenu dnevnu proveru:
  čita poslednje **objavljeno** izdanje (GitHub ne vraća nacrte ni „pre-release“) preko HTTPS-a sa
  proverenim sertifikatom; prihvata samo izdanje koje je napravio CI ovog repozitorijuma
  (``github-actions[bot]`` – posao „izdanje“ posle odobrenja vlasnika) sa fajlovima iz tog izdanja,
  preuzima ``IZDANJE.json`` (veličine i SHA-256 paketa) i vraća ponudu ako je verzija novija. Ako su u
  program ugrađeni ključevi (``release.RELEASE_KEYS``), obavezan je i potpis vlasnika;
* ``download`` – preuzima ZIP za ovu platformu (napredak, prekid), proverava veličinu i SHA-256.

Dalje je sve kao nadogradnja iz ZIP-a (``update.inspect_zip`` / ``stage`` / ``start_finish``).
Na GitHub se ne šalje ništa osim zahteva za ove fajlove (GitHub vidi IP adresu računara).
"""

from __future__ import annotations

import json
import logging
import os
import ssl
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from reklamacije import __version__
from reklamacije.infrastructure import release
from reklamacije.infrastructure.update import UpdateError, _version_tuple

log = logging.getLogger("reklamacije.update")

REPO = "cuparac/Dnevnik-reklamacija"
API_LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
TIMEOUT = 20.0
MAX_API = 1024 * 1024
CHUNK = 256 * 1024
# Nalog kojim CI (GITHUB_TOKEN) pravi izdanje; korisnik ne može da registruje ime sa „[bot]“.
CI_AUTHOR = ("github-actions[bot]", 41898282)
OFFLINE = "Nema veze sa serverom izdanja (proverite internet vezu i pokušajte ponovo)."


class Response(Protocol):
    status: int

    def read(self, n: int = -1, /) -> bytes: ...
    def close(self) -> None: ...


Opener = Callable[[str], Response]


class UpdateCancelled(UpdateError):
    pass


@dataclass(frozen=True)
class Offer:
    version: str
    tag: str
    notes: str
    published: str
    file: release.ReleaseFile
    url: str


def _context() -> ssl.SSLContext:
    try:
        import truststore
    except ImportError:  # server u Docker-u (ADR-037): sertifikati sistema slike (ca-certificates)
        return ssl.create_default_context()
    return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)


def https_open(url: str) -> Response:
    if not url.startswith("https://"):
        raise UpdateError("Adresa izdanja nije https.")
    req = urllib.request.Request(url, headers={"User-Agent": f"DnevnikReklamacija/{__version__}",
                                               "Accept": "application/vnd.github+json"
                                               if "api.github.com" in url else "application/octet-stream"})
    return urllib.request.urlopen(req, timeout=TIMEOUT, context=_context())  # noqa: S310 – samo https


def _get(opener: Opener, url: str, limit: int) -> bytes:
    try:
        resp = opener(url)
        try:
            data = resp.read(limit + 1)
        finally:
            resp.close()
    except urllib.error.HTTPError:
        raise
    except (OSError, ssl.SSLError) as exc:
        raise UpdateError(OFFLINE) from exc
    if len(data) > limit:
        raise UpdateError("Odgovor servera izdanja je prevelik.")
    return data


def _repo(api_url: str) -> str:
    """„vlasnik/repo“ iz adrese API-ja (…/repos/vlasnik/repo/releases/latest)."""
    return api_url.split("/repos/", 1)[-1].split("/releases", 1)[0]


def check(current_version: str, target: str, *, opener: Opener = https_open, api_url: str = API_LATEST,
          keys: tuple[str, ...] | None = None, server: bool = False) -> Offer | None:
    """Ponuda novije verzije za ovu platformu ili None (nema novijeg izdanja).

    ``server`` – paket servera (ADR-037: ``Linux`` ili ``Windows-x64``) umesto programa za računar."""
    try:
        raw = _get(opener, api_url, MAX_API)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:  # još nema nijednog objavljenog izdanja
            return None
        raise UpdateError(f"Server izdanja je odgovorio greškom ({exc.code}). Pokušajte kasnije.") from exc
    keys = release.RELEASE_KEYS if keys is None else keys
    try:
        rel: dict[str, Any] = json.loads(raw.decode("utf-8"))
        assets = {str(a["name"]): (str(a["browser_download_url"]), int(a["size"])) for a in rel["assets"]}
        tag = str(rel["tag_name"])
        author = rel.get("author") or {}
        made_by = (str(author.get("login", "")), int(author.get("id", 0)))
    except (ValueError, KeyError, TypeError, UnicodeDecodeError, AttributeError):
        raise UpdateError("Odgovor servera izdanja nije ispravan.") from None
    if made_by != CI_AUTHOR:
        raise UpdateError(f"Izdanje {tag} nije napravio postupak izdanja programa (GitHub CI) – ne "
                          "nadograđujte; javite vlasniku programa.")
    own = f"https://github.com/{_repo(api_url)}/releases/download/{tag}/"
    if any(not url.lower().startswith(own.lower()) for url, _size in assets.values()):
        raise UpdateError(f"Izdanje {tag} sadrži fajlove sa druge adrese – ne nadograđujte.")
    if release.MANIFEST_NAME not in assets:
        raise UpdateError(f"Izdanje {tag} nema opis paketa – ne može se instalirati preko interneta.")
    if keys and release.SIGNATURE_NAME not in assets:
        raise UpdateError(f"Izdanje {tag} nije potpisano – ne može se instalirati preko interneta.")
    try:
        manifest_bytes = _get(opener, assets[release.MANIFEST_NAME][0], release.MAX_MANIFEST)
        signature = _get(opener, assets[release.SIGNATURE_NAME][0], 1024) if keys else b""
    except urllib.error.HTTPError as exc:
        raise UpdateError(f"Izdanje {tag} nije moguće preuzeti ({exc.code}).") from exc
    m = release.verify_manifest(manifest_bytes, signature, keys) if keys else release.parse_manifest(manifest_bytes)
    if m.tag != tag:
        raise UpdateError("Opis paketa ne odgovara izdanju na GitHub-u – ne nadograđujte.")
    if _version_tuple(m.version) <= _version_tuple(current_version):
        return None
    pf = (m.server_packages if server else m.packages).get(target)
    if pf is None:
        what = "paket servera" if server else "paket"
        raise UpdateError(f"Izdanje {m.tag} nema {what} za ovu platformu ({target}).")
    asset = assets.get(pf.name)
    if asset is None or asset[1] != pf.size:
        raise UpdateError(f"Paket {pf.name} u izdanju {m.tag} ne odgovara opisu paketa – ne nadograđujte.")
    notes = str(rel.get("body") or "").strip()[:2000]
    return Offer(m.version, m.tag, notes, str(rel.get("published_at") or "")[:10], pf, asset[0])


def download(offer: Offer, folder: Path, progress: Callable[[int, int], bool] | None = None,
             opener: Opener = https_open) -> Path:
    """Preuzima ZIP u ``folder``; ``progress(preuzeto, ukupno)`` vraća False za prekid.

    Fajl dobija pravo ime tek kada se veličina i SHA-256 poklope sa opisom paketa."""
    import hashlib

    folder.mkdir(parents=True, exist_ok=True)
    final = folder / offer.file.name
    tmp = final.with_name(final.name + ".preuzimanje")
    h = hashlib.sha256()
    done = 0
    try:
        try:
            resp = opener(offer.url)
        except (OSError, ssl.SSLError) as exc:
            raise UpdateError(OFFLINE) from exc
        try:
            with tmp.open("wb") as out:
                while True:
                    try:
                        block = resp.read(CHUNK)
                    except (OSError, ssl.SSLError) as exc:
                        raise UpdateError("Preuzimanje je prekinuto (veza). Pokušajte ponovo.") from exc
                    if not block:
                        break
                    done += len(block)
                    if done > offer.file.size:
                        raise UpdateError("Preuzeti paket je veći od opisanog u izdanju – ne nadograđujte.")
                    h.update(block)
                    out.write(block)
                    if progress is not None and not progress(done, offer.file.size):
                        raise UpdateCancelled("Preuzimanje je prekinuto.")
        finally:
            resp.close()
        if done != offer.file.size or h.hexdigest() != offer.file.sha256:
            raise UpdateError("Preuzeti paket se ne poklapa sa opisom paketa u izdanju (oštećen ili "
                              "izmenjen) – ne nadograđujte. Pokušajte ponovo kasnije.")
        os.replace(tmp, final)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    log.info("Preuzeto izdanje %s (%d bajtova)", offer.tag, done)
    return final
