"""Generieke HTML-scraper, per warenhuis configureerbaar met CSS selectors (parsel = Scrapy-selectors)."""
from __future__ import annotations

import urllib.parse
import urllib.request
from typing import Callable

from parsel import Selector

from ..units import parse_price
from .base import RawListing, Scraper

UA = "Mozilla/5.0 (compatible; promo-hunter/0.1)"


def http_get(url: str, timeout: int = 20) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


class HtmlScraper(Scraper):
    """selectors: item, titel, prijs, [promo], [afbeelding], [link]  (CSS)."""

    def __init__(self, search_url: str, selectors: dict, base_url: str = "",
                 fetch: Callable[[str], str] = http_get):
        self.search_url, self.sel, self.base_url, self.fetch = search_url, selectors, base_url, fetch
        self.bron = search_url

    def search(self, query: str) -> list[RawListing]:
        html = self.fetch(self.search_url.format(q=urllib.parse.quote_plus(query)))
        doc = Selector(text=html)
        out = []
        for item in doc.css(self.sel["item"]):
            titel = " ".join(item.css(self.sel["titel"] + " ::text").getall()).strip()
            prijs = parse_price(" ".join(item.css(self.sel["prijs"] + " ::text").getall()))
            if not titel or prijs is None:
                continue
            promo = " ".join(item.css(self.sel["promo"] + " ::text").getall()).strip() if self.sel.get("promo") else ""
            img = item.css(self.sel["afbeelding"]).attrib.get("src", "") if self.sel.get("afbeelding") else ""
            link = item.css(self.sel["link"]).attrib.get("href", "") if self.sel.get("link") else ""
            out.append(RawListing(titel, prijs, promo,
                                  urllib.parse.urljoin(self.base_url, img) if img else "",
                                  urllib.parse.urljoin(self.base_url, link) if link else ""))
        return out
