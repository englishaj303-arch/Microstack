# MicroStack v0.4.3

[English version](README.en.md)

Focus stacking (metody A/B/C), zarovnání, flat-field, mřížkové skládání dlaždic v 16 bitech,
kalibrace měřítka, projekty `.mstack`, dávkové zpracování, retuš, předvolby a GUI (PySide6).

**Windows:** dvojklik na `start.bat` (vytvoří prostředí, nainstaluje knihovny, spustí GUI).
Podrobný návod a řešení problémů: `NAVOD.txt`.
**Jazyk:** *Úpravy → Předvolby → Obecné → Jazyk / Language* (čeština / angličtina, platí po restartu);
v příkazové řádce `--lang cs|en`. Kontrola prostředí: `start.bat --check`.

```
start.bat                        # Windows;  Linux/macOS: ./start.sh
pip install -e ".[dev]"          # ruční instalace; GUI: pip install -e ".[gui]"
microstack ./data --mode folders --method C --out ./vysledek
microstack ./data --grid 3x3 --overlap-rows 25 --overlap-cols 25 --order snake --flatfield auto
microstack ./data --sort-frames --memory-limit-mb 1500 --cache-dir D:/cache --save-project vzorek.mstack
microstack-gui                   # nebo: python -m microstack.gui.app
```

## Hlavní funkce
- **Tón:** histogram, černý/bílý bod, gama, kontrast. Mění jen zobrazení, ukládaná data ne.
- **Auto-Grid:** `--grid auto` nebo *Zjistit mřížku automaticky*; odhadne řádky, sloupce,
  pořadí a překryv, zvládá neúplné obdélníky.
- **Dlaždice:** ruční posun dlaždic mozaiky s živým přeskládáním, ukládá se do `.mstack`.
- **Sledování složky:** *Soubor → Sledovat složku* (F8 další dlaždice, F9 náhled).
- **Hloubka:** výškový profil a stínovaný reliéf pro výstupy metody B.
- **Retuš v projektu:** tahy štětce se po renderu přehrají na výstup stejného názvu.
- **Multiband prolnutí:** `--blend multiband` místo výchozího `softmax`.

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
| `i18n.py`, `i18n_en.py` | jazyk rozhraní: `tr()` a anglický slovník |
| `pipeline.py` | seskupení, paralelní dlaždice, zrušení, mřížka, ukládání |
| `gui/` | `tile_pyramid.py` (NumPy, testováno); okno, panely, dialogy Preferences a Batch, náhled (Qt; testováno bez zobrazení) |

## Známá omezení
- GUI testy běží se skutečným PySide6 bez zobrazení (`QT_QPA_PLATFORM=offscreen`); chování
  na konkrétním systému (dialogy, DPI) je potřeba ověřit ručně. `start.bat` není pokryt testy.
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
- Chybí: naklikání dvou kalibračních bodů přímo v obrazu (v Předvolbách se vzdálenost v pixelech
  zadává číslem).
- Odhad volné paměti na macOS není k dispozici; kontrola se tam neprovede.

## Licence

MicroStack je šířen pod licencí MIT (soubor `LICENSE`). Licence použitých knihoven
(numpy, OpenCV, tifffile, imagecodecs, PySide6) jsou v `THIRD_PARTY_NOTICES.txt`; PySide6/Qt je
pod LGPL-3.0 / GPL, proto je třeba věnovat pozornost podmínkám při šíření bez přibalených
knihoven i s nimi.
