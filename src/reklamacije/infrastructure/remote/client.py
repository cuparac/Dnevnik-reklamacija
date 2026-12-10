"""Servisi na serveru, za program isti kao lokalni (ADR-028, 7.3).

``RemoteService`` ima iste metode kao lokalni servis; poziv se šalje na
``POST /api/v1/servis/<servis>/<metoda>``, a greška servera se podiže kao ista vrsta greške
(``ValidationError``, ``ConflictError`` …) sa porukom servera. ``ctx`` se ne šalje – identitet i prava
server određuje iz tokena prijave (``token_for(ctx)``). Prenos (HTTP) je zaseban ``Transport``
(u testovima FastAPI TestClient, u programu urllib – podfaza 7.4).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Protocol

from reklamacije.core import errors
from reklamacije.infrastructure.remote import codec
from reklamacije.infrastructure.remote.services import methods


class Transport(Protocol):
    def __call__(self, path: str, body: dict[str, Any], token: str) -> tuple[int, dict[str, Any]]: ...


def _error_types() -> dict[str, type[errors.DomainError]]:
    from reklamacije.core.services.complaints import ComplaintSaveError

    found: dict[str, type[errors.DomainError]] = {"ComplaintSaveError": ComplaintSaveError}
    for obj in vars(errors).values():
        if isinstance(obj, type) and issubclass(obj, errors.DomainError):
            found[obj.__name__] = obj
    return found


def raise_for(status: int, payload: dict[str, Any]) -> None:
    message = str(payload.get("greska") or "Server nije prihvatio zahtev.")
    cls = _error_types().get(str(payload.get("vrsta")), errors.DomainError if status < 500 else RuntimeError)
    if status == 401 and not issubclass(cls, errors.AuthenticationError):
        cls = errors.AuthenticationError  # npr. opoziv računara → DeviceRevoked (podvrsta)
    raise cls(message)


class RemoteService:
    def __init__(self, name: str, transport: Transport, token_for: Callable[[Any], str],
                 default_token: Callable[[], str] | None = None) -> None:
        self._name, self._transport, self._token_for = name, transport, token_for
        self._default_token = default_token

    def __getattr__(self, method: str) -> Callable[..., Any]:
        key = (self._name, method)
        if key not in methods():
            raise AttributeError(f"Radnja {self._name}.{method} nije dostupna preko servera.")
        takes_ctx = methods()[key]

        def call(*args: Any, **kwargs: Any) -> Any:
            if takes_ctx:
                ctx, *rest = args
                token = self._token_for(ctx)
            else:
                rest = list(args)
                if self._default_token is None:
                    raise RuntimeError("Nema prijave na server.")
                token = self._default_token()
            body = {"args": codec.encode(rest), "kwargs": codec.encode(kwargs)}
            status, payload = self._transport(f"/api/v1/servis/{self._name}/{method}", body, token)
            if status != 200:
                raise_for(status, payload)
            return codec.decode(payload["rezultat"], allow_orm=True)

        return call
