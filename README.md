# MicroStack v0.4.0

Focus stacking (metody A/B/C), zarovnání, flat-field, mřížkové skládání dlaždic v 16 bitech,
kalibrace měřítka, projekty `.mstack`, dávkové zpracování, retuš, předvolby a GUI (PySide6).

**Windows:** dvojklik na `start.bat` (vytvoří prostředí, nainstaluje knihovny, spustí GUI).
Podrobný návod a řešení problémů: `NAVOD.txt`. Kontrola prostředí: `start.bat --check`.

```
start.bat                        # Windows;  Linux/macOS: ./start.sh
pip install -e ".[dev]"          # ruční instalace; GUI: pip install -e ".[gui]"
microstack ./data --mode folders --method C --out ./vysledek
microstack ./data --grid 3x3 --overlap-rows 25 --overlap-cols 25 --order snake --flatfield auto
microstack ./data --sort-frames --memory-limit-mb 1500 --cache-dir D:/cache --save-project vzorek.mstack
microstack-gui                   # nebo: python -m microstack.gui.app
```

## Novinky ve verzi 0.2.0

- **Tón (živý náhled):** panel *Tone* s histogramem, černým/bílým bodem, gamou a kontrastem.
  Mění jen zobrazení; ukládaná data (16 bitů) zůstávají beze změny. Tlačítko *Auto*.
- **Auto-Grid:** `--grid auto` (CLI) nebo volba v panelu Rendering odhadne řádky, sloupce,
  pořadí (raster/snake) a překryv z fázové korelace sousedů; zvládá neúplné obdélníky
  (`GridSpec.cells`). Použitá mřížka se uloží do projektu.
- **Posun dlaždic:** panel *Tiles* – klik na dlaždici, šipky ±krok px, živé přeskládání.
  Posuny se ukládají do `.mstack` a použijí se při dalším renderu.
- **Live capture:** *File → Watch folder* sleduje složku kamery; nové snímky jdou do aktuální
  dlaždice (F8 = další dlaždice), po odmlce (nebo F9) se vyrenderuje náhled.
- **Multi-band prolnutí:** `--blend multiband` (Laplaceova pyramida) vs. `softmax`.
- **Depth:** panel *Depth* – profil podél úsečky (µm při zadaném kroku Z a kalibraci)
  a stínovaný reliéf (hillshade) pro výstupy metody B.
- **Retuše v projektu:** `.mstack` ukládá tahy štětce (JSON); po renderu se přehrají
  bezeztrátově na výstup stejného názvu.

## Kontrola kvality
```
pytest                       # testy (nebo: PYTHONPATH=.:tests python tests/test_review_fixes.py)
python tests/gui_stub_smoke.py   # smoke test GUI proti zástupnému Qt (Qt API neověřuje)
ruff check .                 # nastavení v pyproject.toml (zahrnuje pravidla bandit „S“)
flake8                       # nastavení v .flake8
bandit -r microstack -c pyproject.toml
python tools_lint.py .       # offline náhrada (jen stdlib)
```

## Moduly
| Modul | Obsah |
|---|---|
| `files.py` | načtení/uložení 8/16 bit, limity velikosti (soubor i rozměry z hlavičky), validace |
| `atomic.py` | atomický zápis přes unikátní dočasný soubor (`.part`), úklid při chybě |
| `tasks.py` | `CancelToken`, `Cancelled`, hlášení průběhu |
| `stream.py` | `FrameStore` (RAM nebo disk), `ListSource` |
| `align.py` | ECC zarovnání po snímcích (`align_stream`), matice zarovnání, `StoreSource` |
| `stacking.py` | metody A/B/C nad streamovaným zdrojem, source mapa |
| `strips.py` | zpracování stacku po pruzích s přesahem (A, B shodné s celoplošným; C s max. 5 úrovněmi) |
| `retouch.py` | štětec, zdrojové snímky zarovnané do plátna (i mozaiky), undo/redo, masky |
| `settings.py` | předvolby (`settings.json`), šablona názvu souboru |
| `flatfield.py` | korekce vinětace: referenční snímek / automatický odhad |
| `ordering.py` | `check_order` – návrh pořadí snímků (nejkratší cesta podle ostrosti) |
| `grid.py` | mřížkové skládání: fázová korelace, globální vyrovnání, prolnutí (softmax / multi-band) |
| `autogrid.py` | Auto-Grid: odhad mřížky, pořadí a překryvu z obsahu dlaždic |
| `depth.py` | výškový profil podél úsečky, hillshade z hloubkové mapy |
| `monitor.py` | sledování složky kamery (`FolderMonitor`, `LiveCapture`) |
| `stitching.py` | `cv2.Stitcher` (8 bitů) jako alternativa |
| `calibration.py` | profily objektivů (JSON), kalibrace dvěma body, měřítko |
| `project.py` | soubor `.mstack` (ZIP + JSON, bez rozbalování na disk) |
| `batch.py` | fronta složek, chyba jedné úlohy nezastaví ostatní |
| `pipeline.py` | seskupení, paralelní dlaždice, zrušení, mřížka, ukládání |
| `gui/` | `tile_pyramid.py` (NumPy, testováno); okno, panely, dialogy Preferences a Batch, náhled (Qt, **netestováno**) |

## Známá omezení
- **GUI nebylo spuštěno** (v prostředí vývoje není Qt); prošlo jen kontrolou syntaxe, lintem
  a smoke testem proti zástupnému modulu (ten ověřuje logiku okna včetně tahu štětcem, undo
  a redo nad skutečným jádrem, ne volání Qt). První spuštění může odhalit chyby.
- Retuš: zdrojové snímky nejdou pro mozaiku z `cv2.Stitcher` (bez pozic dlaždic); lze použít
  jiný výstup jako zdroj. Tahy retuše se přehrají po renderu na výstup stejného názvu; tah se
  zdrojem „jiný výstup“ se přeskočí, pokud ten výstup ještě neexistuje.
- Pruhy: u metody C se v pruhovém režimu omezuje počet úrovní pyramidy na 5, takže se výsledek
  od celoplošného u velkých obrazů mírně liší. Akumulátory jednoho pruhu jsou v RAM.
- Prolnutí mozaiky: výchozí je softmax vzdáleností; `multiband` je pomalejší a u velkých
  mozaik náročnější na RAM (pruh × počet pater pyramidy).
- Posun dlaždic přeskládá celou mozaiku na pozadí; u velmi velkých mozaik to trvá
  i vteřiny. Retuš původní mozaiky se do přeskládaného výstupu nepřenáší.
- Auto-Grid předpokládá stejně velké dlaždice a zkouší překryvy 10–60 %; na snímcích bez
  textury (hladké pozadí) selže a ohlásí, které dlaždice nemají souseda.
- Výška z hloubkové mapy je relativní (index snímku); v µm jen po zadání kroku Z.
- Pozice dlaždic se zaokrouhlují na celé pixely; fázová korelace je přesná asi na ±0,5 px.
- DPI se zapisuje jen do TIFF. Při více procesech (`workers > 1`) nejde přerušit již běžící dlaždice; GUI používá 1.
- Neumí vícestránkové TIFFy, neukládá EXIF/ICC. Štítek měřítka kreslený jádrem je ASCII („um“).
- Projekt `.mstack` odmítne síťové cesty (UNC, `\\server\...`) a soubory jiného typu než obrázek; snímky
  na síťovém disku musí být dostupné přes písmeno jednotky. Relativní cesty s `..` jsou povolené
  (snímky mohou ležet mimo složku projektu).
- Chybí: Folder monitor, ruční posun dlaždic v GUI, naklikání bodů kalibrace přímo v obrazu.
