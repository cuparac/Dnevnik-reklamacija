# pyright: reportMissingImports=false
"""IP adresa sa koje stiže zahtev (ADR-053). Iza pristupa sa telefona (Caddy) prava adresa je u zaglavlju
``X-Forwarded-For``; ono važi SAMO kada zahtev zaista stiže od Caddy-ja – inače bi svako mogao da upiše tuđu adresu."""

from __future__ import annotations

import ipaddress
import os
import socket
import time

from fastapi import Request

PROXY = "telefon"  # ime Caddy servisa u compose.yaml
_known: tuple[float, frozenset[str]] = (0.0, frozenset())


def _proxy_addresses() -> frozenset[str]:
    global _known
    if not os.environ.get("DNEVNIK_TELEFON_DOMEN", "").strip():
        return frozenset()
    if time.monotonic() - _known[0] > 30 or not _known[1]:
        try:
            _known = (time.monotonic(), frozenset(socket.gethostbyname_ex(PROXY)[2]))
        except OSError:
            _known = (time.monotonic(), frozenset())
    return _known[1]


def _valid(raw: str) -> str:
    try:
        ip = ipaddress.ip_address(raw.strip())
    except ValueError:
        return ""
    return str(getattr(ip, "ipv4_mapped", None) or ip)


def client_ip(request: Request) -> str:
    host = _valid(request.client.host) if request.client is not None else ""
    if host and host in _proxy_addresses():
        # poslednju adresu dopisuje sam Caddy; ranije u nizu mogao je da pošalje posetilac
        return _valid(request.headers.get("x-forwarded-for", "").split(",")[-1]) or host
    return host
