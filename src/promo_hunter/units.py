"""Hoeveelheden herkennen: wasbeurten/doses ('30d', '50 wasbeurten')."""
from __future__ import annotations

import re

_DOSE = re.compile(r"(\d+)\s*(?:d\b|wb\b|wasbeurten|wasbeurt|doses|dosis|stuks|toepassingen)", re.I)


def parse_doses(text: str) -> int | None:
    m = _DOSE.search(text or "")
    return int(m[1]) if m else None


def parse_price(text: str) -> float | None:
    """'€ 12,99' / '12.99' / '12,-' -> 12.99"""
    m = re.search(r"(\d+)\s*[,.]\s*(\d{2})\b", text or "")
    if m:
        return float(f"{m[1]}.{m[2]}")
    m = re.search(r"(\d+)\s*[,.]-", text or "")
    return float(m[1]) if m else None
