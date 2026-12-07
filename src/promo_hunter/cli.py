"""CLI. Zoeken start altijd manueel:  promo-hunter collect  ->  promo-hunter analyze"""
from __future__ import annotations

import argparse
import json
import logging
import os
from pathlib import Path

import pandas as pd

from .analysis import analyze, offers_frame
from .collector import collect, load_offers, save_offers
from .matching import ProductMatcher, ProductSpec
from .models import Offer, Warenhuis
from .promos import parse_promo

ROOT = Path(__file__).resolve().parents[2]


def load_config(products_path: Path, stores_path: Path):
    cfg = json.loads(products_path.read_text(encoding="utf-8"))
    catalog = [ProductSpec.from_name(n) for n in cfg["producten"]]
    matcher = ProductMatcher(catalog, aliases=cfg.get("aliassen", {}), exclude=set(cfg.get("uitsluiten", [])))
    stores = [Warenhuis(**s) for s in json.loads(stores_path.read_text(encoding="utf-8"))]
    for w in stores:  # lokale paden (bewaarde pagina's) relatief aan de projectmap
        w.pages = [p if p.startswith(("http://", "https://")) or Path(p).is_absolute() else str(ROOT / p)
                   for p in w.pages]
    return catalog, matcher, stores


def cmd_collect(a):
    if a.headed:
        os.environ["PROMO_HEADED"] = "1"
    os.environ.setdefault("PROMO_SAVE_DIR", str(ROOT / "data/saved"))  # automatische kopieën van gelukte pagina's
    if a.debug:
        os.environ["PROMO_DEBUG_DIR"] = str(ROOT / "data/debug")
        logging.getLogger().setLevel(logging.DEBUG)
    catalog, matcher, stores = load_config(Path(a.products), Path(a.stores))
    if a.only:
        stores = [s for s in stores if s.naam.lower() in {x.lower() for x in a.only}]
    offers = collect(stores, catalog, matcher, max_workers=a.workers)
    save_offers(offers, a.out)
    print(f"{len(offers)} aanbiedingen opgeslagen in {a.out}")


def cmd_analyze(a):
    offers = load_offers(a.offers)
    if not offers:
        print("Geen aanbiedingen gevonden; voer eerst 'collect' uit.")
        return
    pd.set_option("display.width", 140)
    print(offers_frame(offers).sort_values(["product", "eenheidsprijs_met_promo"]).round(4).to_string(index=False))
    for product, table in analyze(offers, a.max_qty).items():
        print(f"\n== {product}: goedkoopste warenhuis per hoeveelheid (€/dosis) ==")
        print(table.round(4).to_string(index=False))


def cmd_demo(a):
    """Synthetische voorbeelddata (GEEN echte prijzen) om de analyse te tonen."""
    spec = [("Lidl", "Dash stralende kleuren 30d", 8.99, 30, ""), ("Aldi", "Dash stralende kleuren 30d", 9.49, 30, "2e aan halve prijs"),
            ("Delhaize", "Dash stralende kleuren 30d", 9.99, 30, "1+1 gratis"), ("Colruyt", "Dash stralende kleuren 30d", 8.49, 30, "")]
    offers = [Offer(w, n, n, p, d, parse_promo(t)) for w, n, p, d, t in spec]
    save_offers(offers, a.out)
    print(f"Demo-data geschreven naar {a.out}")


def main(argv=None):
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    p = argparse.ArgumentParser(prog="promo-hunter")
    sub = p.add_subparsers(required=True)
    c = sub.add_parser("collect", help="zoek producten bij de warenhuizen (manueel starten)")
    c.add_argument("--products", default=str(ROOT / "config/products.json"))
    c.add_argument("--stores", default=str(ROOT / "config/stores.json"))
    c.add_argument("--out", default=str(ROOT / "data/offers.json"))
    c.add_argument("--only", nargs="*", help="enkel deze warenhuizen")
    c.add_argument("--workers", type=int, default=4)
    c.add_argument("--debug", action="store_true", help="bewaar tekst/html/screenshot per pagina in data/debug en log niet-herkende producten")
    c.add_argument("--headed", action="store_true", help="toon het browservenster (handig bij blokkades)")
    c.set_defaults(fn=cmd_collect)
    an = sub.add_parser("analyze", help="promo- en prijsanalyse op verzamelde data")
    an.add_argument("--offers", default=str(ROOT / "data/offers.json"))
    an.add_argument("--max-qty", type=int, default=12)
    an.set_defaults(fn=cmd_analyze)
    d = sub.add_parser("demo", help="schrijf synthetische voorbeelddata")
    d.add_argument("--out", default=str(ROOT / "data/offers.json"))
    d.set_defaults(fn=cmd_demo)
    a = p.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
