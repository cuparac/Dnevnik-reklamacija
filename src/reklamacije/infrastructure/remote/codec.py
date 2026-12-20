"""Prenos argumenata i rezultata servisa preko JSON-a (desktop ↔ server, ADR-028).

Vrednosti koje JSON nema dobijaju oznaku: ``{"$uuid": …}``, ``{"$dt": …}``, ``{"$date": …}``,
``{"$dec": …}``, ``{"$b64": …}``, ``{"$tuple": […]}``, ``{"$set": […]}``, ``{"$dict": [[k, v], …]}``, ``{"$enum": ime,
"v": vrednost}``, ``{"$dc": ime, "f": {…}, "x": {…}}`` (dataclass; „x“ – polja dodata kasnije) i ``{"$orm": ime, "f": {…}}`` (zapis iz baze –
samo kolone).

Bezbednost: klase se dekodiraju **samo iz spiska** poznatih klasa programa (modeli, dataclass i
enum klase iz ``reklamacije.core`` i modela baze). Server od programa ne prima zapise baze (``$orm``)
– samo ulazne podatke (dataclass, enum, osnovne vrednosti).

Starije verzije: program do izmene 6 odbija ceo odgovor ako u „f“ nađe polje koje ne poznaje, a „x“ ne čita. Zato novo
polje u postojećoj klasi mora imati ``metadata=ADDED`` i podrazumevanu vrednost (čuva test_codec_compat).
"""

from __future__ import annotations

import base64
import dataclasses
import enum
import importlib
import pkgutil
import uuid
from datetime import date, datetime, time
from decimal import Decimal
from functools import cache
from typing import Any

from sqlalchemy import inspect as sa_inspect
from sqlalchemy.orm import DeclarativeBase

from reklamacije.core.wire import ADDED_KEY


class CodecError(ValueError):
    pass


# Nikad od programa ka serveru: identitet i prava određuje server iz tokena prijave
_NEVER_FROM_CLIENT = ("AuthContext", "AppSession", "LoginResult", "Registration")


@cache
def registry() -> dict[str, type]:
    """Klase koje smeju da se prenose: ime → klasa."""
    import reklamacije.core as core
    from reklamacije.infrastructure.database import models

    found: dict[str, type] = {}
    modules = [models] + [importlib.import_module(m.name)
                          for m in pkgutil.walk_packages(core.__path__, "reklamacije.core.")]
    for mod in modules:
        for obj in vars(mod).values():
            if not isinstance(obj, type) or not obj.__module__.startswith("reklamacije."):
                continue
            if dataclasses.is_dataclass(obj) or issubclass(obj, enum.Enum) or _is_orm(obj):
                found.setdefault(_name(obj), obj)
    return found


def _name(cls: type) -> str:
    return f"{cls.__module__}.{cls.__qualname__}"


def _is_orm(cls: type) -> bool:
    return issubclass(cls, DeclarativeBase) and cls.__dict__.get("__tablename__") is not None


def encode(v: Any) -> Any:
    if v is None or isinstance(v, (bool, int, float, str)) and not isinstance(v, enum.Enum):
        return v
    if isinstance(v, enum.Enum):
        return {"$enum": _name(type(v)), "v": v.value}
    if isinstance(v, uuid.UUID):
        return {"$uuid": str(v)}
    if isinstance(v, datetime):
        return {"$dt": v.isoformat()}
    if isinstance(v, date):
        return {"$date": v.isoformat()}
    if isinstance(v, time):
        return {"$time": v.isoformat()}
    if isinstance(v, Decimal):
        return {"$dec": str(v)}
    if isinstance(v, (bytes, bytearray, memoryview)):
        return {"$b64": base64.b64encode(bytes(v)).decode("ascii")}
    if isinstance(v, tuple):
        return {"$tuple": [encode(x) for x in v]}
    if isinstance(v, list):
        return [encode(x) for x in v]
    if isinstance(v, (set, frozenset)):
        return {"$set": [encode(x) for x in v]}
    if isinstance(v, dict):
        if all(isinstance(k, str) and not k.startswith("$") for k in v):
            return {k: encode(x) for k, x in v.items()}
        return {"$dict": [[encode(k), encode(x)] for k, x in v.items()]}
    cls = type(v)
    if dataclasses.is_dataclass(v):
        known = {f.name: encode(getattr(v, f.name)) for f in dataclasses.fields(v) if not f.metadata.get(ADDED_KEY)}
        added = {f.name: encode(x) for f in dataclasses.fields(v)
                 if f.metadata.get(ADDED_KEY) and (x := getattr(v, f.name)) != f.default}
        return {"$dc": _name(cls), "f": known} | ({"x": added} if added else {})
    if _is_orm(cls):
        return {"$orm": _name(cls), "f": {a.key: encode(getattr(v, a.key)) for a in sa_inspect(cls).column_attrs}}
    raise CodecError(f"Vrednost tipa {cls.__name__} ne može da se prenese.")


def decode(v: Any, *, allow_orm: bool) -> Any:
    if isinstance(v, list):
        return [decode(x, allow_orm=allow_orm) for x in v]
    if not isinstance(v, dict):
        return v
    if "$uuid" in v:
        return uuid.UUID(v["$uuid"])
    if "$dt" in v:
        return datetime.fromisoformat(v["$dt"])
    if "$date" in v:
        return date.fromisoformat(v["$date"])
    if "$time" in v:
        return time.fromisoformat(v["$time"])
    if "$dec" in v:
        return Decimal(v["$dec"])
    if "$b64" in v:
        return base64.b64decode(v["$b64"])
    if "$tuple" in v:
        return tuple(decode(x, allow_orm=allow_orm) for x in v["$tuple"])
    if "$set" in v:
        return {decode(x, allow_orm=allow_orm) for x in v["$set"]}
    if "$dict" in v:
        return {decode(k, allow_orm=allow_orm): decode(x, allow_orm=allow_orm) for k, x in v["$dict"]}
    if "$enum" in v:
        cls = _cls(v["$enum"])
        if not issubclass(cls, enum.Enum):
            raise CodecError("Neispravan podatak.")
        return cls(v["v"])
    if "$dc" in v:
        cls = _cls(v["$dc"])
        if not dataclasses.is_dataclass(cls) or (not allow_orm and cls.__name__ in _NEVER_FROM_CLIENT):
            raise CodecError("Neispravan podatak.")
        values = {k: decode(x, allow_orm=allow_orm) for k, x in v["f"].items()}
        fields = {f.name: f for f in dataclasses.fields(cls)}
        if set(values) - set(fields):
            if not allow_orm:  # server ne sme tiho da izgubi podatak koji je program poslao
                raise CodecError("Neispravan podatak.")
            values = {k: x for k, x in values.items() if k in fields}  # noviji server – dodatak se preskače
        values |= {k: decode(x, allow_orm=allow_orm) for k, x in v.get("x", {}).items() if k in fields}
        obj = cls(**{k: x for k, x in values.items() if fields[k].init})
        for k, x in values.items():
            if not fields[k].init:
                object.__setattr__(obj, k, x)
        return obj
    if "$orm" in v:
        if not allow_orm:
            raise CodecError("Neispravan podatak.")
        cls = _cls(v["$orm"])
        if not _is_orm(cls):
            raise CodecError("Neispravan podatak.")
        columns = {a.key for a in sa_inspect(cls).column_attrs}
        values = {k: decode(x, allow_orm=False) for k, x in v["f"].items() if k in columns}
        return cls(**values)  # nepovezan zapis (samo za čitanje u programu)
    return {k: decode(x, allow_orm=allow_orm) for k, x in v.items()}


def _cls(name: Any) -> type:
    cls = registry().get(name) if isinstance(name, str) else None
    if cls is None:
        raise CodecError("Neispravan podatak.")
    return cls
