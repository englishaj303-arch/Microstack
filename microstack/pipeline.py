"""Dvoustupňový pipeline: skupiny snímků -> (paralelně) align + stack -> stitch."""
from __future__ import annotations

import os
from concurrent.futures import ProcessPoolExecutor, as_completed
from concurrent.futures.process import BrokenProcessPool
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from .align import MOTIONS, StoreSource, align_stream, store_raw
from .autogrid import detect_grid
from .files import MAX_PIXELS, SAVE_EXT, list_images, load_image, natural_key, safe_name, save_image
from .flatfield import FlatField
from .grid import BLEND_MODES, GridLayout, GridSpec, stitch_grid
from .i18n import get_language, set_language, tr
from .ordering import check_order
from .stacking import METHODS, focus_stack_source
from .stitching import StitchError, stitch_tiles
from .stream import FrameStore
from .strips import MIN_ROWS, auto_strip_rows, focus_stack_strips
from .tasks import Cancelled, CancelToken, check, report, scaled

MAX_DEFAULT_WORKERS = 4  # každý proces drží svůj stack
FLATFIELD_MODES = ("off", "reference", "auto")
FLATFIELD_BG = ("bright", "dark")


@dataclass
class StackConfig:
    method: str = "C"                  # A / B / C
    radius: float = 8                  # A, B
    smoothing: float = 4               # A, B
    align: bool = True
    motion: str = "affine"             # translation / euclidean / affine
    max_shift: float = 0.05            # limit autoadjustment (podíl rozměru)
    max_scale: float = 0.10
    scale: float = 1.0                 # <1 = rychlý náhled
    out_bits: int = 16
    flatfield: str = "off"             # off / reference / auto
    flatfield_path: str | None = None  # snímek prázdného pozadí (režim reference)
    flatfield_bg: str = "bright"       # bright (procházející světlo) / dark (tmavé pozadí)
    blend: str = "softmax"             # prolnutí švů mozaiky: softmax / multiband (Laplace)
    sort_frames: bool = False          # automaticky seřadit snímky v dlaždici
    memory_limit_mb: int = 2000        # nad tímto odhadem se zarovnané snímky odkládají na disk
    cache_dir: str | None = None
    strip_rows: int | None = None      # None = automaticky podle limitu paměti, 0 = nikdy

    def __post_init__(self):
        if self.method.upper() not in METHODS:
            raise ValueError(tr("Neznámá metoda {0!r}.",
                                self.method))
        if self.motion not in MOTIONS:
            raise ValueError(tr("Neznámý typ pohybu {0!r}.",
                                self.motion))
        if not 0 < self.scale <= 1:
            raise ValueError(tr("scale musí být v intervalu (0, 1]."))
        if self.out_bits not in (8, 16):
            raise ValueError(tr("out_bits musí být 8 nebo 16."))
        if not (0 <= self.radius <= 1000 and 0 <= self.smoothing <= 1000):
            raise ValueError(tr("radius a smoothing musí být v rozsahu 0–1000."))
        if self.flatfield not in FLATFIELD_MODES:
            raise ValueError(tr("flatfield musí být jedno z {0}.",
                                FLATFIELD_MODES))
        if self.blend not in BLEND_MODES:
            raise ValueError(tr("blend musí být jedno z {0}.",
                                BLEND_MODES))
        if self.flatfield_bg not in FLATFIELD_BG:
            raise ValueError(tr("flatfield_bg musí být jedno z {0}.",
                                FLATFIELD_BG))
        if self.flatfield == "reference" and not self.flatfield_path:
            raise ValueError(tr("Režim flatfield=reference vyžaduje flatfield_path."))
        if self.memory_limit_mb < 1:
            raise ValueError(tr("memory_limit_mb musí být kladné."))
        if self.strip_rows is not None and self.strip_rows != 0 and self.strip_rows < MIN_ROWS:
            raise ValueError(tr("strip_rows musí být None, 0 nebo alespoň {0}.",
                                MIN_ROWS))

    def method_params(self) -> dict:
        if self.method.upper() == "C":
            return {}
        return {"radius": self.radius, "smoothing": self.smoothing}


@dataclass
class TileResult:
    name: str
    image: np.ndarray
    depth: np.ndarray | None
    source_map: np.ndarray | None
    warps: np.ndarray            # (n, 2, 3): souřadnice dlaždice -> souřadnice původního snímku
    order: list[int]             # pořadí použitých snímků (indexy do seznamu souborů)
    bits: int
    gains: np.ndarray            # zisk jasu použitý při zarovnání (jedna hodnota na snímek)


@dataclass
class ProjectResult:
    tiles: dict[str, np.ndarray] = field(default_factory=dict)
    depths: dict[str, np.ndarray] = field(default_factory=dict)
    source_maps: dict[str, np.ndarray] = field(default_factory=dict)
    frame_warps: dict[str, np.ndarray] = field(default_factory=dict)
    frame_orders: dict[str, list[int]] = field(default_factory=dict)
    frame_gains: dict[str, np.ndarray] = field(default_factory=dict)
    flatfield: FlatField | None = None
    mosaic: np.ndarray | None = None
    mosaic_bits: int = 8
    positions: np.ndarray | None = None   # celočíselné pozice dlaždic v plátně (jen mřížka)
    layout: GridLayout | None = None
    grid: GridSpec | None = None          # mřížka skutečně použitá (u auto = odhadnutá)
    grid_confidence: float | None = None  # u Auto-Grid: průměrná spolehlivost hran (0..1)
    grid_low_confidence: bool = False
    bits: int = 16
    errors: dict[str, str] = field(default_factory=dict)  # název dlaždice / "stitch" -> zpráva
    cancelled: bool = False


# ---------- seskupení snímků ----------
def groups_from_folders(root: str | Path) -> dict[str, list[Path]]:
    groups = {}
    for sub in sorted((p for p in Path(root).iterdir() if p.is_dir()), key=natural_key):
        files = list_images(sub)
        if files:
            groups[sub.name] = files
    return groups


def groups_by_count(folder: str | Path, per_group: int) -> dict[str, list[Path]]:
    if per_group < 1:
        raise ValueError(tr("per_group musí být alespoň 1."))
    files = list_images(folder)
    return {f"Tile_{i // per_group + 1}": files[i:i + per_group]
            for i in range(0, len(files), per_group)}


def groups_by_time_gap(folder: str | Path, gap_s: float = 3.0) -> dict[str, list[Path]]:
    """Nový blok začíná, když je mezera mezi časy souborů > gap_s (čas souboru; EXIF později)."""
    timed: list[tuple[float, Path]] = []
    for p in list_images(folder):
        try:
            timed.append((p.stat().st_mtime, p))
        except OSError:                        # soubor mezitím zmizel
            continue
    timed.sort(key=lambda item: item[0])
    groups: dict[str, list[Path]] = {}
    cur: list[Path] = []
    last = None
    for t, p in timed:
        if last is not None and t - last > gap_s:
            groups[f"Tile_{len(groups) + 1}"] = cur
            cur = []
        cur.append(p)
        last = t
    if cur:
        groups[f"Tile_{len(groups) + 1}"] = cur
    return groups


def build_groups(mode: str, src: str | Path, per_group: int = 10,
                 gap: float = 3.0) -> dict[str, list[Path]]:
    if mode == "folders":
        return groups_from_folders(src)
    if mode == "count":
        return groups_by_count(src, per_group)
    if mode == "gap":
        return groups_by_time_gap(src, gap)
    raise ValueError(tr("Neznámý režim seskupení {0!r}.", mode))


# ---------- korekce osvětlení ----------
def build_flatfield(groups: dict[str, list[Path]], cfg: StackConfig) -> FlatField | None:
    if cfg.flatfield == "off":
        return None
    if cfg.flatfield == "reference":
        return FlatField.from_reference(load_image(cfg.flatfield_path, cfg.scale)[0])
    mids = [files[len(files) // 2] for files in groups.values() if files]
    return FlatField.from_frames([load_image(f, cfg.scale)[0] for f in mids],
                                 mode=cfg.flatfield_bg)


# ---------- zpracování ----------
def _thumb(path: Path) -> np.ndarray:
    # zmenšení už při načtení (bez float32 kopie celého snímku); limit velikosti stejný jako
    # u plného načtení, jinak by řazení odmítlo snímky, které výpočet jinak zvládne
    return load_image(path, max_side=256, max_pixels=MAX_PIXELS)[0]


def process_group(args, progress=None, cancel=None) -> TileResult:
    """args = (název, soubory, StackConfig, FlatField | None)."""
    name, files, cfg, ff = args
    if not files:
        raise ValueError(tr("Skupina {0} neobsahuje žádné snímky.",
                            name))
    order = list(range(len(files)))
    if cfg.sort_frames and len(files) >= 3:
        order, _ = check_order([_thumb(f) for f in files])
    files = [files[i] for i in order]
    n = len(files)
    bits = [8]

    def load(i: int) -> np.ndarray:
        img, b = load_image(files[i], cfg.scale)
        bits[0] = max(bits[0], b)
        return ff.apply(img) if ff is not None else img

    ref_img = load(n // 2)
    h, w = ref_img.shape[:2]
    in_memory = n * h * w * 12 <= cfg.memory_limit_mb * 1_000_000
    split = 0.4 if cfg.align and n > 1 else 0.0
    gains = [1.0] * n
    with FrameStore(n, in_memory, cfg.cache_dir) as store:
        if split:
            warps = align_stream(
                lambda i: ref_img if i == n // 2 else load(i), n, store, cfg.motion,
                True, cfg.max_shift, cfg.max_scale, scaled(progress, 0.0, split), cancel,
                ref_img=ref_img, gains_out=gains)
        else:
            warps = store_raw(lambda i: ref_img if i == n // 2 else load(i), n, store,
                              scaled(progress, 0.0, 0.2), cancel)
            split = 0.2
        src = StoreSource(store, warps, (h, w))
        rows = cfg.strip_rows
        if rows is None:
            rows = auto_strip_rows((h, w), cfg.memory_limit_mb)
        elif rows == 0:
            rows = None
        sub = scaled(progress, split, 1 - split)
        if rows:
            res = focus_stack_strips(src, cfg.method, rows, cancel, sub, **cfg.method_params())
        else:
            res = focus_stack_source(src, cfg.method, cancel, sub, **cfg.method_params())
    return TileResult(name, res.image, res.depth, res.source_map, np.stack(warps),
                      order, bits[0], np.asarray(gains, np.float32))


_EXPECTED = (ValueError, OSError, MemoryError, cv2.error, BrokenProcessPool)


def run_project(groups: dict[str, list[Path]], cfg: StackConfig, workers: int | None = None,
                stitch: bool = True, progress=None, cancel: CancelToken | None = None,
                grid: GridSpec | None = None,
                manual_offsets: dict[int, tuple[float, float]] | None = None) -> ProjectResult:
    """Chyba jedné dlaždice nezastaví ostatní; uloží se do result.errors.

    progress(done, total, text); total je 1.0 (done = podíl hotové práce).
    Zrušení (cancel) při workers=1 přeruší i probíhající dlaždici; při více procesech se
    zruší jen dlaždice, které ještě nezačaly.
    """
    result = ProjectResult(bits=cfg.out_bits)
    if not groups:
        return result
    try:
        ff = build_flatfield(groups, cfg)
    except _EXPECTED as exc:
        result.errors["flatfield"] = str(exc)
        return result
    result.flatfield = ff
    jobs = [(n, f, cfg, ff) for n, f in groups.items()]
    total = len(jobs)
    workers = workers or min(total, max(1, (os.cpu_count() or 2) - 1), MAX_DEFAULT_WORKERS)
    done: dict[str, TileResult] = {}
    finished = 0

    def tile_progress(k: int, name: str):
        def inner(frac: float, _total: float, text: str = "") -> None:
            report(progress, (k + frac) * 0.9 / total, 1.0, f"{name}: {text}")
        return inner

    try:
        if workers == 1 or total == 1:
            for k, job in enumerate(jobs):
                check(cancel)
                try:
                    done[job[0]] = process_group(job, tile_progress(k, job[0]), cancel)
                except _EXPECTED as exc:
                    result.errors[job[0]] = str(exc)
        else:
            # bez `with`: jeho __exit__ volá shutdown(wait=True) a při storně by čekal na doběh
            pool = ProcessPoolExecutor(max_workers=workers, initializer=set_language,
                                       initargs=(get_language(),))
            try:
                futures = {pool.submit(process_group, j): j[0] for j in jobs}
                for fut in as_completed(futures):
                    check(cancel)
                    name = futures[fut]
                    try:
                        done[name] = fut.result()
                    except _EXPECTED as exc:
                        result.errors[name] = str(exc)
                    finished += 1
                    report(progress, finished * 0.9 / total, 1.0, name)
            except Cancelled:
                pool.shutdown(wait=False, cancel_futures=True)
                raise
            finally:
                pool.shutdown(wait=False)
    except Cancelled:
        result.cancelled = True

    for name in groups:  # pořadí podle zadání (důležité pro sešití)
        tile = done.get(name)
        if tile is None:
            continue
        result.tiles[name] = tile.image
        result.frame_warps[name] = tile.warps
        result.frame_orders[name] = tile.order
        result.frame_gains[name] = tile.gains
        if tile.depth is not None:
            result.depths[name] = tile.depth
        if tile.source_map is not None:
            result.source_maps[name] = tile.source_map
    if (stitch and len(result.tiles) > 1 and not result.errors and not result.cancelled):
        _stitch(result, cfg, grid, progress, cancel, manual_offsets)
    report(progress, 1.0, 1.0, tr("hotovo"))
    return result


def _stitch(result: ProjectResult, cfg: StackConfig, grid: GridSpec | None,
            progress, cancel, manual_offsets=None) -> None:
    tiles = list(result.tiles.values())
    try:
        if grid is not None:
            if grid.auto:                       # Auto-Grid: mřížku odhadnout z obsahu dlaždic
                found = detect_grid(tiles, cancel=cancel, progress=scaled(progress, 0.9, 0.04))
                grid = found.spec
                result.grid_confidence = found.confidence
                result.grid_low_confidence = found.low_confidence
            result.grid = grid
            gr = stitch_grid(tiles, grid, out_dtype="uint16" if cfg.out_bits == 16 else "float32",
                             cancel=cancel, progress=scaled(progress, 0.94, 0.06),
                             blend=cfg.blend, manual_offsets=manual_offsets)
            result.mosaic, result.positions, result.layout = gr.mosaic, gr.positions, gr.layout
            result.mosaic_bits = cfg.out_bits
        else:
            result.mosaic = stitch_tiles(tiles)   # cv2.Stitcher: jen 8 bitů
            result.mosaic_bits = 8
    except Cancelled:
        result.cancelled = True
    except (StitchError, ValueError) as exc:
        result.errors["stitch"] = str(exc)  # dlaždice zůstanou zachovány


def save_project(result: ProjectResult, out_dir: str | Path, ext: str = ".tif") -> None:
    if ext.lower() not in SAVE_EXT:
        raise ValueError(tr("Nepodporovaná přípona {0!r}.", ext))
    out = Path(out_dir)
    for name, img in result.tiles.items():
        save_image(out / "tiles" / f"{safe_name(name)}{ext}", img, result.bits)
    for name, d in result.depths.items():
        save_image(out / "depth" / f"{safe_name(name)}.png", np.repeat(d[..., None], 3, axis=2), 16)
    if result.mosaic is not None:
        save_image(out / f"mosaic{ext}", result.mosaic, result.mosaic_bits)
