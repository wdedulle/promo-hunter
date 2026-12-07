"""Productherkenning met ML (TF-IDF op karakter-n-grammen + cosine similarity).

Winkels noemen hetzelfde product vaak anders ('Dash Wasmiddel Witter dan Wit 30 wasbeurten').
Karakter-n-grammen zijn tolerant voor typfouten, woordvolgorde en extra woorden.
De hoeveelheid (doses) wordt als harde voorwaarde gebruikt: 30d en 50d zijn andere producten.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from .units import parse_doses

_NOISE = {"wasmiddel", "vloeibaar", "wasproduct", "bel"}  # "bel" = AH-suffix voor Belgische variant


def normalize(text: str) -> str:
    t = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    t = re.sub(r"\d+\s*(?:d|wb|wasbeurten|wasbeurt|doses|dosis|stuks|toepassingen)\b", " ", t)
    t = re.sub(r"[^a-z0-9 ]+", " ", t)
    return " ".join(w for w in t.split() if w not in _NOISE)


@dataclass(frozen=True)
class ProductSpec:
    naam: str
    lijn: str       # genormaliseerde naam zonder hoeveelheid
    doses: int | None

    @classmethod
    def from_name(cls, naam: str) -> "ProductSpec":
        return cls(naam, normalize(naam), parse_doses(naam))


class ProductMatcher:
    def __init__(self, catalog: list[ProductSpec], aliases: dict[str, str] | None = None,
                 threshold: float = 0.55, exclude: set[str] | None = None):
        self.catalog = catalog
        self.threshold = threshold
        self.exclude = {e.lower() for e in (exclude or set())}  # varianten die we NIET willen (platinum, pods, ...)
        lines = sorted({p.lijn for p in catalog})
        docs, owners = list(lines), list(lines)
        for alias, naam in (aliases or {}).items():  # afwijkende benamingen
            docs.append(normalize(alias))
            owners.append(normalize(naam))
        self._owners = owners
        self._vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4))
        self._matrix = self._vec.fit_transform(docs)

    def match(self, titel: str, extra_text: str = "") -> tuple[ProductSpec, float] | None:
        text = f"{titel} {extra_text}"
        words = set(re.sub(r"[^a-z0-9]+", " ", unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()).split())
        sims = cosine_similarity(self._vec.transform([normalize(text)]), self._matrix)[0]
        best = int(sims.argmax())
        score = float(sims[best])
        if score < self.threshold:
            return None
        candidates = [p for p in self.catalog if p.lijn == self._owners[best]]
        lijn_words = set(self._owners[best].split())
        if (words & self.exclude) - lijn_words:
            return None
        doses = parse_doses(text)
        if doses is not None:
            candidates = [p for p in candidates if p.doses == doses]
        elif len(candidates) > 1:
            return None  # hoeveelheid onbekend en dubbelzinnig
        return (candidates[0], score) if candidates else None
