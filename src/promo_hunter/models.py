from __future__ import annotations

from dataclasses import asdict, dataclass, field

from .promos import NO_PROMO, Promo


@dataclass
class Warenhuis:
    naam: str
    url: str
    search_url: str = ""          # bv. https://site/zoek?q={q}
    flyer_url: str = ""           # URL of pad naar promo-pdf
    selectors: dict = field(default_factory=dict)  # CSS selectors voor HtmlScraper
    kind: str = "html"            # html | ah | browser
    pages: list = field(default_factory=list)  # vaste pagina's: URL's of lokaal opgeslagen .html-bestanden
    headed: bool = False          # browser zichtbaar openen (sommige sites tonen prijzen niet aan headless browsers)
    delay: float = 0.0            # seconden tussen pagina's (crawl-delay uit robots.txt)


@dataclass
class Offer:
    """Eén gevonden aanbieding van een catalogusproduct bij een warenhuis."""
    warenhuis: str
    naam: str                     # naam uit de catalogus (bv. 'Dash stralende kleuren 30d')
    titel: str                    # titel zoals op de site/folder
    prijs: float                  # prijs per verpakking
    doses: int
    promo: Promo = NO_PROMO
    afbeelding: str = ""
    bron: str = ""
    geldigheid: str = ""          # bv. "vanaf maandag"

    @property
    def eenheidsprijs(self) -> float:
        return self.prijs / self.doses

    @property
    def eenheidsprijs_met_promo(self) -> float:
        n = self.promo.min_qty
        return self.promo.total(n, self.prijs) / (n * self.doses)

    @property
    def type_promo(self) -> str:
        return self.promo.label

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Offer":
        d = dict(d)
        d["promo"] = Promo(**d["promo"])
        return cls(**d)
