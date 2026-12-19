"""Liste za izbor (vrste robe, zahtevi, načini prijema) i nazivi statusa (ADR-040).

U lokalnom režimu važe liste ugrađene u program. U radu sa serverom program koristi liste koje pošalje
server, pa nova stavka na serveru ne traži nadogradnju računara. Server i dalje proverava svaku vrednost.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Any, TypeVar

from reklamacije.core.complaints.enums import ConsumerRequest, GoodsCategory, ReceiptMethod
from reklamacije.core.complaints.labels import (
    CATEGORY_LABELS, LEGAL_CATEGORY, RECEIPT_LABELS, REQUEST_LABELS,
)
from reklamacije.core.complaints.status import LABELS as STATUS_LABELS
from reklamacije.core.errors import ValidationError

Items = tuple[tuple[str, str], ...]  # (vrednost, naziv), redosled = redosled u izboru
E = TypeVar("E", bound=StrEnum)
KINDS = {"vrste_robe": "categories", "zahtevi": "requests", "nacini_prijema": "receipts", "statusi": "statuses"}
MAX_ITEMS, MAX_VALUE, MAX_LABEL = 200, 30, 100


@dataclass(frozen=True)
class Lists:
    categories: Items
    requests: Items
    receipts: Items
    statuses: Items
    legal: Items = ()  # vrsta robe → vrsta po zakonu (samo gde se razlikuju)


BUILTIN = Lists(
    categories=tuple((c.value, CATEGORY_LABELS[c]) for c in GoodsCategory),
    requests=tuple((r.value, REQUEST_LABELS[r]) for r in ConsumerRequest),
    receipts=tuple((m.value, RECEIPT_LABELS[m]) for m in ReceiptMethod),
    statuses=tuple((s.value, label) for s, label in STATUS_LABELS.items()),
    legal=tuple((k.value, v.value) for k, v in LEGAL_CATEGORY.items()))
# Server pre ADR-040 ne javlja liste i sigurno zna samo prvobitne vrste robe
OLD_SERVER = replace(BUILTIN, categories=tuple(i for i in BUILTIN.categories if i[0] not in dict(BUILTIN.legal)))

_current = BUILTIN


def current() -> Lists:
    return _current


def use(lists: Lists) -> None:
    global _current
    _current = lists


def to_json(lists: Lists) -> dict[str, Any]:
    out: dict[str, Any] = {key: [list(i) for i in getattr(lists, attr)] for key, attr in KINDS.items()}
    return out | {"vrste_po_zakonu": [list(i) for i in lists.legal]}


def from_json(data: Any) -> Lists:
    """Liste sa servera. Lista koja nedostaje ili nije ispravna zamenjuje se ugrađenom."""
    data = data if isinstance(data, dict) else {}
    lists = replace(BUILTIN, **{attr: _items(data.get(key)) or getattr(BUILTIN, attr) for key, attr in KINDS.items()})
    legal = _items(data.get("vrste_po_zakonu"))
    return replace(lists, legal=BUILTIN.legal if legal is None else legal)


def _items(raw: Any) -> Items | None:
    if not isinstance(raw, list) or len(raw) > MAX_ITEMS:
        return None
    out: dict[str, str] = {}
    for i in raw:
        if not (isinstance(i, list) and len(i) == 2 and all(isinstance(x, str) and x.strip() for x in i)
                and len(i[0]) <= MAX_VALUE and len(i[1]) <= MAX_LABEL):
            return None
        out[i[0]] = i[1]
    return tuple(out.items())


def _name(attr: str, value: str | None) -> str:
    if not value:
        return ""
    v = str(value)
    return dict(getattr(_current, attr)).get(v) or dict(getattr(BUILTIN, attr)).get(v) or v


def category_name(value: str | None) -> str:
    return _name("categories", value)


def request_name(value: str | None) -> str:
    return _name("requests", value)


def receipt_name(value: str | None) -> str:
    return _name("receipts", value)


def status_name(value: str | None) -> str:
    return _name("statuses", value)


def legal_of(value: str) -> str:
    return dict(_current.legal).get(str(value), str(value))


def known(enum: type[E], value: Any, what: str) -> E:
    """Vrednost iz liste (program može da pošalje i običan tekst); nepoznata se odbija."""
    try:
        return enum(value)
    except ValueError:
        raise ValidationError(f"Nepoznat podatak „{what}“ – izaberite drugu stavku sa liste.") from None
