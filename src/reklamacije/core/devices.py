"""Vrste uređaja firme na serveru (ADR-050): računar sa programom, veb (pregledač, na telefonu ili računaru)
i mobilna aplikacija."""

from __future__ import annotations

from enum import StrEnum


class DeviceKind(StrEnum):
    RACUNAR = "racunar"
    VEB = "veb"
    APLIKACIJA = "aplikacija"

    @property
    def is_web(self) -> bool:
        """Radi preko veb pristupa (ADR-048), a ne kroz program na računaru."""
        return self is not DeviceKind.RACUNAR


PREFIX = {DeviceKind.RACUNAR: "Računar", DeviceKind.VEB: "Veb", DeviceKind.APLIKACIJA: "Mobilna aplikacija"}


def display_name(kind: DeviceKind, name: str) -> str:
    """Naziv koji program sam sastavlja: korisnik upiše „Prodavnica 1“, a piše „Veb – Prodavnica 1“."""
    return f"{PREFIX[kind]} – {name}"


def kind_of(value: object, os: str = "") -> DeviceKind:
    """Vrsta iz odgovora servera; server pre izmene 14 je ne šalje, pa se telefon prepoznaje po opisu sistema."""
    if value in list(DeviceKind):
        return DeviceKind(str(value))
    if os.endswith("(pregledač)"):
        return DeviceKind.VEB
    return DeviceKind.APLIKACIJA if os.endswith("(aplikacija)") else DeviceKind.RACUNAR


def unique_name(name: str, taken: set[str]) -> str:
    """Isti naziv u istoj grupi dobija broj: „Prodavnica 1“, „Prodavnica 1 (2)“…"""
    used = {t.casefold() for t in taken}
    out, n = name, 2
    while out.casefold() in used:
        out, n = f"{name[:190]} ({n})", n + 1
    return out
