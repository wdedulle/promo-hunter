"""Analysefase (pandas/numpy): eenheidsprijs per hoeveelheid en omslagpunten tussen warenhuizen."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .models import Offer


def offers_frame(offers: list[Offer]) -> pd.DataFrame:
    return pd.DataFrame([{
        "product": o.naam, "warenhuis": o.warenhuis, "prijs": o.prijs, "doses": o.doses,
        "promo": o.type_promo, "geldig": o.geldigheid, "eenheidsprijs": o.eenheidsprijs,
        "eenheidsprijs_met_promo": o.eenheidsprijs_met_promo, "afbeelding": o.afbeelding,
    } for o in offers])


def price_curve(offers: list[Offer], max_qty: int = 12) -> pd.DataFrame:
    """Eenheidsprijs (€/dosis) per warenhuis voor 1..max_qty verpakkingen, promo meegerekend."""
    qty = np.arange(1, max_qty + 1)
    data = {}
    for o in offers:
        col = o.warenhuis
        curve = np.array([o.promo.total(int(n), o.prijs) / (n * o.doses) for n in qty])
        # meerdere aanbiedingen in dezelfde winkel: neem per hoeveelheid de goedkoopste
        data[col] = np.minimum(data[col], curve) if col in data else curve
    return pd.DataFrame(data, index=pd.Index(qty, name="aantal"))


def best_by_quantity(offers: list[Offer], max_qty: int = 12) -> pd.DataFrame:
    curve = price_curve(offers, max_qty)
    return pd.DataFrame({"beste_warenhuis": curve.idxmin(axis=1), "eenheidsprijs": curve.min(axis=1)})


def switch_points(offers: list[Offer], max_qty: int = 12) -> pd.DataFrame:
    """Aaneengesloten hoeveelheidsbereiken waarin één warenhuis het goedkoopst is."""
    best = best_by_quantity(offers, max_qty)
    group = (best["beste_warenhuis"] != best["beste_warenhuis"].shift()).cumsum()
    rows = []
    for _, g in best.groupby(group):
        rows.append({"van_aantal": g.index.min(), "tot_aantal": g.index.max(),
                     "beste_warenhuis": g["beste_warenhuis"].iloc[0],
                     "eenheidsprijs_vanaf": g["eenheidsprijs"].iloc[0],
                     "eenheidsprijs_tot": g["eenheidsprijs"].iloc[-1]})
    return pd.DataFrame(rows)


def analyze(offers: list[Offer], max_qty: int = 12) -> dict[str, pd.DataFrame]:
    """Per product: omslagpunten. Pas aanroepen als alle warenhuizen zijn doorzocht."""
    by_product: dict[str, list[Offer]] = {}
    for o in offers:
        by_product.setdefault(o.naam, []).append(o)
    return {name: switch_points(group, max_qty) for name, group in sorted(by_product.items())}
