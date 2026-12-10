"""Veza programa sa serverom: registracija računara, prijava, servisi, izmene za lokalnu kopiju."""

from __future__ import annotations

import platform
import uuid
from dataclasses import dataclass
from typing import Any

from reklamacije.core.errors import AuthenticationError
from reklamacije.core.security.permissions import AuthContext
from reklamacije.infrastructure.remote import codec
from reklamacije.infrastructure.remote.client import RemoteService, raise_for
from reklamacije.infrastructure.remote.http import HttpTransport
from reklamacije.infrastructure.remote.services import SERVICES

API = "/api/v1"


def device_info(name: str) -> dict[str, str]:
    from importlib.metadata import PackageNotFoundError, version

    try:
        app_version = version("dnevnik-reklamacija")
    except PackageNotFoundError:
        app_version = "razvoj"
    return {"naziv": name.strip()[:200] or platform.node()[:200] or "Računar",
            "os": f"{platform.system()} {platform.release()} {platform.machine()}"[:100],
            "verzija": app_version[:40]}


@dataclass(frozen=True)
class Registered:
    device_id: uuid.UUID
    device_token: str
    tenant_id: uuid.UUID


class ServerConnection:
    def __init__(self, transport: HttpTransport) -> None:
        self.transport = transport
        self.token: str | None = None
        self.services = {name: RemoteService(name, transport, self._token_for, self._current_token)
                         for name in SERVICES}

    # ---------------------------------------------------------------- osnovno
    def _current_token(self) -> str:
        if self.token is None:
            raise AuthenticationError("Niste prijavljeni na server.")
        return self.token

    def _token_for(self, _ctx: object) -> str:
        return self._current_token()

    def _call(self, method: str, path: str, body: dict[str, Any] | None = None, *, auth: bool = True,
              timeout: float | None = None) -> Any:
        status, payload = self.transport.request(method, API + path, body,
                                                 self._current_token() if auth else None, timeout=timeout)
        if status != 200:
            raise_for(status, payload if isinstance(payload, dict) else {})
        return payload

    def health(self, timeout: float = 5.0) -> dict[str, Any]:
        return self._call("GET", "/zdravlje", auth=False, timeout=timeout)

    # ---------------------------------------------------------------- računar
    def register_device(self, code: str, name: str) -> Registered:
        r = self._call("POST", "/uredjaji/registracija", {"kod": code, "uredjaj": device_info(name)}, auth=False)
        return Registered(uuid.UUID(r["uredjaj_id"]), r["token_uredjaja"], uuid.UUID(r["firma_id"]))

    def accept_invite(self, code: str, username: str, display_name: str, password: str, name: str) -> Registered:
        """Prvi administrator firme: poziv vlasnika platforme + ovaj računar kao prvi računar firme."""
        r = self._call("POST", "/pozivi/prihvati", {"kod": code, "korisnicko_ime": username, "ime": display_name,
                                                    "lozinka": password, "uredjaj": device_info(name)}, auth=False)
        return Registered(uuid.UUID(r["uredjaj_id"]), r["token_uredjaja"], uuid.UUID(r["firma_id"]))

    def create_device_code(self) -> str:
        return self._call("POST", "/uredjaji/kod")["kod"]

    def devices(self) -> list[dict[str, Any]]:
        return self._call("GET", "/uredjaji")

    def revoke_device(self, device_id: uuid.UUID) -> None:
        self._call("POST", f"/uredjaji/{device_id}/opoziv")

    # ---------------------------------------------------------------- prijava
    def login(self, username: str, password: str, device_token: str) -> AuthContext:
        r = self._call("POST", "/prijava", {"korisnicko_ime": username, "lozinka": password,
                                            "token_uredjaja": device_token}, auth=False)
        self.token = r["token"]
        return self.context()

    def context(self) -> AuthContext:
        ctx = codec.decode(self._call("GET", "/ja/kontekst")["kontekst"], allow_orm=True)
        if not isinstance(ctx, AuthContext):
            raise AuthenticationError("Server je poslao neispravan odgovor.")
        return ctx

    def logout(self) -> None:
        if self.token is not None:
            try:
                self._call("POST", "/odjava", timeout=5.0)
            finally:
                self.token = None

    # ---------------------------------------------------------------- lokalna kopija
    def changes(self, since: int, limit: int = 500) -> dict[str, Any]:
        return self._call("GET", f"/sinhronizacija?od={int(since)}&najvise={int(limit)}")
