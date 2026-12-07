import pytest
from promo_hunter.promos import parse_promo


@pytest.mark.parametrize("text,n,expected", [
    ("1+1 gratis", 2, 10.0), ("1+1 gratis", 1, 10.0), ("2+1 gratis", 3, 20.0),
    ("2e aan halve prijs", 2, 15.0), ("2de aan -50%", 4, 30.0),
    ("3 voor 2", 3, 20.0), ("3 voor €25", 3, 25.0), ("-25%", 2, 15.0),
    ("€2 korting", 1, 8.0), ("", 3, 30.0), ("-30%", 1, 7.0),
])
def test_total(text, n, expected):
    assert parse_promo(text).total(n, 10.0) == pytest.approx(expected)


def test_min_qty():
    assert parse_promo("2+1 gratis").min_qty == 3
    assert parse_promo("2e halve prijs").min_qty == 2
    assert parse_promo("-20%").min_qty == 1
