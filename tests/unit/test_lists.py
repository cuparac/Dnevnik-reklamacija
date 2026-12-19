"""Liste za izbor sa servera i mogućnosti servera (ADR-040)."""

from collections.abc import Iterator
from dataclasses import replace

import pytest

from reklamacije import __revision__, __version__
from reklamacije.core.complaints import lists
from reklamacije.core.complaints.enums import GoodsCategory
from reklamacije.core.errors import ValidationError
from reklamacije.infrastructure.remote import info


@pytest.fixture(autouse=True)
def _builtin() -> Iterator[None]:
    yield
    lists.use(lists.BUILTIN)


def test_lists_survive_transfer_and_bad_data_falls_back():
    assert lists.from_json(lists.to_json(lists.BUILTIN)) == lists.BUILTIN
    for bad in (None, [], "x", {"vrste_robe": "x"}, {"vrste_robe": [["a"]]}, {"vrste_robe": [["a", 1]]},
                {"vrste_robe": []}, {"vrste_robe": [["x" * 31, "Predugačka vrednost"]]}):
        assert lists.from_json(bad) == replace(lists.BUILTIN, activities=())


def test_item_unknown_to_this_program_has_name_and_legal_category():
    data = lists.to_json(lists.BUILTIN)
    data["vrste_robe"].append(["felna", "Felna"])
    data["vrste_po_zakonu"].append(["felna", "ostalo"])
    data["statusi"].append(["kod_dobavljaca", "Kod dobavljača"])
    lists.use(lists.from_json(data))
    assert lists.category_name("felna") == "Felna" and lists.legal_of("felna") == "ostalo"
    assert lists.status_name("kod_dobavljaca") == "Kod dobavljača"
    lists.use(lists.BUILTIN)
    assert lists.category_name("felna") == "felna"  # nepoznata vrednost se prikazuje kakva jeste


def test_value_from_list_is_checked():
    assert lists.known(GoodsCategory, "akumulator", "Vrsta robe") is GoodsCategory.AKUMULATOR
    with pytest.raises(ValidationError, match="Vrsta robe"):
        lists.known(GoodsCategory, "felna", "Vrsta robe")


def test_old_server_offers_only_original_categories():
    old = info.parse(None)
    assert old.actions is None and old.supports("complaints", "bilo_sta") and not old.newer_program
    values = dict(old.lists.categories)
    assert "ostalo" in values and "akumulator" not in values and "guma_putnicka" not in values


def test_newer_program_is_detected_by_version_and_revision():
    def server(version: str, revision: int) -> bool:
        return info.parse({"verzija": version, "revizija": revision}).newer_program

    assert not server(__version__, __revision__)
    assert server(__version__, __revision__ + 1)
    assert server("99.0.0", 0)
    assert not server("0.0.1", __revision__ + 5)


def test_server_without_activities_offers_everything():
    """Server pre ADR-041 ili neispravan spisak: bolje sve vrste nego da neka nedostaje."""
    for bad in (None, "x", [["gume"]], [["gume", "Gume", "x"]], [["gume", "Gume", [1]]]):
        data = lists.to_json(lists.BUILTIN) | {"delatnosti": bad}
        got = lists.from_json(data)
        assert got.activities == ()
        lists.use(got)
        assert lists.categories_for([]) == lists.BUILTIN.categories


def test_new_activity_from_server_works_in_this_program():
    data = lists.to_json(lists.BUILTIN)
    data["vrste_robe"].append(["camac", "Čamac"])
    data["delatnosti"].append(["nautika", "Nautika", ["camac"]])
    lists.use(lists.from_json(data))
    assert "camac" not in dict(lists.categories_for([])) and "camac" in dict(lists.categories_for(["nautika"]))
