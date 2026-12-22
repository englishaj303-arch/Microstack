# Mapa kódu MicroStack (stav 0.4.3)

**Otevírej jako první.** Po změně závislostí soubor aktualizuj. „→“ = importuje / závisí na.

## Vrstvy
```
gui/app → gui/main_window → gui/{panels, panels_ext, dialogs, viewpane, viewport, thumbs, ...}
                          ↘ jádro (pipeline, project, retouch, grid, ...)
cli → pipeline, grid, project, settings
jádro nikdy neimportuje gui; Qt je jen v gui/
```

## Jádro (`microstack/`)
| Soubor | Závisí na | Používá ho |
|---|---|---|
| `i18n.py` + `i18n_en.py` | nic | skoro všechny moduly (`tr`), app, cli, main_window, settings |
| `tasks.py` | – | dlouhé výpočty (průběh, storno) |
| `atomic.py`, `userdir.py`, `memory.py` | – / i18n | ukládání, log, kontrola RAM |
| `files.py` | atomic, memory | pipeline, flatfield, gui (náhledy) |
| `settings.py` | atomic, i18n | cli, app, main_window, dialogs |
| `stream.py` | – | align, stacking, strips, pipeline |
| `align.py` | stream | pipeline |
| `stacking.py` | stream, tasks | strips, pipeline |
| `strips.py` | stacking (`conf_threshold`, `smax_of`) | pipeline |
| `ordering.py` | – | pipeline |
| `grid.py` | memory, tasks | pipeline, autogrid, main_window (posun dlaždic) |
| `autogrid.py` | grid | pipeline |
| `pipeline.py` | téměř celé jádro | cli, batch, main_window |
| `project.py` | pipeline (StackConfig), retouch | main_window, cli, dialogs |
| `retouch.py` | files, stream | main_window, project |
| `calibration.py`, `depth.py`, `monitor.py`, `dropping.py`, `batch.py` | | main_window / dialogs |

## Vazby, které nejsou vidět z importů
- **Jazyk:** české texty jsou klíče `i18n_en.EN`. Nový text = `tr("…{0}", x)` + záznam v EN
  (hlídá `tests/test_v043_fixes.py`; neobalené texty test nepozná). Žádné f-stringy v `tr`.
  Konstanty modulu (`TABS`, `RESULT_HINT`, `INSTALL_HINT`, `_STATUS`, `USAGE`) se překládají až
  při použití. Jazyk se nastavuje jen při startu (app, main_window, cli) a předává se procesům
  v `pipeline` (`initializer=set_language`).
- `Settings.language` ↔ `dialogs.PreferencesDialog` ↔ `MainWindow` (hláška o restartu).
- **Názvy výstupů** jsou klíče retuší v `.mstack`. Přípona „(posun dlaždic)“ se překládá,
  `MainWindow._restore_retouch` proto hledá obě jazykové varianty (`i18n.variants`). Nová
  překládaná přípona v názvu výstupu to musí řešit také.
- `grid._STRIP_BYTES` je změřená spotřeba `compose_grid`; po změně prolnutí ji přeměř.
- `files.load_image(max_side=…)` má nižší limit pixelů; řazení snímků proto předává `max_pixels`.
- `method_b` i pruhy spoléhají na masky platnosti z `align`.
- `panels.TextScalePanel.current_um()` je jediný zdroj měřítka pro projekt a profil hloubky.
- `gui/safe.py`: texty z dat se zobrazují jako prostý text; tooltipy `<qt>…` nepatří do statusTip.
- Posun dlaždic: `MainWindow.tile_offsets` ↔ `panels_ext.TilesPanel` ↔ `grid.apply_offsets`;
  `_nudge_image/_nudge_layout` patří vždy jen k vybranému výstupu.

## Verze a soubory mimo balíček
- Verze: `microstack/__init__.py`, `pyproject.toml`, `README*.md`, `NAVOD.txt`, `GUIDE.en.txt`,
  `CHANGELOG*.txt`. Dokumentaci měň vždy v obou jazycích.
- `requirements.txt` ↔ `hash_zavislosti.py` ↔ `start.bat` (CRLF, jen ASCII) / `start.sh`.
- Kontrola: `QT_QPA_PLATFORM=offscreen pytest`, `ruff check .`, `flake8`, `python tools_lint.py`.
