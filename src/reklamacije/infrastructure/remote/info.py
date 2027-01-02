"""Šta server ume: verzija, radnje i liste za izbor (ADR-040).

Program to čita pri prijavi i pri svakoj sinhronizaciji, i čuva u lokalnoj kopiji za rad bez veze.
Server pre ADR-040 ovo ne javlja: ``actions`` je tada ``None`` (nepoznato), a vrste robe su prvobitne.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from reklamacije import __revision__, __version__
from reklamacije.core.complaints import lists


HOLIDAYS_REVISION = 21
VIDEO_REVISION = 23
VERSION_REVISION = 34
KEEPS_CATEGORY_REVISION = 36
SERVER_REVISION = 37  # poslednja izmena koja traži i nadogradnju servera – povećati uz svaku takvu


@dataclass(frozen=True)
class ServerInfo:
    version: str = ""
    revision: int = 0
    actions: frozenset[str] | None = None
    lists: lists.Lists = lists.OLD_SERVER
    trial_reset: bool = False  # može li administrator da obriše probne reklamacije (ADR-058)
    free_space: int | None = None  # slobodno na disku servera; javlja se samo administratoru (ADR-061)

    backup_warning: str = ""  # kopija kasni ili nije ispravna, ili ističe sertifikat; samo administratoru (ADR-068, ADR-070)

    def supports(self, service: str, method: str) -> bool:
        return self.actions is None or f"{service}.{method}" in self.actions

    @property
    def catalog_by_entity(self) -> bool:
        """Artikli i partneri su po pravnom licu (ADR-042); stariji server ima jedan zajednički šifarnik."""
        return self.actions is not None and "catalog.assign_to_entity" in self.actions

    @property
    def newer_program(self) -> bool:
        """Server je iz novijeg izdanja – postoji i noviji program za računare."""
        from reklamacije.infrastructure.update import _version_tuple

        if not self.version:
            return False
        return (_version_tuple(self.version), self.revision) > (_version_tuple(__version__), __revision__)


    @property
    def state_holidays(self) -> bool:
        """Server sam upisuje zakonske praznike (ADR-058)."""
        return self.revision >= HOLIDAYS_REVISION

    @property
    def videos(self) -> bool:
        """Server prima snimke u delovima i smanjuje ih (ADR-061)."""
        return self.revision >= VIDEO_REVISION

    @property
    def checks_version(self) -> bool:
        """Izjašnjenje, produženje, rešavanje i pregled primaju verziju reklamacije (ADR-070)."""
        return self.revision >= VERSION_REVISION

    @property
    def keeps_category(self) -> bool:
        """Uvoz artikla bez vrste robe ne menja postojeću vrstu (ADR-072); stariji server odbija praznu vrstu."""
        return self.revision >= KEEPS_CATEGORY_REVISION

    @property
    def older_server(self) -> bool:
        return self.actions is not None and self.revision < SERVER_REVISION


def payload() -> dict[str, Any]:
    """Odgovor servera (``GET /api/v1/mogucnosti``)."""
    from reklamacije.infrastructure.remote.services import methods

    return {"verzija": __version__, "revizija": __revision__, "liste": lists.to_json(lists.BUILTIN),
            "radnje": sorted(f"{s}.{m}" for s, m in methods())}


def parse(data: Any) -> ServerInfo:
    if not isinstance(data, dict):
        return ServerInfo()
    actions, revision, free = data.get("radnje"), data.get("revizija"), data.get("slobodno_na_disku")
    return ServerInfo(version=str(data.get("verzija") or "")[:40],
                      revision=revision if isinstance(revision, int) else 0,
                      actions=frozenset(map(str, actions)) if isinstance(actions, list) else None,
                      lists=lists.from_json(data.get("liste")), trial_reset=data.get("reset_probe") is True,
                      free_space=free if isinstance(free, int) else None,
                      backup_warning=str(data.get("upozorenje_kopije") or "")[:300])
