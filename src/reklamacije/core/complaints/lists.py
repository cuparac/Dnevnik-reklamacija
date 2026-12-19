"""Liste za izbor (vrste robe, zahtevi, načini prijema) i nazivi statusa (ADR-040).

U lokalnom režimu važe liste ugrađene u program. U radu sa serverom program koristi liste koje pošalje
server, pa nova stavka na serveru ne traži nadogradnju računara. Server i dalje proverava svaku vrednost.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Any, TypeVar

from reklamacije.core.complaints.activities import ACTIVITIES
from reklamacije.core.complaints.enums import ConsumerRequest, GoodsCategory, ReceiptMethod
from reklamacije.core.complaints.labels import (
    CATEGORY_LABELS, LEGAL_CATEGORY, RECEIPT_LABELS, REQUEST_LABELS,
)
from reklamacije.core.complaints.status import LABELS as STATUS_LABELS
from reklamacije.core.errors import ValidationError

Items = tuple[tuple[str, str], ...]  # (vrednost, naziv), redosled = redosled u izboru
Activities = tuple[tuple[str, str, frozenset[str]], ...]  # (delatnost, naziv, njene vrste robe)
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
    activities: Activities = ()  # prazno = server ne zna za delatnosti; nude se sve vrste (ADR-041)


BUILTIN = Lists(
    categories=tuple((c.value, CATEGORY_LABELS[c]) for c in GoodsCategory),
    requests=tuple((r.value, REQUEST_LABELS[r]) for r in ConsumerRequest),
    receipts=tuple((m.value, RECEIPT_LABELS[m]) for m in ReceiptMethod),
    statuses=tuple((s.value, label) for s, label in STATUS_LABELS.items()),
    legal=tuple((k.value, v.value) for k, v in LEGAL_CATEGORY.items()),
    activities=tuple((v, name, frozenset(c.value for c in cats)) for v, name, cats in ACTIVITIES))
# Server pre ADR-040 ne javlja liste i sigurno zna samo prvobitne vrste robe
OLD_SERVER = replace(BUILTIN, activities=(), categories=tuple(i for i in BUILTIN.categories if i[0] not in dict(BUILTIN.legal)))

_current = BUILTIN


def current() -> Lists:
    return _current


def use(lists: Lists) -> None:
    global _current
    _current = lists


def to_json(lists: Lists) -> dict[str, Any]:
    out: dict[str, Any] = {key: [list(i) for i in getattr(lists, attr)] for key, attr in KINDS.items()}
    return out | {"vrste_po_zakonu": [list(i) for i in lists.legal],
                  "delatnosti": [[v, name, sorted(cats)] for v, name, cats in lists.activities]}


def from_json(data: Any) -> Lists:
    """Liste sa servera. Lista koja nedostaje ili nije ispravna zamenjuje se ugrađenom."""
    data = data if isinstance(data, dict) else {}
    lists = replace(BUILTIN, **{attr: _items(data.get(key)) or getattr(BUILTIN, attr) for key, attr in KINDS.items()})
    legal = _items(data.get("vrste_po_zakonu"))
    return replace(lists, legal=BUILTIN.legal if legal is None else legal, activities=_activities(data.get("delatnosti")))


def _activities(raw: Any) -> Activities:
    """Delatnosti sa servera; bez ispravnog spiska nude se sve vrste robe."""
    if not isinstance(raw, list) or len(raw) > MAX_ITEMS:
        return ()
    if not all(isinstance(a, list) and len(a) == 3 and isinstance(a[2], list)
               and all(isinstance(c, str) for c in a[2]) for a in raw):
        return ()
    names = _items([a[:2] for a in raw])
    if not names:
        return ()
    cats = {a[0]: frozenset(a[2]) for a in raw}
    return tuple((v, name, cats[v]) for v, name in names)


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


def categories_for(chosen: Iterable[str], keep: str = "") -> Items:
    """Vrste robe za izabrane delatnosti; ``keep`` (već upisana vrsta) ostaje u izboru i kad delatnost nije."""
    on = set(chosen)
    shown = {c for v, _name, cats in _current.activities if v in on for c in cats}
    hidden = {c for _v, _name, cats in _current.activities for c in cats} - shown
    items = tuple(i for i in _current.categories if i[0] not in hidden or i[0] == keep)
    return items if not keep or keep in dict(items) else (*items, (keep, category_name(keep)))


def activity_of(category: str) -> str:
    """Naziv delatnosti kojoj vrsta robe pripada; prazno za osnovne vrste."""
    return next((name for _v, name, cats in _current.activities if category in cats), "")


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
