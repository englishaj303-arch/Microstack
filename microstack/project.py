"""Soubor projektu .mstack (ZIP: project.json + volitelně masky retuší jako PNG).

Obrazová data se neukládají, jen odkazy na originály. Archiv se nikdy nerozbaluje na disk
(čtou se jen povolené položky do paměti), takže 'zip-slip' nehrozí; velikosti se hlídají.
"""
from __future__ import annotations

import json
import os
import re
import zipfile
from dataclasses import asdict, dataclass, field
from pathlib import Path

import cv2
import numpy as np

from .atomic import atomic_target
from .files import IMG_EXT
from .grid import MAX_TILES, GridSpec, check_offsets
from .i18n import tr
from .pipeline import StackConfig
from .retouch import strokes_from_json

SCHEMA = 1
MAX_JSON = 20 * 1024 * 1024
MAX_ARCHIVE_ENTRIES = 500
# Nastavení vázaná na konkrétní počítač se z projektu nepřebírají: cesta pro cache a limity
# paměti patří uživatelským předvolbám (jinak by cizí projekt určoval, kam se zapisuje).
_LOCAL_ONLY = frozenset({"cache_dir", "memory_limit_mb", "strip_rows"})
MAX_MASK_BYTES = 300 * 1024 * 1024
MAX_MASK_PIXELS = 1_000_000_000
_MASK_NAME = re.compile(r"^masks/[\w.\-]{1,100}\.png$")


class ProjectError(ValueError):
    pass


@dataclass
class FrameEntry:
    path: str
    enabled: bool = True
    warp: list | None = None            # matice zarovnání 2x3


@dataclass
class TileEntry:
    name: str
    row: int = 0
    col: int = 0
    frames: list[FrameEntry] = field(default_factory=list)


@dataclass
class OutputEntry:
    label: str
    method: str
    params: dict = field(default_factory=dict)


@dataclass
class RetouchEntry:
    output: str                          # název výstupu, ke kterému tahy patří
    strokes: list = field(default_factory=list)


@dataclass
class Project:
    schema: int = SCHEMA
    um_per_px: float | None = None
    calibration_profile: str | None = None
    config: dict = field(default_factory=dict)
    grid: dict | None = None
    tiles: list[TileEntry] = field(default_factory=list)
    outputs: list[OutputEntry] = field(default_factory=list)
    positions: list | None = None
    retouches: list[RetouchEntry] = field(default_factory=list)
    tile_offsets: dict | None = None     # ruční posuny dlaždic mozaiky {index: [dx, dy]}


def project_from_run(groups, cfg, grid=None, result=None, um_per_px=None,
                     profile=None) -> Project:
    """Sestaví projekt ze skupin snímků, nastavení a (volitelně) výsledku běhu."""
    if result is not None and getattr(result, "grid", None) is not None:
        grid = result.grid                  # u Auto-Grid skutečně použitá (odhadnutá) mřížka
    tiles = []
    for k, (name, files) in enumerate(groups.items()):
        r, c = (grid.cell(k) if grid is not None else (0, k))
        order = (result.frame_orders.get(name) if result else None) or list(range(len(files)))
        warps = result.frame_warps.get(name) if result else None
        frames = []
        for pos, idx in enumerate(order):
            warp = warps[pos].tolist() if warps is not None else None
            frames.append(FrameEntry(str(files[idx]), True, warp))
        tiles.append(TileEntry(name, r, c, frames))
    outputs = [OutputEntry(f"{cfg.method} {cfg.radius:g} {cfg.smoothing:g}", cfg.method,
                           cfg.method_params())]
    return Project(um_per_px=um_per_px, calibration_profile=profile, config=asdict(cfg),
                   grid=asdict(grid) if grid is not None else None, tiles=tiles,
                   outputs=outputs,
                   positions=result.positions.tolist()
                   if result is not None and result.positions is not None else None)


def project_from_state(all_groups, enabled, cfg, grid=None, used_groups=None, result=None,
                       um_per_px=None, profile=None, retouches=None,
                       tile_offsets=None, previous_warps=None) -> Project:
    """Projekt z aktuálního stavu GUI: všechny snímky s příznakem zaškrtnutí.

    all_groups: všechny snímky; enabled: {cesta: zaškrtnuto}; used_groups: skupiny, se kterými
    běžel výpočet (podle nich se přiřadí matice zarovnání z `result`).
    """
    # matice z dříve načteného projektu platí, dokud je nenahradí nový výpočet
    warp_by_path: dict[str, list] = dict(previous_warps or {})
    if result is not None and used_groups:
        for name, files in used_groups.items():
            order, warps = result.frame_orders.get(name), result.frame_warps.get(name)
            if order is None or warps is None:
                continue
            for pos, idx in enumerate(order):
                warp_by_path[str(files[idx])] = warps[pos].tolist()
    tiles = []
    for k, (name, files) in enumerate(all_groups.items()):
        r, c = grid.cell(k) if grid is not None else (0, k)
        frames = [FrameEntry(str(f), bool(enabled.get(str(f), True)), warp_by_path.get(str(f)))
                  for f in files]
        tiles.append(TileEntry(name, r, c, frames))
    outputs = [OutputEntry(f"{cfg.method} {cfg.radius:g} {cfg.smoothing:g}", cfg.method,
                           cfg.method_params())]
    positions = result.positions.tolist() \
        if result is not None and result.positions is not None else None
    return Project(um_per_px=um_per_px, calibration_profile=profile, config=asdict(cfg),
                   grid=asdict(grid) if grid is not None else None, tiles=tiles,
                   outputs=outputs, positions=positions,
                   retouches=[RetouchEntry(k, v) for k, v in (retouches or {}).items() if v],
                   tile_offsets={str(k): list(v) for k, v in (tile_offsets or {}).items()} or None)


def config_from_project(project: Project) -> tuple[StackConfig, GridSpec | None]:
    """Obnoví nastavení výpočtu a mřížku z projektu (neznámé klíče se ignorují)."""
    try:
        known = StackConfig.__dataclass_fields__
        values = {k: v for k, v in project.config.items() if k in known and k not in _LOCAL_ONLY}
        if values.get("flatfield_path"):
            values["flatfield_path"] = _check_image_path(str(values["flatfield_path"]))
        cfg = StackConfig(**values)
        grid = None
        if project.grid:
            gk = GridSpec.__dataclass_fields__
            grid = GridSpec(**{k: v for k, v in project.grid.items() if k in gk})
    except (TypeError, ValueError, OverflowError) as exc:
        raise ProjectError(tr("Nastavení v projektu je neplatné: {0}",
                              exc)) from exc
    return cfg, grid


def _rel(path: str, base: Path) -> str:
    try:
        return Path(os.path.relpath(path, base)).as_posix()
    except ValueError:                      # jiný disk (Windows)
        return path


def save_project_file(project: Project, path: str | Path,
                      masks: dict[str, np.ndarray] | None = None) -> None:
    path = Path(path)
    base = path.parent.resolve()
    data = asdict(project)
    for tile in data["tiles"]:
        for fr in tile["frames"]:
            fr["path"] = _rel(fr["path"], base)
    with atomic_target(path) as tmp, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("project.json", json.dumps(data, indent=1, ensure_ascii=False))
        for name, mask in (masks or {}).items():
            arc = f"masks/{name}.png"
            if not _MASK_NAME.match(arc):
                raise ProjectError(tr("Neplatný název masky {0!r}.",
                                      name))
            ok, buf = cv2.imencode(".png", mask.astype(np.uint8))
            if not ok:
                raise ProjectError(tr("Maska {0!r} se nepodařilo zakódovat.",
                                      name))
            zf.writestr(arc, buf.tobytes())


def _png_pixels(data: bytes) -> int:
    if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ProjectError(tr("Maska není platný PNG."))
    return int.from_bytes(data[16:20], "big") * int.from_bytes(data[20:24], "big")


def _check_image_path(raw_path: str) -> str:
    """Odmítne nebezpečné cesty dřív, než se cokoli otevře nebo přeloží (resolve by na
    síťové cestě mohl kontaktovat cizí server a na Windows prozradit přihlašovací hash)."""
    if "\x00" in raw_path or raw_path.startswith(("\\\\", "//")):
        raise ProjectError(tr("Síťové ani zařízení cesty nejsou v projektu povoleny: {0!r}.",
                              raw_path))
    if Path(raw_path).suffix.lower() not in IMG_EXT:
        raise ProjectError(tr("Nepodporovaný typ souboru v projektu: {0!r}.",
                              Path(raw_path).name))
    return raw_path


def _positions(raw, n_tiles: int) -> list | None:
    if raw is None:
        return None
    arr = np.asarray(raw, dtype=float)
    if arr.shape != (n_tiles, 2) or not np.all(np.isfinite(arr)):
        raise ProjectError(tr("Neplatné pozice dlaždic v projektu."))
    return arr.tolist()


def _frame(raw: dict) -> FrameEntry:
    warp = raw.get("warp")
    if warp is not None:
        arr = np.asarray(warp, dtype=float)
        if arr.shape != (2, 3) or not np.all(np.isfinite(arr)):
            raise ProjectError(tr("Neplatná matice zarovnání."))
    return FrameEntry(_check_image_path(str(raw["path"])), bool(raw.get("enabled", True)), warp)


def _validate(raw: dict) -> Project:
    try:
        if raw.get("schema") != SCHEMA:
            raise ProjectError(tr("Nepodporovaná verze projektu: {0!r}.",
                                  raw.get('schema')))
        um = raw.get("um_per_px")
        if um is not None and not (isinstance(um, (int, float)) and um > 0
                                   and np.isfinite(um)):
            raise ProjectError(tr("Neplatné um_per_px."))
        tiles = [TileEntry(str(t["name"]), int(t.get("row", 0)), int(t.get("col", 0)),
                           [_frame(f) for f in t["frames"]]) for t in raw["tiles"]]
        outputs = [OutputEntry(str(o["label"]), str(o["method"]), dict(o.get("params", {})))
                   for o in raw.get("outputs", [])]
        positions = _positions(raw.get("positions"), len(tiles))
        config, grid = raw.get("config", {}), raw.get("grid")
        profile = raw.get("calibration_profile")
        if not isinstance(config, dict) or not (grid is None or isinstance(grid, dict)):
            raise ProjectError(tr("Pole config a grid musí být objekty."))
        if profile is not None and not isinstance(profile, str):
            raise ProjectError(tr("calibration_profile musí být text."))
        retouches = [RetouchEntry(str(r["output"]), strokes_from_json(r.get("strokes", [])))
                     for r in raw.get("retouches", [])]
        offsets = raw.get("tile_offsets")
        if offsets is not None:
            pairs = dict(offsets)
            if any(not isinstance(v, list) or len(v) != 2 for v in pairs.values()):
                raise ProjectError(tr("Každý posun dlaždice musí mít přesně 2 souřadnice."))
            offsets = {str(int(k)): [float(v[0]), float(v[1])] for k, v in pairs.items()}
            try:
                check_offsets({int(k): (v[0], v[1]) for k, v in offsets.items()}, MAX_TILES)
            except ValueError as exc:
                raise ProjectError(tr("Neplatné ruční posuny dlaždic: {0}",
                                      exc)) from exc
        return Project(SCHEMA, um, profile, dict(config), grid, tiles, outputs, positions,
                       retouches, offsets)
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        if isinstance(exc, ProjectError):
            raise
        raise ProjectError(tr("Poškozený project.json: {0}", exc)) from exc


def load_project_file(path: str | Path) -> tuple[Project, dict[str, np.ndarray]]:
    """Vrací (projekt s absolutními cestami k obrázkům, masky)."""
    path = Path(path)
    try:
        zf = zipfile.ZipFile(path)
    except (OSError, zipfile.BadZipFile) as exc:
        raise ProjectError(tr("Nelze otevřít projekt: {0}", exc)) from exc
    with zf:
        entries = zf.infolist()
        if len(entries) > MAX_ARCHIVE_ENTRIES:
            raise ProjectError(tr("Archiv obsahuje příliš mnoho položek."))
        infos = {i.filename: i for i in entries}
        for name in infos:
            if name != "project.json" and not _MASK_NAME.match(name):
                raise ProjectError(tr("Nepovolená položka v archivu: {0!r}.",
                                      name))
        if "project.json" not in infos:
            raise ProjectError(tr("Archiv neobsahuje project.json."))
        if infos["project.json"].file_size > MAX_JSON:
            raise ProjectError(tr("project.json je příliš velký."))
        try:
            raw = json.loads(zf.read("project.json").decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            raise ProjectError(tr("Neplatný JSON: {0}", exc)) from exc
        project = _validate(raw)
        masks: dict[str, np.ndarray] = {}
        for name, info in infos.items():
            if name == "project.json":
                continue
            if info.file_size > MAX_MASK_BYTES:
                raise ProjectError(tr("Maska {0} je příliš velká.",
                                      name))
            data = zf.read(info)
            if _png_pixels(data) > MAX_MASK_PIXELS:
                raise ProjectError(tr("Maska {0} má příliš mnoho pixelů.",
                                      name))
            arr = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_GRAYSCALE)
            if arr is None:
                raise ProjectError(tr("Maska {0} nejde dekódovat.",
                                      name))
            masks[name[len("masks/"):-len(".png")]] = arr
    base = path.parent.resolve()
    for tile in project.tiles:
        for fr in tile.frames:
            p = Path(fr.path)
            fr.path = str(p if p.is_absolute() else (base / p).resolve())
    return project, masks


def missing_files(project: Project) -> list[str]:
    return [fr.path for t in project.tiles for fr in t.frames if not Path(fr.path).is_file()]
