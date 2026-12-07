import pytest

from promo_hunter.analysis import best_by_quantity, switch_points
from promo_hunter.collector import collect_store
from promo_hunter.matching import ProductMatcher, ProductSpec
from promo_hunter.models import Offer, Warenhuis
from promo_hunter.promos import parse_promo
from promo_hunter.scrapers import BlockedError, RawListing, Scraper
from promo_hunter.scrapers.browser import check_blocked


def offer(w, price, promo=""):
    return Offer(w, "Dash 30d", "Dash 30d", price, 30, parse_promo(promo))


def test_break_even():
    offers = [offer("Colruyt", 8.0), offer("Delhaize", 10.0, "1+1 gratis")]
    t = switch_points(offers, 4)
    best = best_by_quantity(offers, 4)
    assert best.loc[1, "beste_warenhuis"] == "Colruyt"   # 8/30 < 10/30
    assert best.loc[2, "beste_warenhuis"] == "Delhaize"  # 10/60 < 16/60
    assert list(t["van_aantal"]) == [1, 2]


def test_collect_store_with_fake_scraper():
    class Fake(Scraper):
        def search(self, q):
            return [RawListing("Dash Witter dan Wit 50 wasbeurten", 15.0, "2e aan halve prijs"),
                    RawListing("Persil gel 50d", 12.0)]
    cat = [ProductSpec.from_name("Dash witter dan wit 50d")]
    offers = collect_store(Warenhuis("X", "http://x"), cat, ProductMatcher(cat), scrapers=[Fake()])
    assert len(offers) == 1 and offers[0].eenheidsprijs_met_promo == (15 + 7.5) / 100


def test_blocked_source_does_not_stop_other_source():
    class Blocked(Scraper):
        def search(self, q):
            check_blocked("Access Denied", "")  # zoals ah.be-blokkade

    class Folder(Scraper):
        def search(self, q):
            return [RawListing("Dash Witter dan Wit 50 wasbeurten", 15.0)]
    cat = [ProductSpec.from_name("Dash witter dan wit 50d")]
    offers = collect_store(Warenhuis("X", "http://x"), cat, ProductMatcher(cat), scrapers=[Blocked(), Folder()])
    assert len(offers) == 1


def test_ocr_text_supplies_pack_size():
    class Tile(Scraper):  # kaartje zonder hoeveelheid; de badge staat alleen op de foto
        bron = "https://x.be"

        def search(self, query):
            return [RawListing("Dash Witter dan Wit", 15.0, ocr_tekst="50 wasbeurten")]

    cat = [ProductSpec.from_name("Dash witter dan wit 50d"), ProductSpec.from_name("Dash witter dan wit 30d")]
    offers = collect_store(Warenhuis("X", "http://x"), cat, ProductMatcher(cat), scrapers=[Tile()])
    assert [o.naam for o in offers] == ["Dash witter dan wit 50d"]


def test_block_page_detected_but_normal_page_not():
    with pytest.raises(BlockedError):
        check_blocked("Sorry voor de onderbreking van je sessie.")
    with pytest.raises(BlockedError):
        check_blocked("", '<div id="sec-if-cpt-container" role="main"></div>')
    check_blocked("Dash witter dan wit 50 wasbeurten € 14,99")
