"""Fixtures = tekst zoals werkelijk gelezen op ah.be (29/11/2026)."""
from promo_hunter.collector import collect_store
from promo_hunter.matching import ProductMatcher, ProductSpec
from promo_hunter.models import Warenhuis
from promo_hunter.promos import parse_promo
from promo_hunter.scrapers import AhScraper
from promo_hunter.scrapers.ah import parse_ah_lines

PDP = ["1+1gratis", "Dash Vloeibaar color wasmiddel bel", "30 stuks", "vanaf maandag", "14", ".", "49",
       "Voeg toe", "Probeer Dash vloeibaar wasmiddel stralende kleuren, die vlekken verwijderen.",
       "Dash biedt een uitstekende reiniging en frisheid voor uw was",
       "1+1 gratis", "vanaf maandag", "Dash Vloeibaar platinum original bel", "Combineer nu", "14.49", "30 stuks", "0",
       "1+1 gratis", "vanaf maandag", "Dash Vloeibaar original wasmiddel bel", "Combineer nu", "14.49", "30 stuks", "0"]

CAT = ["Dash stralende kleuren 30d", "Dash stralende kleuren 50d", "Dash witter dan wit 30d", "Dash witter dan wit 50d"]
CFG = dict(aliases={"Dash Vloeibaar color wasmiddel": "Dash stralende kleuren",
                    "Dash Vloeibaar original wasmiddel": "Dash witter dan wit"},
           exclude={"platinum", "pods", "poeder"})


def test_parse_pdp_and_cards():
    r = parse_ah_lines(PDP, "dash")
    assert [(x.titel, x.prijs, x.hoeveelheid, x.geldigheid) for x in r] == [
        ("Dash Vloeibaar color wasmiddel bel", 14.49, "30 stuks", "vanaf maandag"),
        ("Dash Vloeibaar platinum original bel", 14.49, "30 stuks", "vanaf maandag"),
        ("Dash Vloeibaar original wasmiddel bel", 14.49, "30 stuks", "vanaf maandag")]
    assert r[0].promo_tekst == "1+1gratis" and parse_promo("1+1gratis").min_qty == 2


def test_ah_to_catalog_excludes_platinum():
    cat = [ProductSpec.from_name(n) for n in CAT]
    scraper = AhScraper(["x"], fetch=lambda u: "<body>" + "".join(f"<p>{l}</p>" for l in PDP) + "</body>")
    offers = collect_store(Warenhuis("Albert Heijn", "https://www.ah.be"), cat, ProductMatcher(cat, **CFG), [scraper])
    assert sorted(o.naam for o in offers) == ["Dash stralende kleuren 30d", "Dash witter dan wit 30d"]
    o = offers[0]
    assert o.prijs == 14.49 and o.doses == 30 and o.promo.kind == "multibuy"
    assert round(o.eenheidsprijs, 4) == 0.483 and round(o.eenheidsprijs_met_promo, 4) == 0.2415


def test_2e_gratis_aan_elkaar():
    assert parse_promo("2egratis").total(2, 10) == 10
