"""Headless browser (Playwright) en een crawler die site per site, pagina per pagina zoekt.

BrowserSession  : één Chromium-tab met helpers (consent, scrollen, volgende pagina, zoekbalk, debug-dump).
SiteCrawler     : zoekt een merk via (1) vaste pagina's, (2) zoek-URL of de zoekbalk van de site;
                  loopt alle resultaatpagina's af (volgende-knop / 'meer laden' / oneindig scrollen).
Productkaartjes worden DOM-onafhankelijk gevonden: het kleinste element dat het merk én een prijs bevat.

Installatie:  pip install -e ".[browser]"  &&  playwright install chromium
Omgevingsvariabelen: PROMO_HEADED=1 (zichtbaar venster), PROMO_DEBUG_DIR=pad (dump tekst/html/screenshot).
"""
from __future__ import annotations

import hashlib
import logging
import os
import re
import time
import urllib.parse
from pathlib import Path
from typing import Callable

from .. import ocr
from .base import RawListing, Scraper
from .pdf import extract_listings
from .tiles import listing_from_tile

log = logging.getLogger("promo_hunter")
UA_CHROME = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
             "Chrome/131.0.0.0 Safari/537.36")
# Overlays die de pagina bedekken (cookies, taalkeuze), in volgorde van voorkeur. Namen matchen als deeltekst.
_CONSENT = ("Alle cookies aanvaarden", "Alles accepteren", "Alle cookies accepteren", "Accepteer alles", "Aanvaarden",
            "Accepteren", "Accepteer", "Akkoord", "Toestaan")
_OVERLAY_LABELS = _CONSENT + ("Nederlands", "Sluiten")
_CLOSE = '[aria-label*="sluit" i], [aria-label*="close" i], button[class*="close" i], [class*="close" i][role=button]'
_NO_RESULTS = re.compile(r"geen resultaten|geen producten gevonden|niets gevonden|0 resultaten|aucun résultat", re.I)
# Markeert modale vensters: [role=dialog], een class als modal/popup/selector, of het vaste element midden op het scherm.
_REMOTE = re.compile(r"^https?://")  # bewaarde pagina's openen zonder netwerk
_MARK_OVERLAY_JS = """() => {
  document.querySelectorAll('[data-ph-overlay]').forEach(e => e.removeAttribute('data-ph-overlay'));
  const vis = e => { const r = e.getBoundingClientRect(); return r.width * r.height >= 0.05 * innerWidth * innerHeight &&
                                getComputedStyle(e).visibility !== 'hidden'; };
  const positioned = e => ['fixed', 'absolute'].includes(getComputedStyle(e).position);
  const re = /(modal|popup|dialog|overlay|selector|consent)/i;
  const found = [...document.querySelectorAll('[role=dialog], [aria-modal=true], [class], [id]')].filter(e =>
    e !== document.body && e !== document.documentElement && vis(e) &&
    (e.matches('[role=dialog], [aria-modal=true]') ||
     ((re.test(typeof e.className === 'string' ? e.className : '') || re.test(e.id)) && positioned(e))));
  let e = document.elementFromPoint(innerWidth / 2, innerHeight / 2);
  while (e && e !== document.body) {
    if (getComputedStyle(e).position === 'fixed') { found.push(e); break; }
    e = e.parentElement; }
  found.forEach(x => x.setAttribute('data-ph-overlay', '1'));
  return found.length > 0;
}"""
_SEARCH_BOX = ('input[type="search"], input[placeholder*="oek" i], input[name*="search" i], '
               'input[aria-label*="oek" i], input[id*="search" i], input[name*="query" i]')
_NEXT = ('a[rel="next"], [aria-label*="olgende" i], [aria-label*="next" i], button:has-text("Volgende"), '
         'a:has-text("Volgende"), button:has-text("Meer laden"), button:has-text("Toon meer"), '
         'button:has-text("Meer producten"), button:has-text("Laad meer"), [class*="pagination"] [class*="next"]')
_TILES_JS = """(brand) => {
  // prijs: '9,99' maar geen volume ('1,35L') of datumbereik ('04.12 - 11.12'), of euro's/centen apart ('14' + '99')
  const re = new RegExp(brand, 'i'),
        pr = /(?<![\\d.,]|[-–]\\s*)\\d+[,.]\\d{2}(?!\\d|\\s*(?:l|kg|g|ml|cl)\\b|\\s*[-–]\\s*\\d)|(?:^|\\n)€?\\s*\\d{1,3}\\n?[,.]?\\n?\\d{2}(?:\\n|$)/i;
  const bad = new Set(['SCRIPT', 'STYLE', 'NOSCRIPT', 'TEMPLATE']);
  const txt = e => {  // tekstknopen per regel, ook als de site inline-elementen gebruikt
    const w = document.createTreeWalker(e, NodeFilter.SHOW_TEXT,
      {acceptNode: n => bad.has(n.parentElement.tagName) ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT});
    const a = []; while (w.nextNode()) { const t = w.currentNode.textContent.trim(); if (t) a.push(t); }
    return a.join('\\n'); };
  const els = [...document.querySelectorAll('body *')].filter(e => {
    if (bad.has(e.tagName)) return false;
    const t = txt(e); return t.length < 600 && re.test(t) && pr.test(t); });
  const leaf = els.filter(e => !els.some(o => o !== e && e.contains(o)));
  return leaf.map(e => ({text: txt(e),
                         img: ([...e.querySelectorAll('img')].find(i => !/\\.svg(\\?|$)|icon|logo/i.test(i.src)) || {}).src || '',
                         href: ((e.closest('a') || e.querySelector('a')) || {}).href || ''}));
}"""


class BlockedError(RuntimeError):
    """De site toont een bot-/toegangsblokkade in plaats van producten."""


_BLOCK_TEXT = ("access denied", "je verzoek is geblokkeerd", "sorry voor de onderbreking van je sessie",
               "désolé d’avoir interrompu votre session", "désolé d'avoir interrompu votre session")
_BLOCK_HTML = ("sec-if-cpt-container", "scf-akamai-logo")  # Akamai bot-manager challenge


def check_blocked(text: str, html: str = "") -> None:
    low = (text or "").lower()
    if any(m in low for m in _BLOCK_TEXT) or any(m in (html or "") for m in _BLOCK_HTML):
        raise BlockedError("geblokkeerd door bot-bescherming van de site; gebruik de folder (flyer_url) "
                           "of probeer --headed met een lagere zoekfrequentie")


class BrowserSession:
    def __init__(self, label: str = "site", headless: bool | None = None, debug_dir: str | None = None):
        self.label = re.sub(r"\W+", "_", label)
        self.headless = (os.environ.get("PROMO_HEADED") != "1") if headless is None else headless
        d = debug_dir or os.environ.get("PROMO_DEBUG_DIR")
        self.debug_dir = Path(d) / self.label if d else None
        self._pw = self._browser = self.page = None
        self._saved = ""                # pad van de geopende bewaarde pagina
        self._n = 0

    # -- levenscyclus ------------------------------------------------------------------
    def _start(self):
        if self.page:
            return
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError('Playwright ontbreekt: pip install -e ".[browser]" && playwright install chromium') from exc
        self._pw = sync_playwright().start()  # elke thread eigen instantie
        self._browser = self._pw.chromium.launch(headless=self.headless)
        ctx = self._browser.new_context(locale="nl-BE", user_agent=UA_CHROME, viewport={"width": 1366, "height": 900})
        self.page = ctx.new_page()

    def close(self):
        for obj in (self._browser, self._pw):
            try:
                obj and (obj.close() if obj is self._browser else obj.stop())
            except Exception:
                pass
        self._pw = self._browser = self.page = None

    # -- navigatie ---------------------------------------------------------------------
    def _settle(self, ms: int = 8000):
        try:
            self.page.wait_for_load_state("networkidle", timeout=ms)
        except Exception:
            pass

    def _click(self, el, what: str, clicked: set) -> bool:
        if what in clicked or not el.is_visible():
            return False
        clicked.add(what)  # elk element hooguit één keer: knoppen blijven even zichtbaar tijdens het wegfaden
        log.debug("%s: overlay-klik %s", self.label, what)
        el.click(timeout=2000)
        try:
            el.wait_for(state="hidden", timeout=4000)
        except Exception:
            pass
        self._settle(4000)
        return True

    def _click_first(self, scope, roles, labels, clicked: set) -> bool:
        for label in labels:
            for role in roles:
                els = scope.get_by_role(role, name=label)
                try:
                    for i in range(min(els.count(), 3)):
                        if self._click(els.nth(i), f"{role}:{label}:{i}", clicked):
                            return True
                except Exception:
                    pass
        return False

    def _click_overlay(self, clicked: set) -> bool:
        if self._click_first(self.page, ("button",), _CONSENT, clicked):  # cookiebanners (ook onderaan de pagina)
            return True
        try:
            if not self.page.evaluate(_MARK_OVERLAY_JS):
                return False
        except Exception:
            return False
        # taalkeuze e.d. zijn vaak links; alleen binnen het modale venster klikken, niet in de header
        scope = self.page.locator("[data-ph-overlay]")
        if self._click_first(scope, ("button", "link"), _OVERLAY_LABELS, clicked):
            return True
        close = scope.locator(_CLOSE)  # laatste redmiddel: het kruisje
        try:
            for i in range(min(close.count(), 5)):
                if self._click(close.nth(i), f"close:{i}", clicked):
                    return True
        except Exception:
            pass
        return False

    def _consent(self):
        clicked: set = set()
        for _ in range(4):  # bv. Lidl: eerst cookies, daarna taalkeuze
            if not self._click_overlay(clicked):
                return

    def goto(self, url: str):
        self._start()
        if not url.startswith(("http://", "https://")):
            return self.open_saved(url)
        self._saved = ""
        self.page.goto(url, wait_until="domcontentloaded", timeout=45000)
        self._settle()
        self._consent()
        try:
            check_blocked(self.text(), self.html())
        except BlockedError:
            if not self._wait_for_user(url):
                raise

    def _wait_for_user(self, url: str) -> bool:
        """Zichtbare browser: de gebruiker lost de bot-controle zelf op in het venster; wij wachten en lezen dan verder.
        Er wordt niets omzeild: zonder menselijke actie blijft de pagina geblokkeerd."""
        wait = float(os.environ.get("PROMO_ASSIST_WAIT", "120"))
        if self.headless or wait <= 0:
            return False
        log.warning("%s: bot-controle in het browservenster - los ze daar zelf op (ik wacht max. %d s)", self.label, wait)
        deadline = time.monotonic() + wait
        while time.monotonic() < deadline:
            self.page.wait_for_timeout(2000)
            try:
                check_blocked(self.text(), self.html())
            except BlockedError:
                continue
            except Exception:
                continue                        # pagina is net aan het herladen
            if self.page.url.split("#")[0] != url.split("#")[0]:
                self.page.goto(url, wait_until="domcontentloaded", timeout=45000)
            self._settle()
            self._consent()
            check_blocked(self.text(), self.html())
            log.info("%s: controle opgelost, verder met %s", self.label, url)
            return True
        return False

    def save_html(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.html(), encoding="utf-8")

    def open_saved(self, path: str):
        """Een pagina die de gebruiker zelf in zijn browser bewaarde (Ctrl+S): zonder scripts en zonder netwerk."""
        self._start()
        file = Path(path[8:] if path.startswith("file:///") else path)
        html = re.sub(r"<script\b.*?</script>", "", file.read_text(encoding="utf-8", errors="ignore"), flags=re.S | re.I)
        html = f'<base href="{file.resolve().as_uri()}">' + html  # relatieve links/afbeeldingen ('..._files/') kloppen
        self.page.route(_REMOTE, lambda route: route.abort())
        try:
            self.page.set_content(html, wait_until="domcontentloaded", timeout=30000)
        finally:
            self.page.unroute(_REMOTE)
        self._saved = file.resolve().as_uri()
        check_blocked(self.text(), self.html())

    def scroll_to_end(self, max_rounds: int = 15):
        last, same = -1, 0
        for _ in range(max_rounds):
            h = self.page.evaluate("document.body.scrollHeight")
            same = same + 1 if h == last else 0
            if same >= 2:
                break
            last = h
            self.page.mouse.wheel(0, 4000)
            self.page.wait_for_timeout(600)

    def next_page(self) -> bool:
        loc = self.page.locator(_NEXT)
        for i in range(min(loc.count(), 4)):
            el = loc.nth(i)
            try:
                if el.is_visible() and el.is_enabled() and el.get_attribute("aria-disabled") != "true":
                    el.click(timeout=3000)
                    self._settle()
                    return True
            except Exception:
                continue
        return False

    def search(self, query: str) -> bool:
        loc = self.page.locator(_SEARCH_BOX)
        for i in range(min(loc.count(), 4)):
            el = loc.nth(i)
            try:
                if el.is_visible():
                    before = self.page.url
                    el.click(timeout=3000)
                    el.fill("")
                    el.press_sequentially(query, delay=60)  # echte toetsaanslagen: SPA's (Aldi) negeren fill()
                    el.press("Enter")
                    try:
                        self.page.wait_for_url(lambda u: u != before, timeout=8000)
                    except Exception:
                        pass                    # sommige sites tonen resultaten zonder nieuwe URL
                    self._settle()
                    check_blocked(self.text(), self.html())
                    return True
            except BlockedError:
                raise
            except Exception:
                continue
        return False

    # -- uitlezen ----------------------------------------------------------------------
    def text(self) -> str:
        return self.page.inner_text("body")

    def html(self) -> str:
        return self.page.content()

    def fetch_bytes(self, url: str) -> bytes:  # afbeelding via dezelfde browsercontext (cookies, headers)
        return self.page.request.get(url, timeout=20000).body()

    def tiles(self, brand: str) -> list[dict]:
        return self.page.evaluate(_TILES_JS, re.escape(brand))

    def url(self) -> str:
        return self._saved if self._saved and self.page.url == "about:blank" else self.page.url

    def dump(self, tag: str):
        if not self.debug_dir:
            return
        self.debug_dir.mkdir(parents=True, exist_ok=True)
        self._n += 1
        base = self.debug_dir / f"{self._n:02d}-{tag}"
        base.with_suffix(".txt").write_text(f"{self.page.url}\n\n{self.text()}", encoding="utf-8")
        base.with_suffix(".html").write_text(self.html(), encoding="utf-8")
        try:
            self.page.screenshot(path=str(base.with_suffix(".png")), full_page=True)
        except Exception:
            pass


class SiteCrawler(Scraper):
    """Zoekt een merk op een site: vaste pagina's, dan zoek-URL of zoekbalk; telkens alle resultaatpagina's."""

    def __init__(self, naam: str, home: str, pages: list[str] | None = None, search_url: str = "",
                 max_pages: int = 12, session_factory: Callable[[], BrowserSession] | None = None,
                 headed: bool = False, delay: float = 0.0):
        self.naam, self.home, self.pages, self.search_url, self.max_pages = naam, home, pages or [], search_url, max_pages
        self.bron = home
        self.delay = delay
        self._factory = session_factory or (lambda: BrowserSession(naam, headless=False if headed else None))
        save = os.environ.get("PROMO_SAVE_DIR")
        self.copy_dir = Path(save) / re.sub(r"\W+", "_", naam).lower() / "auto" if save else None
        self.max_copy_age_days = 7                  # promo's wisselen wekelijks: oudere kopieën niet gebruiken
        self._session: BrowserSession | None = None
        self._cache: dict[str, list[RawListing]] = {}
        self._ocr_cache: dict[str, str] = {}

    def close(self):
        if self._session:
            self._session.close()
            self._session = None

    def _ocr_image(self, s: BrowserSession, url: str) -> str:
        if url not in self._ocr_cache:
            try:
                absolute = urllib.parse.urljoin(s.url(), url)
                self._ocr_cache[url] = ocr.product_image_text(s.fetch_bytes(absolute))
            except Exception as exc:  # een kapotte afbeelding mag de crawl niet stoppen
                log.debug("%s: OCR mislukt voor %s: %s", self.naam, url, exc)
                self._ocr_cache[url] = ""
        return self._ocr_cache[url]

    def _harvest(self, s: BrowserSession, brand: str, tag: str, seen: set, out: list, save_as: str = "") -> bool:
        s.scroll_to_end()
        text = s.text()
        key = hashlib.md5(text.encode()).hexdigest()
        if key in seen:
            return False                      # zelfde pagina als eerder: stoppen
        seen.add(key)
        s.dump(tag)
        if save_as and self.copy_dir:         # kopie bewaren voor als de site later blokkeert
            try:
                s.save_html(self._copy_path(save_as))
            except OSError as exc:
                log.debug("%s: kopie bewaren mislukt: %s", self.naam, exc)
        found = [r for t in s.tiles(brand) if (r := listing_from_tile(t["text"], t["img"], t["href"]))]
        for r in found:
            r.url = r.url or s.url()
        if ocr.is_available():
            for r in found:  # productfoto lezen: variant (kleuren/wit) en hoeveelheid staan vaak alleen op de verpakking
                if r.afbeelding:
                    r.ocr_tekst = self._ocr_image(s, r.afbeelding)
        if not found:                         # terugval: tekstvenster rond merknaam
            found = extract_listings(text, brand)
        if not found and _NO_RESULTS.search(text):
            log.info("%s: %s -> site meldt geen resultaten voor %r (%s)", self.naam, tag, brand, s.url())
            return False                      # niet verder bladeren
        else:
            log.info("%s: %s -> %d kaartjes (%s)", self.naam, tag, len(found), s.url())
        out.extend(found)
        return True

    def _paginate(self, s, brand, tag, seen, out, save_as: str = ""):
        for n in range(1, self.max_pages + 1):
            if not self._harvest(s, brand, f"{tag}{n}", seen, out, save_as if n == 1 else "") or not s.next_page():
                break

    def _copy_path(self, url: str) -> Path:
        slug = re.sub(r"[^\w]+", "_", re.sub(r"^https?://(www\.)?", "", url)).strip("_")[:120]
        return self.copy_dir / f"{slug}.html"

    def _from_copy(self, s: BrowserSession, url: str, brand: str, seen: set, out: list) -> bool:
        """Site geblokkeerd: de laatste automatisch bewaarde kopie van deze pagina lezen (als ze recent genoeg is)."""
        path = self._copy_path(url) if self.copy_dir else None
        if not path or not path.is_file():
            return False
        age = (time.time() - path.stat().st_mtime) / 86400
        if age > self.max_copy_age_days:
            log.warning("%s: kopie van %s is %.0f dagen oud - niet gebruikt", self.naam, url, age)
            return False
        log.warning("%s: geblokkeerd; kopie van %.1f dagen oud gebruikt voor %s", self.naam, age, url)
        n = len(out)
        s.goto(str(path))
        self._harvest(s, brand, "kopie", seen, out)
        for r in out[n:]:
            if r.url.startswith("file:"):
                r.url = url                   # bron blijft de echte pagina
        return True

    def _page_steps(self) -> list[tuple[str, str]]:
        """URL's blijven URL's; een lokale map levert al zijn bewaarde .html-pagina's op."""
        steps = []
        for p in self.pages:
            if p.startswith(("http://", "https://")):
                steps.append((p, "pagina"))
            elif Path(p).is_dir():
                steps += [(str(f), "bewaard") for f in sorted(Path(p).glob("*.htm*"))]
            elif Path(p).is_file():
                steps.append((p, "bewaard"))
            else:
                log.debug("%s: bewaarde pagina's niet gevonden: %s", self.naam, p)
        return steps

    def _crawl(self, brand: str) -> list[RawListing]:
        self._session = self._session or self._factory()
        s, seen, out = self._session, set(), []
        steps = self._page_steps()
        if self.search_url:
            steps.append((self.search_url.format(q=urllib.parse.quote_plus(brand)), "zoek"))
        elif not self.pages:
            steps.append((self.home, "zoekbalk"))   # geen config: zoekbalk op de startpagina
        blocked = False
        for i, (url, tag) in enumerate(steps):
            live = url.startswith(("http://", "https://"))
            if live and blocked:
                if tag != "zoekbalk":
                    self._from_copy(s, url, brand, seen, out)  # site met rust laten; kopie lezen als die er is
                continue
            if i and self.delay and live:
                time.sleep(self.delay)              # crawl-delay van de site respecteren
            try:
                s.goto(url)
                if tag == "bewaard":
                    self._harvest(s, brand, tag, seen, out)
                elif tag != "zoekbalk":
                    self._paginate(s, brand, tag, seen, out, save_as=url)
                elif s.search(brand):
                    self._paginate(s, brand, "zoek", seen, out)
                else:
                    log.warning("%s: geen bruikbare zoekbalk op %s; stel search_url of pages in (config/stores.json)",
                                self.naam, self.home)
            except BlockedError:
                if not live:
                    log.warning("%s: bewaarde pagina toont een bot-controle: %s", self.naam, url)
                    continue
                blocked = True
                log.error("%s: geblokkeerd op %s; volgende pagina's van de site overgeslagen", self.naam, url)
                if tag != "zoekbalk":
                    self._from_copy(s, url, brand, seen, out)
        if blocked and not out:
            raise BlockedError("geblokkeerd door bot-bescherming van de site en geen recente kopie; draai met --headed "
                               "en los de controle op in het venster, of bewaar de pagina zelf (Ctrl+S) in data/saved/")
        uniq = {(r.titel, r.prijs, r.promo_tekst): r for r in out}
        return list(uniq.values())

    def search_query(self, query: str):  # alias voor leesbaarheid
        return self.search(query)

    def search(self, query: str) -> list[RawListing]:
        brand = query.split()[0]            # zoek op merk; het ML-model beslist welk product het is
        if brand not in self._cache:
            self._cache[brand] = self._crawl(brand)
        return self._cache[brand]
