"""Promofolder (PDF) lezen: tekst extraheren en blokken rond de productnaam analyseren."""
from __future__ import annotations

import io
import logging
import re
import urllib.parse
import urllib.request

from pypdf import PdfReader

from .. import ocr
from ..matching import normalize
from ..units import parse_price
from .base import RawListing, Scraper
from .html import UA

_MIN_TEXT = 40  # minder tekst dan dit op een pagina = gescand beeld, dan OCR
_FLYER_HINT = re.compile(r"promo|folder|actie|aanbieding", re.I)
log = logging.getLogger("promo_hunter")

_UNIT = re.compile(r"(/|\bper\b)", re.I)  # eenheidsprijs-regels, geen verpakkingsprijs
_PROMO_HINT = re.compile(r"(\d+\s*\+\s*\d+|\bgratis\b|halve prijs|\d+\s*voor\s*\d+|\d+\s*%|\d+\s*e\s+aan|korting)", re.I)


def extract_listings(text: str, query: str, window: int = 6) -> list[RawListing]:
    tokens = [t for t in normalize(query).split() if len(t) > 2]
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    out, i = [], 0
    while i < len(lines):
        norm = normalize(lines[i])
        if tokens and sum(t in norm for t in tokens) >= max(1, (len(tokens) + 1) // 2):
            block = lines[i:i + window]
            pidx = next((k for k, l in enumerate(block) if parse_price(l) is not None and not _UNIT.search(l)), None)
            prijs = parse_price(block[pidx]) if pidx is not None else None
            if prijs is not None:
                promo = next((l for l in block if _PROMO_HINT.search(l)), "")
                prev = lines[i - 1] if i > 0 and parse_price(lines[i - 1]) is None else ""  # merknaam staat vaak een regel hoger
                titel = " ".join([prev, *block[:pidx]]).strip()  # alles tot aan de prijs (naam + hoeveelheid)
                out.append(RawListing(titel, prijs, promo))
                i += window
                continue
        i += 1
    return out


class PdfScraper(Scraper):
    """Leest een folder-PDF (URL of pad). Is de URL een HTML-pagina, dan worden de PDF-links erop gelezen
    (bv. de wekelijkse folder met een wisselende bestandsnaam)."""

    def __init__(self, source: str, max_pdfs: int = 1):
        self.bron = source
        self.max_pdfs = max_pdfs
        self._text: str | None = None

    @staticmethod
    def _get(url: str) -> bytes:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        return urllib.request.urlopen(req, timeout=60).read()

    @staticmethod
    def pdf_links(html: str, base: str) -> list[str]:
        """PDF-links op de pagina; promo-folders eerst (in paginavolgorde, dus meestal de recentste eerst)."""
        links = [urllib.parse.urljoin(base, h) for h in re.findall(r'href="([^"]+\.pdf(?:\?[^"]*)?)"', html, re.I)]
        links = list(dict.fromkeys(links))  # volgorde behouden, dubbels weg
        return sorted(links, key=lambda u: not _FLYER_HINT.search(u.rsplit("/", 1)[-1]))

    @staticmethod
    def _pdf_text(data: bytes) -> str:
        reader = PdfReader(io.BytesIO(data))
        pages = [p.extract_text() or "" for p in reader.pages]
        scan = [i for i, t in enumerate(pages) if len(t.strip()) < _MIN_TEXT and ocr.is_available()]
        if scan:  # gescande pagina's (alleen beeld) hebben geen tekstlaag: OCR
            for i, t in ocr.ocr_pdf_pages(data, scan).items():
                pages[i] = t
        return "\n".join(pages)

    def _load(self) -> str:
        if self._text is None:  # folder maar één keer inlezen
            if not self.bron.startswith(("http://", "https://")):
                with open(self.bron, "rb") as f:
                    self._text = self._pdf_text(f.read())
                return self._text
            data = self._get(self.bron)
            if data[:5] == b"%PDF-":
                self._text = self._pdf_text(data)
            else:
                links = self.pdf_links(data.decode("utf-8", "ignore"), self.bron)[:self.max_pdfs]
                if not links:
                    log.warning("geen folder-PDF gevonden op %s", self.bron)
                texts = []
                for url in links:
                    log.info("folder gevonden: %s", url)
                    texts.append(self._pdf_text(self._get(url)))
                self._text = "\n".join(texts)
        return self._text

    def search(self, query: str) -> list[RawListing]:
        return extract_listings(self._load(), query)
