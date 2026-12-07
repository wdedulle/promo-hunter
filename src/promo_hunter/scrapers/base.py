from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class RawListing:
    titel: str
    prijs: float
    promo_tekst: str = ""
    afbeelding: str = ""
    url: str = ""
    hoeveelheid: str = ""   # bv. "30 stuks"
    geldigheid: str = ""
    ocr_tekst: str = ""     # tekst uit de productafbeelding (OCR), aanvulling op titel


class Scraper(ABC):
    bron: str = ""

    def close(self) -> None:  # browsersessies afsluiten
        pass

    @abstractmethod
    def search(self, query: str) -> list[RawListing]: ...
