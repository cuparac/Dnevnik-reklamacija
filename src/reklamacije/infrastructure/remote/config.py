"""Podešavanje rada sa serverom na ovom računaru (ADR-028, 7.4).

``Config/server.json``: adresa servera, ID ovog računara na serveru i firma – bez tajnih podataka.
Token računara (dobijen pri registraciji) čuva se u sistemskom skladištu ključeva (Keychain/DPAPI),
kao i ključ baze. Lokalne kopije podataka su u ``ServerKopija/<korisnik>/`` – posebno od baze
lokalnog režima, koja se nikad ne dira.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from reklamacije.infrastructure.paths import AppPaths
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

    def transport(self) -> HttpTransport:
        return HttpTransport(self.url, ca_pem=self.ca_pem)

    @property
    def token_key(self) -> str:
        return "server-uredjaj-" + hashlib.sha256(f"{self.url}|{self.device_id}".encode()).hexdigest()[:16]

    def device_token(self, keystore: KeyStore) -> str | None:
        raw = keystore.get(self.token_key)
        return raw.decode("ascii") if raw else None

    def replica_paths(self, paths: AppPaths, user_id: uuid.UUID) -> AppPaths:
        return AppPaths(paths.root / REPLICA_DIR / user_id.hex)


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
    d = json.loads(f.read_text(encoding="utf-8"))
    return ServerConfig(url=d["adresa"], device_id=uuid.UUID(d["uredjaj_id"]), tenant_id=uuid.UUID(d["firma_id"]),
                        device_name=d.get("naziv_racunara", ""), users=dict(d.get("korisnici", {})),
                        ca_pem=d.get("sertifikat_firme"))


def save(paths: AppPaths, cfg: ServerConfig, keystore: KeyStore | None = None,
         device_token: str | None = None) -> None:
    if device_token is not None:
        assert keystore is not None
        keystore.put(cfg.token_key, device_token.encode("ascii"))
    f = config_file(paths)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps({"adresa": cfg.url, "uredjaj_id": str(cfg.device_id), "firma_id": str(cfg.tenant_id),
                               "naziv_racunara": cfg.device_name, "korisnici": cfg.users,
                               "sertifikat_firme": cfg.ca_pem},
                              ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(f)
