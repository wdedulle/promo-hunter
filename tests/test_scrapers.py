from pathlib import Path

import pytest

from promo_hunter.matching import ProductMatcher, ProductSpec
from promo_hunter.scrapers import HtmlScraper
from promo_hunter.scrapers.pdf import PdfScraper, extract_listings

HTML = """<div class="p"><span class="t">Dash Witter dan Wit 50 wasbeurten</span>
<span class="pr">€ 14,99</span><span class="promo">1+1 gratis</span><img src="/a.png"></div>"""


def test_html():
    s = HtmlScraper("https://x.be/?q={q}", {"item": ".p", "titel": ".t", "prijs": ".pr", "promo": ".promo",
                                            "afbeelding": "img"}, "https://x.be", fetch=lambda url: HTML)
    r = s.search("dash")[0]
    assert r.prijs == 14.99 and r.promo_tekst == "1+1 gratis" and r.afbeelding == "https://x.be/a.png"


def test_pdf_text():
    text = "Brood\n1,99\nDASH\nStralende kleuren 30 wasbeurten\n2e aan halve prijs\n9,99\nAppels"
    r = extract_listings(text, "dash stralende kleuren")[0]
    assert r.prijs == 9.99 and "halve prijs" in r.promo_tekst


def test_flyer_links_from_page_prefer_promo_folder():
    html = '<a href="/s/traiteur_2026.pdf">x</a><a href="/s/promotips_w49.pdf">y</a><a href="/s/promotips_w48.pdf">z</a>'
    assert PdfScraper.pdf_links(html, "https://shop.be/promoties") == [
        "https://shop.be/s/promotips_w49.pdf", "https://shop.be/s/promotips_w48.pdf", "https://shop.be/s/traiteur_2026.pdf"]


SAMPLES = Path(__file__).resolve().parents[1] / "data"


@pytest.mark.parametrize("file, naam", [
    ("dash_stralende_kleuren_30d.jpg", "Dash stralende kleuren 30d"),
    ("dash_stralende_kleuren_50d.jpg", "Dash stralende kleuren 50d"),
    ("dash_witter_dan_wit_30d.jpg", "Dash witter dan wit 30d"),
    ("dash_witter_dan_wit_50d.jpg", "Dash witter dan wit 50d"),
])
def test_ocr_product_image_gives_right_product(file, naam):
    pytest.importorskip("rapidocr")
    from promo_hunter import ocr
    cat = [ProductSpec.from_name(n) for n in ("Dash stralende kleuren 30d", "Dash stralende kleuren 50d",
                                              "Dash witter dan wit 30d", "Dash witter dan wit 50d")]
    hit = ProductMatcher(cat).match("", ocr.product_image_text((SAMPLES / file).read_bytes()))
    assert hit and hit[0].naam == naam


def test_scanned_pdf_page_is_ocred(tmp_path):
    pytest.importorskip("rapidocr")
    pytest.importorskip("pypdfium2")
    from PIL import Image
    pdf = tmp_path / "folder.pdf"
    Image.open(SAMPLES / "dash_witter_dan_wit_50d.jpg").convert("RGB").save(pdf, "PDF")  # alleen beeld, geen tekstlaag
    text = PdfScraper(str(pdf))._load().upper()
    assert "DASH" in text and "WITTER" in text
