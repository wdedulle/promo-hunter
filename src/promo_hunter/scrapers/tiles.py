"""Een productkaartje (tekst van één DOM-element) omzetten naar een RawListing."""
from __future__ import annotations

import re

from ..promos import NO_PROMO, parse_promo
from ..units import parse_price
from .base import RawListing

_UNIT = re.compile(r"(/|\bper\b)", re.I)  # eenheidsprijs-regels ('€ 0,28 / wasbeurt')
_UNIT_LABEL = re.compile(r"(?:per|/)\s*(?:wasbeurt|stuk|st|kg|l|liter|100\s*g|g|ml)\s*[=:]?", re.I)
_PRICE_IN = re.compile(r"\d+\s*[,.]\s*\d{2}\b")
_PRICE_LABEL = re.compile(r"^(?:oude |nieuwe |actie)?prijs\s*:?\s*€", re.I)  # Jumbo: 'Prijs: € 4,69'
_QTY = re.compile(r"\d+\s*(?:stuks|wasbeurten|wasbeurt|toepassingen|doses|d)\b", re.I)
_VALID = re.compile(r"(?:geldig|actie geldig|van \d{1,2}/\d{1,2})\b.*\d{1,2}/\d{1,2}"
                    r"|^\d{1,2}[./]\d{1,2}\s*[-–]\s*\d{1,2}[./]\d{1,2}$", re.I)  # ook Aldi: '04.12 - 11.12'


def _join_split_prices(lines: list[str]) -> list[str]:
    """Sites tonen euro's en centen vaak in aparte elementen: '€', '9', '75' -> '€ 9,75'; Colruyt: '14', ',', '99', '/', 'st'.
    Herhaalt het paar de prijs van de vorige regel (Jumbo: 'Prijs: € 4,69', '4', '69'), dan valt het weg."""
    merged, i = [], 0
    while i < len(lines):                      # losse komma's en '/' + eenheid eerst aan elkaar
        if lines[i] in (",", ".") and merged and re.fullmatch(r"\d{1,3}", merged[-1]) and i + 1 < len(lines):
            merged[-1] += lines[i]
            i += 1
            continue
        if lines[i] == "/" and i + 1 < len(lines) and len(lines[i + 1]) <= 6:
            merged.append("/" + lines[i + 1])
            i += 2
            continue
        merged.append(lines[i])
        i += 1
    lines = merged
    out, i = [], 0
    while i < len(lines):
        euro = lines[i] == "€"
        j = i + 1 if euro else i
        if j + 1 < len(lines) and re.fullmatch(r"\d{1,3}[,.]?", lines[j]) and re.fullmatch(r"[,.]?\d{2}", lines[j + 1]):
            euros, cents = lines[j].rstrip(",."), lines[j + 1].lstrip(",.")
            value = float(f"{euros}.{cents}")
            per_unit = j + 2 < len(lines) and re.fullmatch(r"/\s*\w{1,5}", lines[j + 2])
            if euro or per_unit:               # '/st' na het paar: de prijs per stuk
                out.append(f"€ {euros},{cents}")
                i = j + (3 if per_unit else 2)
                continue
            if out and parse_price(out[-1]) == value:
                i = j + 2
                continue
        out.append(lines[i])
        i += 1
    return out


def listing_from_tile(text: str, img: str = "", href: str = "") -> RawListing | None:
    lines = _join_split_prices([l.strip() for l in text.splitlines() if l.strip()])
    prices, title, promo, unit_label, geldig = [], [], "", False, ""
    for l in lines:
        after_unit, unit_label = unit_label, False
        if _VALID.match(l):
            geldig = geldig or l                       # 'Geldig van 2/12/26 t.e.m. 15/12/26 met XTRA'
            continue
        if _UNIT.search(l) and _PRICE_IN.search(l):
            continue                                   # eenheidsprijs overslaan
        if _UNIT_LABEL.fullmatch(l) or (after_unit and l in ("=", ":")):
            unit_label = True                          # Aldi: 'per wasbeurt', '=', '0.48' in aparte elementen
            continue
        if after_unit and _PRICE_IN.search(l):
            continue
        if _PRICE_IN.fullmatch(l.replace("€", "").strip()) or (l.startswith("€") and _PRICE_IN.search(l)) \
                or (_PRICE_LABEL.search(l) and _PRICE_IN.search(l)):
            prices.append(parse_price(l))
        elif parse_promo(l).kind != "none" and len(l) < 40 and not _QTY.search(l):
            promo = promo or l
        elif l.endswith((":", "?")):
            continue                                   # labels en vragen ('Laagste prijs in de streek van:')
        elif prices and not _QTY.search(l):
            continue                                   # na de prijs volgen knoppen/uitleg; alleen hoeveelheden tellen nog
        elif len(l) < 120:
            title.append(l)
    prices = [p for p in prices if p]
    if not prices or not title:
        return None
    prijs = prices[0]
    if len(set(prices)) > 1:                            # doorgestreepte + nieuwe prijs
        hi, lo = max(prices), min(prices)
        prijs = hi
        if parse_promo(promo) is NO_PROMO or parse_promo(promo).kind == "none":
            promo = f"-{round((1 - lo / hi) * 100)}%"
        elif parse_promo(promo).kind not in ("percent", "amount"):
            prijs = prices[0]
    return RawListing(" ".join(dict.fromkeys(title)), prijs, promo, img, href, geldigheid=geldig)
