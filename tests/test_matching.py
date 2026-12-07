from promo_hunter.matching import ProductMatcher, ProductSpec
from promo_hunter.units import parse_doses, parse_price

NAMES = ["Dash stralende kleuren 30d", "Dash stralende kleuren 50d",
         "Dash witter dan wit 30d", "Dash witter dan wit 50d"]


def matcher():
    return ProductMatcher([ProductSpec.from_name(n) for n in NAMES],
                          aliases={"Dash Universal White": "Dash witter dan wit"})


def test_units():
    assert parse_doses("Dash 50 wasbeurten") == 50 and parse_doses("Dash 30d") == 30
    assert parse_price("€ 12,99") == 12.99 and parse_price("9,-") == 9


def test_variants_and_doses():
    m = matcher()
    assert m.match("DASH Wasmiddel Witter dan Wit - 50 wasbeurten")[0].naam == "Dash witter dan wit 50d"
    assert m.match("Dash Stralende Kleuren 30 wasbeurten")[0].naam == "Dash stralende kleuren 30d"
    assert m.match("Dash Universal White 30d")[0].naam == "Dash witter dan wit 30d"


def test_rejects_other_products_and_unknown_size():
    m = matcher()
    assert m.match("Persil Active Gel 30d") is None
    assert m.match("Dash stralende kleuren") is None  # 30d of 50d? onbekend
