"""Verzamelfase: per warenhuis parallel zoeken (threads), resultaten naar Offers vertalen."""
from __future__ import annotations

import json
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from .matching import ProductMatcher, ProductSpec
from .models import Offer, Warenhuis
from .promos import parse_promo
from .scrapers import SiteCrawler, AhScraper, HtmlScraper, PdfScraper, Scraper
from .units import parse_doses

log = logging.getLogger("promo_hunter")


def build_scrapers(w: Warenhuis) -> list[Scraper]:
    scrapers: list[Scraper] = []
    if w.kind == "ah" and w.pages:
        scrapers.append(AhScraper(w.pages))
    if w.kind == "browser":
        scrapers.append(SiteCrawler(w.naam, w.url, w.pages, w.search_url, headed=w.headed, delay=w.delay))
    if w.kind == "html" and w.search_url and w.selectors:
        scrapers.append(HtmlScraper(w.search_url, w.selectors, base_url=w.url))
    if w.flyer_url:
        scrapers.append(PdfScraper(w.flyer_url))
    return scrapers


def _run(w, catalog, matcher, scrapers, best):
    brands = sorted({p.lijn.split()[0] for p in catalog})  # zoek op merk; matcher kiest het product
    for scraper in scrapers:
        for query in brands:
            for raw in scraper.search(query):
                extra = f"{raw.hoeveelheid} {raw.ocr_tekst}".strip()  # OCR-tekst telt mee voor product en hoeveelheid
                hit = matcher.match(raw.titel, extra)
                doses = parse_doses(f"{raw.titel} {extra}")
                if not hit:
                    log.debug("%s: niet herkend: %r (%s, %.2f)", w.naam, raw.titel, raw.hoeveelheid, raw.prijs)
                    continue
                spec, _ = hit
                offer = Offer(w.naam, spec.naam, raw.titel, raw.prijs, doses or spec.doses,
                              parse_promo(raw.promo_tekst), raw.afbeelding, raw.url or scraper.bron,
                              raw.geldigheid)
                key = (offer.warenhuis, offer.naam, offer.prijs, offer.promo)
                best[key] = offer  # dubbels (zelfde product via site én folder) samenvoegen


def _run_isolated(w, catalog, matcher, scrapers, best):
    """Elke bron apart: een geblokkeerde site mag de folder (PDF) van dezelfde winkel niet stoppen."""
    for scraper in scrapers:
        try:
            _run(w, catalog, matcher, [scraper], best)
        except Exception as exc:
            log.error("%s: bron %s mislukt: %s", w.naam, type(scraper).__name__, exc)


def collect_store(w: Warenhuis, catalog: list[ProductSpec], matcher: ProductMatcher,
                  scrapers: list[Scraper] | None = None) -> list[Offer]:
    scrapers = build_scrapers(w) if scrapers is None else scrapers
    if not scrapers:
        log.warning("%s: geen scraper geconfigureerd (search_url+selectors of flyer_url) - overgeslagen", w.naam)
        return []
    best: dict[tuple, Offer] = {}
    try:
        _run_isolated(w, catalog, matcher, scrapers, best)
    finally:
        for sc in scrapers:
            sc.close()
    return list(best.values())


def collect(stores: list[Warenhuis], catalog: list[ProductSpec], matcher: ProductMatcher,
            max_workers: int = 4) -> list[Offer]:
    offers: list[Offer] = []
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = {pool.submit(collect_store, w, catalog, matcher): w for w in stores}
        for fut in as_completed(futures):
            w = futures[fut]
            try:
                found = fut.result()
                log.info("%s: %d aanbiedingen", w.naam, len(found))
                offers.extend(found)
            except Exception as exc:  # één kapotte site mag de rest niet stoppen
                log.error("%s: mislukt (%s)", w.naam, exc)
    return offers


def save_offers(offers: list[Offer], path: str | Path) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps([o.to_dict() for o in offers], indent=2, ensure_ascii=False), encoding="utf-8")


def load_offers(path: str | Path) -> list[Offer]:
    return [Offer.from_dict(d) for d in json.loads(Path(path).read_text(encoding="utf-8"))]
