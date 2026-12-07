# Promo Hunter

Zoekt producten (bv. Dash 30d/50d) bij meerdere warenhuizen, herkent het type promo, rekent om naar
eenheidsprijs (€/wasbeurt) en bepaalt vanaf welke hoeveelheid welk warenhuis het goedkoopst is.

## Installatie (Linux/Windows, Python >= 3.11, getest op 3.12)
    pip install -e ".[dev]"          # optioneel beeldherkenning: pip install -e ".[image]", OCR: pip install -e ".[ocr]"

## Gebruik (zoeken start altijd manueel)
    promo-hunter collect             # 1. verzamelt aanbiedingen (parallel per warenhuis) -> data/offers.json
    promo-hunter analyze             # 2. analyse pas nadat alles verzameld is
    promo-hunter demo                # synthetische voorbeelddata om de analyse te zien
    pytest

## Configuratie
- `config/products.json`: productcatalogus + aliassen voor afwijkende benamingen.
- `config/stores.json`: de 11 warenhuizen. Per warenhuis `search_url` (met `{q}`), CSS-`selectors`
  en/of `flyer_url` invullen. Zie `config/stores.example.json`.
  `flyer_url` mag een PDF (URL of pad) zijn, of een HTML-pagina: dan worden de PDF-links erop gelezen en de eerste
  promo-folder gebruikt (handig als de bestandsnaam wekelijks wijzigt, bv. Spegelaere `promotips_spegelaere_w49_final.pdf`).

## Architectuur
| Module | Taak |
|---|---|
| `promos.py` | promotekst -> `Promo` (1+1, 2e halve prijs, 3 voor 2, x voor €y, -%, -€) met `total(n, prijs)` |
| `matching.py` | ML-herkenning (scikit-learn TF-IDF char-n-grammen) + hoeveelheid als harde voorwaarde |
| `scrapers/` | `HtmlScraper` (Scrapy/parsel-selectors), `PdfScraper` (pypdf) |
| `collector.py` | threads per warenhuis, fouten per site geïsoleerd |
| `analysis.py` | pandas/numpy: prijscurve per aantal, omslagpunten tussen warenhuizen |
| `image_match.py` | optioneel Keras/TensorFlow-beeldherkenning (experimenteel) |

## Hoe het zoeken werkt (browser-crawler)
Alle warenhuizen worden met een echte Chromium-browser (Playwright) doorzocht; AH blokkeert gewone HTTP-aanvragen (403).
    pip install -e ".[browser]"
    playwright install chromium
    promo-hunter collect --debug            # bewaart per pagina tekst, html en screenshot in data/debug/<winkel>/
    promo-hunter collect --only Colruyt "Albert Heijn" --debug --headed   # met zichtbaar venster
Per warenhuis (`SiteCrawler`): cookiebanner wegklikken -> vaste `pages` afzoeken -> zoek-URL (`search_url` met `{q}`)
of de zoekbalk van de site gebruiken -> alle resultaatpagina's doorlopen (volgende-knop, 'meer laden', oneindig scrollen)
-> productkaartjes herkennen als het kleinste element met merk + prijs (dus zonder site-specifieke selectors).
Er wordt op **merk** ('dash') gezocht; het ML-model bepaalt daarna welk product het is (30d/50d, kleuren/wit).
Per winkel kan `headed: true` (zichtbare browser; Colruyt toont prijzen niet aan een headless browser) en
`delay` (seconden tussen pagina's, bv. de `crawl-delay: 5` uit Colruyts robots.txt) ingesteld worden.

**Bewaarde pagina's.** Een `pages`-item mag ook een lokaal `.html`-bestand of een map zijn (relatief aan de projectmap).
Handig als een site geautomatiseerd surfen blokkeert: open de pagina zelf in je browser, bewaar ze met Ctrl+S in
bv. `data/saved/colruyt/` en draai `collect`. De pagina wordt zonder scripts en zonder netwerk gelezen.
Voor Colruyt: open een Dash-product (bv. https://www.colruyt.be/nl/producten/13294), klik bij de actie op
"Toon alle producten" en bewaar die lijst; alle Dash-producten van de actie worden dan herkend.

**Automatische kopieën.** Elke live pagina die lukt wordt automatisch bewaard in `data/saved/<winkel>/auto/`.
Blokkeert de site bij een volgende run, dan wordt die kopie gelezen (max. 7 dagen oud; de log toont de ouderdom).
**Bot-controle in het venster.** Met een zichtbare browser (`headed: true` of `--headed`) wacht de crawler tot
120 s (`PROMO_ASSIST_WAIT`) zodat je de controle zelf in het venster oplost; daarna leest én bewaart hij de pagina
automatisch. De controle wordt nooit automatisch omzeild — zonder jouw actie blijft de pagina geblokkeerd.

Winkels zonder `pages` of `search_url` gebruiken de zoekbalk op de startpagina (getypt met echte toetsaanslagen).
Pop-ups worden eerst weggeklikt: cookiebanners (OneTrust, Usercentrics, ...), taalkeuze ("Nederlands") en winkelkeuze/sluiten-knoppen
in modale vensters (maximaal 4 rondes, elk element één keer). Meldt de site "geen resultaten", dan staat dat zo in het log.
Met `--debug` staan niet-herkende producten in het log, en in `data/debug` zie je wat de browser echt zag.

## OCR (tekst uit afbeeldingen)
Productfoto's en gescande PDF-pagina's worden met OCR gelezen (RapidOCR/ONNX, geen systeemsoftware nodig; `pip install -e ".[ocr]"`).
- **Websites** (`SiteCrawler`): als een kaartje geen hoeveelheid toont, wordt de productfoto via de browsercontext opgehaald en gelezen.
  Een losse getal-regel op de foto (de wasbeurt-badge, bv. "30") wordt "30 wasbeurten".
- **PDF-folders** (`PdfScraper`): pagina's zonder tekstlaag (alleen beeld) worden gerenderd (pypdfium2) en gelezen.
- Zonder de extra `ocr` werkt alles nog, alleen zonder afbeeldingstekst (de OCR-tests worden dan overgeslagen).
- De OCR-tekst telt mee bij de productherkenning (matcher) en de hoeveelheid; uitsluitwoorden gelden ook voor de OCR-tekst.
- Getest op de voorbeeldfoto's in `data/`: alle vier Dash-varianten (30d/50d, stralende kleuren/witter dan wit) worden goed herkend.
- **Albert Heijn**: `AhScraper` (kent de paginastructuur van ah.be) nu via de browser. Gevonden op 29/11/2026:
  *Dash Vloeibaar color wasmiddel bel* (30 stuks, €14,49, 1+1 gratis vanaf maandag) = stralende kleuren 30d en
  *Dash Vloeibaar original wasmiddel bel* = witter dan wit 30d. AH noemt producten anders: zie `aliassen` en
  `uitsluiten` (pods, poeder, ...) in `config/products.json`. Dash platinum is een eigen productlijn
  (`Dash platinum 30d`/`50d`), zodat platinum-promo's apart in de analyse verschijnen.
- Lidl, Aldi, Spar e.a. verkopen vaak geen wasmiddel online; daar zijn promo's meestal enkel in de folder te vinden.

## Beperkingen
- De crawler is getest met echte Chromium op een lokale nepwinkel (cookie- en taal-pop-up, zoekbalk, JavaScript, paginering,
  doorgestreepte prijs) en live tegen de echte sites. Sites kunnen bots blokkeren: omzeil dat niet,
  gebruik `--headed` en let op gebruiksvoorwaarden/robots.txt.
- **Bot-blokkades** worden herkend (`BlockedError` in `scrapers/browser.py`) en gelogd als `bron ... mislukt`, zodat ze
  niet als "geen promo's" lijken. Gezien in de praktijk: Colruyt (zoekpagina toont een bot-controle) en Albert Heijn
  ("Oeps, je verzoek is geblokkeerd" / Akamai "Access Denied"). Een geblokkeerde bron stopt de andere bronnen van dezelfde winkel niet (bv. de folder-PDF).
- Live-run (december 2026, week 49/50) per warenhuis:

  | Warenhuis | Bron | Resultaat |
  |---|---|---|
  | Aldi | zoek-URL | witter dan wit 30d €14,49 (geen promo); platinum 50d €24,99 1+1 gratis (04.12 - 11.12); poeder en pods uitgesloten |
  | Colruyt | productpagina (zichtbare browser) of bewaarde pagina | platinum zeebries 30d €14,99, 1+1 gratis, combineer naar keuze, 2/12 - 15/12 met XTRA |
  | Carrefour | zoek-URL + OCR | witter dan wit 30d €14,49, stralende kleuren 50d €22,29 (titels missen de variant: OCR van de verpakking) |
  | Delhaize | zoek-URL | 13 Dash-kaartjes, enkel pods/poeder/geurvarianten: 0 doelproducten |
  | Lidl, Jumbo | zoek-URL | site meldt geen Dash (niet in het online assortiment) |
  | Alvo, Spar, Spegelaere | promotiepagina's (+ folder-PDF met OCR voor Spegelaere) | geen Dash in promo deze week |
  | Albert Heijn, Okay | - | geblokkeerd door bot-bescherming (niet omzeild); gebruik bewaarde pagina's of een folder als `flyer_url` |
- Colruyt: enkel losse productpagina's worden getoond, en enkel in een zichtbare browser. Zoeken, categorieën, `/acties` en
  `/folders` tonen een bot-controle; na een tiental bezoeken wordt ook de productpagina geblokkeerd (tijdelijk).
- Carrefour toont een land-/taalkeuze die niet sluit (de server weigert de taalwissel met 403); de zoekpagina is wel leesbaar.
- `image_match.py` is niet getest.
