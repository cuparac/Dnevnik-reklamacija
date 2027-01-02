"""Veza programa sa serverom: registracija računara, prijava, servisi, izmene za lokalnu kopiju."""

from __future__ import annotations

import hashlib
import platform
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from reklamacije.core.devices import DeviceKind
from reklamacije.core.errors import AuthenticationError, DomainError, SessionExpired, ValidationError
from reklamacije.core.security.permissions import AuthContext
from reklamacije.infrastructure.remote import codec
from reklamacije.infrastructure.remote.client import RemoteService, raise_for
from reklamacije.infrastructure.remote.http import ConnectionLost, HttpTransport
from reklamacije.infrastructure.remote.info import ServerInfo
from reklamacije.infrastructure.remote.info import parse as parse_info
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
    user_id: uuid.UUID | None = None
    name: str = ""  # naziv koji je server upisao; stariji server ga ne javlja


MIGRATION_TIMEOUT = 60 * 60.0  # uvoz velike firme na serveru (sa prilozima) može da traje


class ServerConnection:
    def __init__(self, transport: HttpTransport) -> None:
        self.transport = transport
        self.token: str | None = None
        self.seller = ""
        self.seller_sent = True  # prodavac izabran bez veze javlja se serveru kad se veza vrati (ADR-045)
        self.services = {name: RemoteService(name, transport, self._token_for, self._current_token)
                         for name in SERVICES}

    # ---------------------------------------------------------------- osnovno
    def _current_token(self) -> str:
        if self.token is None:
            raise SessionExpired("Niste prijavljeni na server.")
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
        return Registered(uuid.UUID(r["uredjaj_id"]), r["token_uredjaja"], uuid.UUID(r["firma_id"]),
                          name=str(r.get("naziv") or ""))

    def accept_invite(self, code: str, username: str, display_name: str, password: str, name: str) -> Registered:
        """Prvi administrator firme: poziv vlasnika platforme + ovaj računar kao prvi računar firme."""
        r = self._call("POST", "/pozivi/prihvati", {"kod": code, "korisnicko_ime": username, "ime": display_name,
                                                    "lozinka": password, "uredjaj": device_info(name)}, auth=False)
        return Registered(uuid.UUID(r["uredjaj_id"]), r["token_uredjaja"], uuid.UUID(r["firma_id"]))

    def create_device_code(self) -> str:
        return self._call("POST", "/uredjaji/kod")["kod"]

    def create_phone_code(self, kind: DeviceKind) -> tuple[str, str]:
        """Kod za telefon i adresa stranice za telefon (prazno – server je ne zna)."""
        r = self._call("POST", "/uredjaji/kod", {"vrsta": kind.value})
        return r["kod"], str(r.get("adresa") or "")

    def assign_store_device(self, store_id: uuid.UUID, device_id: uuid.UUID | None,
                            next_number: int | None = None) -> None:
        """Računar koji unosi nove reklamacije prodavnice, i bez veze (ADR-045)."""
        self._call("POST", f"/prodavnice/{store_id}/racunar",
                   {"uredjaj_id": str(device_id) if device_id else None, "sledeci_broj": next_number})

    def clear_trial_data(self, word: str, password: str) -> tuple[int, str]:
        """Briše sve reklamacije firme na serveru (ADR-058); vraća broj obrisanih i ime rezervne kopije."""
        r = self._call("POST", "/firma/reset-probe", {"potvrda": word, "lozinka": password}, timeout=MIGRATION_TIMEOUT)
        return int(r["obrisano"]), str(r["kopija"])

    def devices(self) -> list[dict[str, Any]]:
        return self._call("GET", "/uredjaji")

    def revoke_device(self, device_id: uuid.UUID) -> None:
        self._call("POST", f"/uredjaji/{device_id}/opoziv")

    def migrate(self, export: Path, code: str, username: str, password: str, name: str,
                progress: Callable[[int, int], None] | None = None) -> Registered:
        """Prelazak firme na server (7.5): izvoz firme ide u delovima, server ga uvozi odjednom.

        Posle prekida veze slanje se ponavlja od dela koji server nije primio; kod se troši tek kad
        server uveze podatke."""
        size = export.stat().st_size
        digest = hashlib.sha256()
        with export.open("rb") as f:
            for block in iter(lambda: f.read(1024 * 1024), b""):
                digest.update(block)
        r = self._call("POST", "/prelazak/pocetak", {"kod": code, "velicina": size, "sha256": digest.hexdigest()},
                       auth=False)
        upload_id, secret, part = str(r["id"]), str(r["tajna"]), int(r["deo"])
        sent = 0
        with export.open("rb") as f:
            while sent < size:
                f.seek(sent)
                chunk = f.read(part)
                status, payload = self.transport.request("PUT", f"{API}/prelazak/{upload_id}/deo?od={sent}",
                                                         token=secret, raw=chunk, timeout=300)
                if status != 200:
                    raise_for(status, payload if isinstance(payload, dict) else {})
                sent = int(payload["primljeno"]) if isinstance(payload, dict) else sent + len(chunk)
                if progress is not None:
                    progress(sent, size)
        status, payload = self.transport.request(
            "POST", f"{API}/prelazak/{upload_id}/kraj",
            {"korisnicko_ime": username, "lozinka": password, "uredjaj": device_info(name)},
            token=secret, timeout=MIGRATION_TIMEOUT)
        if status != 200 or not isinstance(payload, dict):
            raise_for(status, payload if isinstance(payload, dict) else {})
        assert isinstance(payload, dict)
        return Registered(uuid.UUID(payload["uredjaj_id"]), payload["token_uredjaja"], uuid.UUID(payload["firma_id"]),
                          uuid.UUID(payload["korisnik_id"]) if payload.get("korisnik_id") else None)

    # ---------------------------------------------------------------- video snimci (ADR-061)
    def _patiently(self, fn: Callable[[], Any], step: Callable[[], None]) -> Any:
        """Kratak prekid veze ne prekida slanje i preuzimanje snimka: pokušava se ponovo oko pola minuta."""
        for wait in (1, 3, 5, 10, 15, None):
            step()  # „Odustani“ prekida i čekanje
            try:
                return fn()
            except ConnectionLost:
                if wait is None:
                    raise
                time.sleep(wait)

    def send_video(self, complaint_id: uuid.UUID, path: Path, progress: Callable[[int, int], None]) -> None:
        """Snimak ide u delovima. ``progress`` može da podigne izuzetak – slanje se tada otkazuje i na serveru."""
        size = path.stat().st_size
        begin = {"naziv": path.name[-255:], "velicina": size}
        r = self._call("POST", f"/reklamacije/{complaint_id}/snimak", begin)
        base, part, sent = f"/snimci/{r['id']}", int(r["deo"]), int(r["primljeno"])

        def send(chunk: bytes) -> int:
            status, payload = self.transport.request("POST", f"{API}{base}/deo?od={sent}", token=self._current_token(),
                                                     raw=chunk, timeout=300)
            if status != 200 or not isinstance(payload, dict):
                raise_for(status, payload if isinstance(payload, dict) else {})
            return int(payload["primljeno"])  # type: ignore[call-overload]

        try:
            with path.open("rb") as f:
                while sent < size:
                    f.seek(sent)
                    chunk = f.read(part)
                    if not chunk:
                        raise ValidationError("Fajl je promenjen tokom slanja. Pokušajte ponovo.")
                    sent = self._patiently(lambda chunk=chunk: send(chunk), lambda: progress(sent, size))
            self._patiently(lambda: self._call("POST", f"{base}/kraj"), lambda: progress(size, size))
        except ConnectionLost:  # ostaje na serveru: isti fajl se kasnije nastavlja
            raise
        except BaseException:
            try:
                self._call("POST", f"{base}/odustani")
            except (ConnectionLost, DomainError, RuntimeError):
                pass  # server nedovršeno slanje sam briše
            raise

    def fetch_video(self, document_id: uuid.UUID, size: int, target: Path,
                    progress: Callable[[int, int], None]) -> None:
        """Snimak se upisuje u ``target`` deo po deo; nedovršen fajl se briše."""
        def get(got: int) -> bytes:
            status, payload = self.transport.download(f"{API}/prilozi/{document_id}/deo?od={got}", self._current_token(), 300)
            if status != 200 or not isinstance(payload, bytes) or not payload:
                raise_for(status, payload if isinstance(payload, dict) else {})
            assert isinstance(payload, bytes)
            return payload

        got = 0
        try:
            with target.open("wb") as f:
                while got < size:
                    f.write(chunk := self._patiently(lambda: get(got), lambda: progress(got, size)))
                    got += len(chunk)
        except BaseException:
            target.unlink(missing_ok=True)
            raise

    def pending_videos(self, complaint_id: uuid.UUID) -> list[dict[str, Any]]:
        return self._call("GET", f"/reklamacije/{complaint_id}/snimci")

    # ---------------------------------------------------------------- prijava
    def login(self, username: str, password: str, device_token: str) -> AuthContext:
        r = self._call("POST", "/prijava", {"korisnicko_ime": username, "lozinka": password,
                                            "token_uredjaja": device_token}, auth=False)
        self.token = r["token"]
        if self.seller:  # nova prijava (npr. posle isteka) – isti prodavac radi dalje
            try:
                self._call("POST", "/prodavac", {"ime": self.seller})
            except ValidationError:  # administrator ga je u međuvremenu uklonio – prodavac se bira ponovo
                self.seller = ""
            self.seller_sent = True
        return self.context()

    def choose_seller(self, name: str) -> AuthContext:
        """Nalog prodavnice (ADR-038): prodavac koji radi; vraća prava sa izabranim prodavcem."""
        self._call("POST", "/prodavac", {"ime": name})
        self.seller, self.seller_sent = name, True
        return self.context()

    def choose_seller_offline(self, name: str) -> None:
        self.seller, self.seller_sent = name, False

    def context(self) -> AuthContext:
        ctx = codec.decode(self._call("GET", "/ja/kontekst")["kontekst"], allow_orm=True)
        if not isinstance(ctx, AuthContext):
            raise AuthenticationError("Server je poslao neispravan odgovor.")
        return ctx

    def server_info(self) -> ServerInfo:
        """Šta server ume (ADR-040); stariji server nema ovu adresu."""
        status, payload = self.transport.request("GET", API + "/mogucnosti", None, self._current_token())
        if status == 404:
            return ServerInfo()
        if status != 200:
            raise_for(status, payload if isinstance(payload, dict) else {})
        return parse_info(payload)

    def logout(self) -> None:
        if self.token is not None:
            try:
                self._call("POST", "/odjava", timeout=5.0)
            finally:
                self.token = None

    # ---------------------------------------------------------------- lokalna kopija
    def changes(self, since: int, limit: int = 500) -> dict[str, Any]:
        return self._call("GET", f"/sinhronizacija?od={int(since)}&najvise={int(limit)}")
