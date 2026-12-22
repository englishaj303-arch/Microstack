# MicroStack v0.4.3

[Česká verze](README.md)

Focus stacking (methods A/B/C), alignment, flat-field, 16-bit grid stitching of tiles, scale
calibration, `.mstack` projects, batch processing, retouching, preferences and a GUI (PySide6).

**Windows:** double-click `start.bat` (creates the environment, installs the libraries, starts the GUI).
Detailed guide and troubleshooting: `GUIDE.en.txt`. Environment check: `start.bat --check`.
**Language:** *Edit → Preferences → General → Jazyk / Language* (Czech / English, applied after a
restart); on the command line use `--lang cs|en`. The default language is Czech.

```
start.bat                        # Windows;  Linux/macOS: ./start.sh
pip install -e ".[dev]"          # manual install; GUI: pip install -e ".[gui]"
microstack ./data --mode folders --method C --out ./result --lang en
microstack ./data --grid 3x3 --overlap-rows 25 --overlap-cols 25 --order snake --flatfield auto
microstack ./data --sort-frames --memory-limit-mb 1500 --cache-dir D:/cache --save-project sample.mstack
microstack-gui                   # or: python -m microstack.gui.app
```

## Main features
- **Tone:** histogram, black/white point, gamma, contrast. Changes the display only, not saved data.
- **Auto-Grid:** `--grid auto` or *Detect the grid automatically*; estimates rows, columns, order
  and overlap, and handles incomplete rectangles.
- **Tiles:** manual shifting of mosaic tiles with live recomposition, stored in `.mstack`.
- **Folder watching:** *File → Watch folder (live capture)* (F8 next tile, F9 preview).
- **Depth:** height profile and shaded relief for method B outputs.
- **Retouching in projects:** brush strokes are replayed onto the output of the same name.
- **Multiband blending:** `--blend multiband` instead of the default `softmax`.

## Quality checks
```
pytest                       # tests (GUI tests need PySide6; QT_QPA_PLATFORM=offscreen)
python tests/gui_stub_smoke.py   # GUI smoke test against a stub Qt
ruff check .                 # configured in pyproject.toml (includes bandit "S" rules)
flake8                       # configured in .flake8
bandit -r microstack -c pyproject.toml
python tools_lint.py .       # offline substitute (standard library only)
```

## Modules
| Module | Contents |
|---|---|
| `files.py` | 8/16-bit load and save, size limits (file and header dimensions), validation |
| `atomic.py` | atomic writing through a unique temporary file, cleanup on error |
| `tasks.py` | `CancelToken`, `Cancelled`, progress reporting |
| `stream.py` | `FrameStore` (RAM or disk), `ListSource` |
| `align.py` | frame-by-frame ECC alignment, alignment matrices |
| `stacking.py` | methods A/B/C over a streamed source, source map |
| `strips.py` | strip-wise processing with overlap (C limited to 5 levels) |
| `retouch.py` | brush, source frames aligned to the canvas, undo/redo, masks |
| `settings.py` | preferences (`settings.json`), file name template |
| `flatfield.py` | vignetting correction: reference image / automatic estimate |
| `ordering.py` | `check_order` – proposes the frame order from sharpness |
| `grid.py` | grid stitching: phase correlation, global solution, blending |
| `autogrid.py` | estimates grid, order and overlap from tile contents |
| `depth.py` | height profile and hillshade from the depth map |
| `monitor.py` | camera folder watching |
| `stitching.py` | `cv2.Stitcher` (8 bit) as an alternative |
| `calibration.py` | objective profiles (JSON), two-point calibration, scale bar |
| `project.py` | `.mstack` file (ZIP + JSON) |
| `batch.py` | folder queue; one failed job does not stop the others |
| `i18n.py`, `i18n_en.py` | interface language: `tr()` and the English catalogue |
| `pipeline.py` | grouping, parallel tiles, cancellation, grid, saving |
| `gui/` | window, panels, dialogs, viewers (Qt; tested off-screen) |

## Known limitations
- GUI tests run with real PySide6 off-screen; behaviour on a particular system (dialogs, DPI)
  needs manual verification. `start.bat` is not covered by tests.
- Retouching: source frames are not available for a `cv2.Stitcher` mosaic; another output can be
  used as the source. Strokes are replayed onto the output of the same name; a stroke using
  another output is skipped while that output does not exist.
- Strips: method C is limited to 5 pyramid levels, so large images differ slightly from
  whole-image processing.
- Multiband blending is slower and needs more memory than softmax.
- Shifting tiles recomposes the whole mosaic; retouching is not carried over to the new output.
- Auto-Grid assumes equally sized tiles, tries overlaps of 10–60 % and fails on textureless images.
- Height from the depth map is relative (frame index); µm only when the Z step is entered.
- Tile positions are rounded to whole pixels. DPI is written to TIFF only. With `workers > 1`
  running tiles cannot be interrupted (the GUI uses 1).
- No multi-page TIFF, no EXIF/ICC. The scale bar label is ASCII ("um").
- A `.mstack` project rejects network (UNC) paths and non-image files.
- Calibration points cannot be clicked in the image; the distance in pixels is typed in.
- Free memory is not detected on macOS, so the check is skipped there.

## Licence
MIT (`LICENSE`). Library licences are listed in `THIRD_PARTY_NOTICES.en.txt`; PySide6/Qt is under
LGPL-3.0 / GPL, so mind the terms when redistributing with bundled libraries.
