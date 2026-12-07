"""Albert Heijn België (ah.be). Pagina's zijn server-side gerenderd; we lezen de zichtbare tekst.

Gecontroleerd op 29/11/2026 (product- en merkpagina's, via tekstweergave):
  promo (bv. '1+1gratis') -> [geldigheid 'vanaf maandag'] -> titel -> hoeveelheid ('30 stuks') -> prijs
  Op een productpagina staat de prijs in drie stukken: '14' '.' '49'; in kaartjes als '14.49'.
  Kaartjes eindigen op een losse '0' (winkelmandteller).
Aanname: de getoonde prijs is de normale prijs per verpakking (bij 'vanaf maandag' is de promo nog niet actief).
"""
from __future__ import annotations

import re
from typing import Callable

from parsel import Selector

from ..promos import parse_promo
from .base import RawListing, Scraper
from .browser import BrowserSession

_QTY = re.compile(r"^\d+\s*(stuks|wasbeurten|toepassingen)\b", re.I)
_PRICE = re.compile(r"^\d+[.,]\d{2}$")


def visible_lines(html: str) -> list[str]:
    sel = Selector(text=html)
    texts = sel.xpath("//body//text()[not(ancestor::script) and not(ancestor::style)]").getall()
    return [t.strip() for t in texts if t.strip()]


def _find_price(lines: list[str]) -> float | None:
    for j, l in enumerate(lines):
        if _PRICE.match(l):
            return float(l.replace(",", "."))
        if l.isdigit() and j + 2 < len(lines) and lines[j + 1] == "." and re.fullmatch(r"\d{2}", lines[j + 2]):
            return float(f"{l}.{lines[j + 2]}")
    return None


def parse_ah_lines(lines: list[str], brand: str, url: str = "") -> list[RawListing]:
    brand = brand.lower()
    out = []
    for i, l in enumerate(lines):
        if not l.lower().startswith(brand) or len(l) > 70 or l.endswith("."):
            continue
        fwd = lines[i + 1:i + 9]
        for k, x in enumerate(fwd):          # einde van dit product/kaartje
            if x in ("0", "Voeg toe"):
                fwd = fwd[:k]
                break
        qty = next((x for x in fwd[:4] if _QTY.match(x)), None)
        prijs = _find_price(fwd)
        if qty is None or prijs is None:     # beschrijvingszinnen e.d. overslaan
            continue
        promo = geldig = ""
        for x in reversed(lines[max(0, i - 3):i]):
            if x == "0":
                break
            if not promo and len(x) < 30 and parse_promo(x).kind != "none":
                promo = x
            elif not geldig and x.lower().startswith("vanaf "):
                geldig = x
        geldig = geldig or next((x for x in fwd if x.lower().startswith("vanaf ")), "")
        out.append(RawListing(l.lstrip("# ").strip(), prijs, promo, "", url, qty, geldig))
    return out


class AhScraper(Scraper):
    """Leest vaste ah.be-pagina's (merkpagina + productpagina's) één keer en filtert op merk."""

    def __init__(self, pages: list[str], fetch: Callable[[str], str] | None = None):
        # ah.be geeft 403 op gewone HTTP-aanvragen -> standaard via een echte browser
        self.pages, self.bron, self._fetch = pages, "https://www.ah.be", fetch
        self._session: BrowserSession | None = None
        self._cache: list[RawListing] | None = None

    def fetch(self, url: str) -> str:
        if self._fetch:
            return self._fetch(url)
        self._session = self._session or BrowserSession("Albert_Heijn")
        self._session.goto(url)
        self._session.dump("ah")
        return self._session.html()

    def close(self):
        if self._session:
            self._session.close()

    def _all(self, brand: str) -> list[RawListing]:
        if self._cache is None:
            self._cache = []
            for url in self.pages:
                self._cache += parse_ah_lines(visible_lines(self.fetch(url)), brand, url)
        return self._cache

    def search(self, query: str) -> list[RawListing]:
        return self._all(query.split()[0])
