"""Promotypes herkennen en doorrekenen.

Een Promo kan voor n stuks de totaalprijs berekenen. Zo is het eenheidsprijs-
verloop per hoeveelheid (1, 2, 3 ...) exact te vergelijken tussen warenhuizen.
"""
from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Promo:
    kind: str = "none"  # none | percent | amount | multibuy | nth | multifor
    a: float = 0.0
    b: float = 0.0
    label: str = "geen promo"

    @property
    def min_qty(self) -> int:
        if self.kind == "multibuy":
            return int(self.a + self.b)
        if self.kind in ("nth", "multifor"):
            return int(self.a)
        return 1

    def total(self, n: int, price: float) -> float:
        """Totaalprijs voor n verpakkingen met deze promo."""
        k = self.kind
        if k == "percent":
            return n * price * (1 - self.a / 100)
        if k == "amount":
            return n * max(price - self.a, 0.0)
        if k == "multibuy":  # a betaald + b gratis
            full, rem = divmod(n, int(self.a + self.b))
            return (full * self.a + min(rem, self.a)) * price
        if k == "nth":  # elke a-de verpakking krijgt b% korting
            return n * price - (n // int(self.a)) * price * self.b / 100
        if k == "multifor":  # a stuks voor b euro
            full, rem = divmod(n, int(self.a))
            return full * self.b + rem * price
        return n * price


NO_PROMO = Promo()
_NUM = r"(\d+(?:\.\d+)?)"


def parse_promo(text: str) -> Promo:
    """Herken een promotekst zoals '1+1 gratis', '2e aan halve prijs', '3 voor 2', '-25%'."""
    if not text:
        return NO_PROMO
    t = text.lower().replace(",", ".").strip()

    if m := re.search(r"(\d+)\s*\+\s*(\d+)", t):
        a, b = int(m[1]), int(m[2])
        return Promo("multibuy", a, b, f"{a}+{b} gratis")

    if m := re.search(r"\b(\d+)\s*(?:e|de|ste)(?:\b|(?=gratis|halve))(.*)", t):
        rest = m[2]
        if "gratis" in rest:
            pct = 100.0
        elif "halve" in rest:
            pct = 50.0
        elif p := re.search(_NUM + r"\s*%", rest):
            pct = float(p[1])
        else:
            pct = None
        if pct is not None:
            n = int(m[1])
            return Promo("nth", n, pct, f"{n}e aan -{pct:g}%")

    if m := re.search(r"(\d+)\s*voor\s*€?\s*" + _NUM, t):
        x, y = int(m[1]), float(m[2])
        if "€" in t or "euro" in t or "." in m[2] or y >= x:
            return Promo("multifor", x, y, f"{x} voor €{y:g}")
        return Promo("multibuy", y, x - y, f"{x} voor {y:g}")

    if m := re.search(_NUM + r"\s*%", t):
        return Promo("percent", float(m[1]), 0, f"-{float(m[1]):g}%")

    if ("€" in t or "euro" in t) and ("korting" in t or "-" in t):
        if m := re.search(_NUM, t):
            return Promo("amount", float(m[1]), 0, f"-€{float(m[1]):g}")

    return NO_PROMO
