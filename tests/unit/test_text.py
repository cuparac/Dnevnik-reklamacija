from reklamacije.core.text import natural_key


def test_numbers_in_names_sort_as_numbers():
    names = ["Prodavnica 10", "prodavnica 2", "Prodavnica 1", "Magacin", "Prodavnica 5", "Prodavnica 1a", "Prodavnica 01"]
    assert sorted(names, key=natural_key) == [
        "Magacin", "Prodavnica 01", "Prodavnica 1", "Prodavnica 1a", "prodavnica 2", "Prodavnica 5", "Prodavnica 10"]
    assert sorted(["P10", "P9", "P100"], key=natural_key) == ["P9", "P10", "P100"]
    assert natural_key("") == ()
