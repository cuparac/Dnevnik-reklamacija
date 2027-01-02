"""Podešavanje rada sa serverom na ovom računaru (ADR-028, 7.4).

``Config/server.json``: adresa servera (i rezervne adrese – ADR-035), ID ovog računara na serveru i
firma – bez tajnih podataka.
Token računara (dobijen pri registraciji) čuva se u sistemskom skladištu ključeva (Keychain/DPAPI),
kao i ključ baze. Lokalne kopije podataka su u ``ServerKopija/<korisnik>/`` – posebno od baze
lokalnog režima, koja se nikad ne dira.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path

from reklamacije.core.errors import ValidationError
from reklamacije.infrastructure.paths import AppPaths, DataLocationError
from reklamacije.infrastructure.remote.http import HttpTransport
from reklamacije.infrastructure.security.keystore import KeyStore

CONFIG_FILE = "server.json"
REPLICA_DIR = "ServerKopija"


@dataclass
class ServerConfig:
    url: str
    device_id: uuid.UUID
    tenant_id: uuid.UUID
    device_name: str = ""
    users: dict[str, str] = field(default_factory=dict)  # korisničko ime → ID (lokalna kopija za pregled)
    ca_pem: str | None = None  # sertifikat firme čiji je otisak potvrđen pri povezivanju (ADR-030)
    alternates: list[str] = field(default_factory=list)  # rezervne adrese istog servera (ADR-035)
    last_url: str | None = None  # adresa koja je poslednja radila

    def transport(self, on_switch: Callable[[str], None] | None = None) -> HttpTransport:
        """``url`` je glavna adresa (za nju je vezan token računara); ``on_switch`` – druga adresa je proradila."""
        return HttpTransport(self.url, ca_pem=self.ca_pem, alternates=self.alternates, current=self.last_url,
                             on_switch=on_switch)

    @property
    def token_key(self) -> str:
        return "server-uredjaj-" + hashlib.sha256(f"{self.url}|{self.device_id}".encode()).hexdigest()[:16]

    def device_token(self, keystore: KeyStore) -> str | None:
        raw = keystore.get(self.token_key)
        return raw.decode("ascii") if raw else None

    def replica_paths(self, paths: AppPaths, user_id: uuid.UUID) -> AppPaths:
        return AppPaths(paths.root / REPLICA_DIR / user_id.hex)


def parse_alternates(primary: str, text: str, port: str = "8443") -> list[str]:
    """Rezervne adrese iz polja (jedna po redu; port iz posebnog polja ako ga adresa nema): ispravan
    oblik, bez ponavljanja i bez glavne adrese."""
    from reklamacije.infrastructure.remote.http import normalize_url, server_urls

    main = normalize_url(primary)
    return [u for u in server_urls(text, port) if u != main]


def alternates_text(cfg: ServerConfig, port: str) -> str:
    """Rezervne adrese za prikaz u polju: bez ``https://``, a port samo ako se razlikuje od polja za port."""
    from reklamacije.infrastructure.remote.http import split_url

    lines = []
    for u in cfg.alternates:
        host, p = split_url(u)
        lines.append(host if p == port else f"{host}:{p or 443}")
    return "\n".join(lines)


def change_addresses(paths: AppPaths, keystore: KeyStore, cfg: ServerConfig, url: str, alternates: list[str]) -> None:
    """Nova glavna adresa istog servera (ADR-060). Token računara je vezan za glavnu adresu, pa se prebacuje pod nov
    ključ; stari se briše tek kada je novo podešavanje sačuvano. Dotadašnja glavna adresa ostaje kao rezervna."""
    old_url, old_key = cfg.url, cfg.token_key
    if url == old_url:
        token = None
    else:
        token = cfg.device_token(keystore)
        if token is None:
            raise ValidationError("Token ovog računara nije pronađen, pa adresa ne može da se promeni. Povežite računar "
                                  "ponovo, novim kodom.")
        alternates = [*alternates, *([] if old_url in alternates else [old_url])]
    changed = replace(cfg, url=url, alternates=[u for u in alternates if u != url])
    if changed.last_url not in (url, *changed.alternates) or token is not None:
        changed.last_url = None
    save(paths, changed, keystore, token)
    if token is not None:
        keystore.delete(old_key)
    cfg.url, cfg.alternates, cfg.last_url = changed.url, changed.alternates, changed.last_url


def forget_device(paths: AppPaths, keystore: KeyStore, cfg: ServerConfig | None = None) -> None:
    """Računar je opozvan na serveru (7.5): brišu se lokalne kopije (i njihovi ključevi), token računara
    i podešavanje servera. Baza lokalnog režima se ne dira. Kopije moraju biti zatvorene."""
    from reklamacije.infrastructure.database.datastore import DataStore

    folder = paths.root / REPLICA_DIR
    if folder.is_dir():
        for sub in folder.iterdir():
            if sub.is_dir():
                keystore.delete(DataStore(AppPaths(sub), keystore).key_name)
        shutil.rmtree(folder, ignore_errors=True)
    if cfg is not None:
        keystore.delete(cfg.token_key)
    config_file(paths).unlink(missing_ok=True)


def config_file(paths: AppPaths) -> Path:
    return paths.config / CONFIG_FILE


def load(paths: AppPaths) -> ServerConfig | None:
    f = config_file(paths)
    if not f.exists():
        return None
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
        return ServerConfig(url=d["adresa"], device_id=uuid.UUID(d["uredjaj_id"]), tenant_id=uuid.UUID(d["firma_id"]),
                            device_name=d.get("naziv_racunara", ""), users=dict(d.get("korisnici", {})),
                            ca_pem=d.get("sertifikat_firme"), alternates=list(d.get("rezervne_adrese", [])),
                            last_url=d.get("poslednja_adresa"))
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise DataLocationError(
            f"Podešavanje veze sa serverom na ovom računaru je oštećeno (fajl {f}). Pozovite administratora: fajl treba "
            "preimenovati, pa računar ponovo povezati sa serverom novim kodom. Ako se na njemu unose reklamacije za prodavnicu, "
            "zatim ga izaberite u Organizacija → Računar za unos. Ne brišite ostale podatke programa – "
            "reklamacije koje još nisu poslate ostaju sačuvane na ovom računaru.") from exc


def save(paths: AppPaths, cfg: ServerConfig, keystore: KeyStore | None = None,
         device_token: str | None = None) -> None:
    if device_token is not None:
        assert keystore is not None
        keystore.put(cfg.token_key, device_token.encode("ascii"))
    f = config_file(paths)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    text = json.dumps({"adresa": cfg.url, "uredjaj_id": str(cfg.device_id), "firma_id": str(cfg.tenant_id),
                       "naziv_racunara": cfg.device_name, "korisnici": cfg.users,
                       "sertifikat_firme": cfg.ca_pem, "rezervne_adrese": cfg.alternates,
                       "poslednja_adresa": cfg.last_url},
                      ensure_ascii=False, indent=2)
    with tmp.open("w", encoding="utf-8") as out:
        out.write(text)
        out.flush()
        os.fsync(out.fileno())  # pre zamene: nestanak struje ne sme da ostavi prazan fajl (ADR-088)
    tmp.replace(f)
