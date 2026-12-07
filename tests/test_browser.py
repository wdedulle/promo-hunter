"""Echte Chromium-test tegen een lokale nepwinkel: zoekbalk, met JavaScript gerenderde kaartjes, paginering."""
import functools
import http.server
import threading

import pytest

from promo_hunter.collector import collect_store
from promo_hunter.matching import ProductMatcher, ProductSpec
from promo_hunter.models import Warenhuis
from promo_hunter.scrapers import SiteCrawler
from promo_hunter.scrapers.tiles import listing_from_tile

pytest.importorskip("playwright")

SITE = {
    "index.html": """<meta charset="utf-8"><body><h1>Nepwinkel</h1><input type="search" placeholder="Zoek producten">
<div id=cookie style="position:fixed;inset:0;background:#0008"><button>Weigeren</button><button>Aanvaarden</button></div>
<script>
document.querySelector('#cookie button:last-child').onclick=()=>{document.getElementById('cookie').remove();
 document.body.insertAdjacentHTML('beforeend',`<div class="lang-popup-modal" style="position:absolute;inset:0;background:#fff">
 <a href="#" onclick="this.parentNode.remove();return false">FRANÇAIS</a> <a href="#" onclick="this.parentNode.remove();return false">NEDERLANDS</a></div>`)};
document.querySelector('input').addEventListener('keydown',e=>{if(e.key==='Enter')location='/r1.html'})</script></body>""",
    "r1.html": """<meta charset="utf-8"><body><div id=a></div><a rel="next" href="/r2.html">Volgende</a><script>
const items=[['Persil Gel 30 wasbeurten','€ 9,99',''],
 ['Dash Vloeibaar Stralende kleuren 30 wasbeurten','€ 8,49','2e aan halve prijs'],
 ['Dash Vloeibaar platinum kleur 30 wasbeurten','€ 12,99','']];
document.getElementById('a').innerHTML=items.map(i=>`<div class=tile><span>${i[0]}</span><b>${i[2]}</b>
<i>${i[1]}</i><small>€ 0,28 / wasbeurt</small></div>`).join('');</script></body>""",
    "r2.html": """<meta charset="utf-8"><body><div id=a></div><script>
document.getElementById('a').innerHTML=`<div class=tile><span>Dash Witter dan wit 50 wasbeurten</span>
<s>€ 14,99</s><i>€ 11,99</i></div>`;</script></body>""",
}


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    root = tmp_path_factory.mktemp("site")
    for name, html in SITE.items():
        (root / name).write_text(html, encoding="utf-8")
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(root))
    handler.log_message = lambda *a, **k: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def test_crawler_search_box_pagination_js(site, tmp_path, monkeypatch):
    monkeypatch.setenv("PROMO_DEBUG_DIR", str(tmp_path))
    cat = [ProductSpec.from_name(n) for n in ("Dash stralende kleuren 30d", "Dash witter dan wit 50d")]
    crawler = SiteCrawler("Nep", site + "/index.html")
    offers = collect_store(Warenhuis("Nep", site), cat, ProductMatcher(cat, exclude={"platinum"}), [crawler])
    got = {o.naam: o for o in offers}
    assert set(got) == {"Dash stralende kleuren 30d", "Dash witter dan wit 50d"}   # platinum + Persil genegeerd
    assert got["Dash stralende kleuren 30d"].prijs == 8.49                          # niet de €0,28/wasbeurt
    assert got["Dash stralende kleuren 30d"].promo.kind == "nth"
    w = got["Dash witter dan wit 50d"]                                              # pagina 2 via 'Volgende'
    assert w.prijs == 14.99 and w.promo.kind == "percent" and round(w.eenheidsprijs_met_promo, 3) == 0.24
    assert list((tmp_path / "Nep").glob("*.png"))                                   # debug-dump aanwezig


def test_tile_parser():
    r = listing_from_tile("Dash Vloeibaar\n30 wasbeurten\n1+1 gratis\n€ 14,49\n€ 0,48 / wasbeurt")
    assert (r.titel, r.prijs, r.promo_tekst) == ("Dash Vloeibaar 30 wasbeurten", 14.49, "1+1 gratis")


def test_tile_parser_split_prices():
    r = listing_from_tile("Dash\nWasmiddel\nKleuren\n1,35L\n€\n9\n75")              # Delhaize: euro's/centen apart
    assert (r.titel, r.prijs) == ("Dash Wasmiddel Kleuren 1,35L", 9.75)
    r = listing_from_tile("Dash Wit 30 Wasbeurten\nPrijs: € 14,49\n14\n49\n€ 0,48 per wasbeurt")  # Jumbo
    assert (r.titel, r.prijs) == ("Dash Wit 30 Wasbeurten", 14.49)
    r = listing_from_tile("DASH®\nVloeibaar wasmiddel original\n14.49\n30 wasbeurten, 1.35 l\nper wasbeurt\n=\n0.48\nper l = 10.73")  # Aldi
    assert (r.prijs, r.promo_tekst) == (14.49, "")                                 # geen nep '-97%'
    r = listing_from_tile("04.12 - 11.12\nDASH®\nVloeibaar wasmiddel platinum\n1+1 gratis\n24.99\n49.98\n2 x 50 wasbeurten")
    assert (r.prijs, r.promo_tekst, r.geldigheid) == (24.99, "1+1 gratis", "04.12 - 11.12")  # datum is geen prijs


def test_tile_parser_colruyt_product_page():
    r = listing_from_tile("Dash\nDASH platinum zeebries 30d\n1,35L\nLaagste prijs in de streek van:\nColruyt Halle\n14\n,\n99"
                          "\n/\nst\n0,50/st\n1+1 GRATIS\n+ 2 st\nOf combineer naar keuze\n"
                          "Geldig van 2/12/26 t.e.m. 15/12/26 met XTRA\nToevoegen\nErgens een lagere prijs gezien?")
    assert (r.prijs, r.promo_tekst) == (14.99, "1+1 GRATIS")
    assert r.titel == "Dash DASH platinum zeebries 30d 1,35L Colruyt Halle"         # geen knoppen/uitleg
    assert r.geldigheid == "Geldig van 2/12/26 t.e.m. 15/12/26 met XTRA"


def test_saved_pages_folder(tmp_path):
    (tmp_path / "dash.html").write_text(
        '<meta charset="utf-8"><body><div class=p><h1>DASH stralende kleuren 50d</h1><img src="https://example.invalid/a.png">'
        '<span>22</span><span>,</span><span>29</span><span>/</span><span>st</span><b>-25%</b></div>'
        "<script>document.body.innerHTML=''</script></body>", encoding="utf-8")   # script mag de pagina niet wissen
    cat = [ProductSpec.from_name("Dash stralende kleuren 50d")]
    offers = collect_store(Warenhuis("Nep", "https://nep.invalid"), cat, ProductMatcher(cat),
                           [SiteCrawler("Nep", "https://nep.invalid", [str(tmp_path)])])
    assert [(o.naam, o.prijs, o.promo.kind) for o in offers] == [("Dash stralende kleuren 50d", 22.29, "percent")]
    assert offers[0].bron.startswith("file:")


def test_auto_copy_used_when_blocked(tmp_path, monkeypatch):
    web, saved = tmp_path / "web", tmp_path / "saved"
    web.mkdir()
    page = web / "p.html"
    page.write_text('<meta charset="utf-8"><body><div class=p><h1>DASH stralende kleuren 50d</h1>'
                    "<span>€ 22,29</span><b>1+1 gratis</b></div></body>", encoding="utf-8")
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(web))
    handler.log_message = lambda *a, **k: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}/p.html"
    monkeypatch.setenv("PROMO_SAVE_DIR", str(saved))
    cat = [ProductSpec.from_name("Dash stralende kleuren 50d")]

    def run():
        return collect_store(Warenhuis("Nep", url), cat, ProductMatcher(cat), [SiteCrawler("Nep", url, [url])])
    try:
        assert [o.prijs for o in run()] == [22.29]
        assert len(list((saved / "nep" / "auto").glob("*.html"))) == 1            # kopie automatisch bewaard
        page.write_text("<body>Sorry voor de onderbreking van je sessie</body>", encoding="utf-8")
        offers = run()                                                             # site blokkeert nu
        assert [(o.prijs, o.promo.kind, o.bron) for o in offers] == [(22.29, "multibuy", url)]
    finally:
        srv.shutdown()
