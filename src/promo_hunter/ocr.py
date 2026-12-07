"""OCR (RapidOCR/ONNX, geen systeemsoftware nodig) voor productafbeeldingen en image-only PDF-pagina's.

Optioneel: zonder de extra ``ocr`` blijft alles werken, alleen zonder afbeeldingstekst.
"""
from __future__ import annotations

import io
import re
import threading

_local = threading.local()  # één OCR-engine per thread: de collector draait stores parallel
_BADGE = re.compile(r"^\s*(\d{1,3})\s*$")  # losse getallen op een verpakking, bv. de "30" of "50" van een badge


def is_available() -> bool:
    try:
        import rapidocr  # noqa: F401
        import PIL  # noqa: F401
        return True
    except ImportError:
        return False


def _engine():
    if not hasattr(_local, "engine"):
        from rapidocr import RapidOCR
        _local.engine = RapidOCR()
    return _local.engine


def _to_array(image: bytes):
    import numpy as np
    from PIL import Image
    rgb = np.array(Image.open(io.BytesIO(image)).convert("RGB"))
    return rgb[:, :, ::-1].copy()  # RapidOCR verwacht BGR


def _lines(result) -> list[str]:
    """Tekstvakken op leesvolgorde: eerst van boven naar beneden, dan van links naar rechts."""
    if not result or not result.txts:
        return []
    items = []
    for txt, box in zip(result.txts, result.boxes):
        ys = [float(p[1]) for p in box]
        xs = [float(p[0]) for p in box]
        items.append((sum(ys) / 4, max(ys) - min(ys) or 1.0, min(xs), txt))
    items.sort(key=lambda it: it[0])
    rows: list[dict] = []
    for cy, h, x, txt in items:  # vakken die (bijna) even hoog staan, horen op dezelfde regel
        if rows and abs(cy - rows[-1]["cy"]) < 0.5 * rows[-1]["h"]:
            rows[-1]["parts"].append((x, txt))
        else:
            rows.append({"cy": cy, "h": h, "parts": [(x, txt)]})
    return [" ".join(t for _, t in sorted(r["parts"])) for r in rows]


def ocr_text(image: bytes) -> str:
    """Alle leesbare tekst uit een afbeelding (bytes), regel voor regel."""
    result = _engine()(_to_array(image))
    return "\n".join(_lines(result))


def product_image_text(image: bytes) -> str:
    """Tekst van een productfoto. Een losse getal-regel is bijna altijd de wasbeurt-badge
    ("30" op de Dash-fles), dus die wordt "30 wasbeurten" zodat de hoeveelheid herkend wordt.
    Alleen voor productfoto's: in PDF-tekst zijn losse getallen prijsdelen."""
    out = []
    for line in ocr_text(image).splitlines():
        m = _BADGE.match(line)
        out.append(f"{m.group(1)} wasbeurten" if m else line)
    return "\n".join(out)


def ocr_pdf_pages(data: bytes, pages: list[int], scale: float = 2.0) -> dict[int, str]:
    """OCR van de opgegeven paginanummers (0-based) van een PDF, gerenderd via pypdfium2."""
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(data)
    try:
        out = {}
        for i in pages:
            img = doc[i].render(scale=scale).to_pil()
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            out[i] = ocr_text(buf.getvalue())
        return out
    finally:
        doc.close()
