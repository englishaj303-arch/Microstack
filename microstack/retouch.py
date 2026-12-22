"""Jádro retuše (bez Qt): štětec, zdrojové snímky zarovnané do plátna, undo/redo.

Plátno je výsledek (dlaždice nebo mozaika) jako float32 nebo uint16 pole; retuš ho mění
na místě. Zdrojové snímky se transformují do souřadnic plátna maticí zarovnání snímku
a pozicí dlaždice, takže sedí přesně pod štětcem i na sešité mozaice.
"""
from __future__ import annotations

import math
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from .files import load_image
from .i18n import tr

MAX_STROKES = 20_000
MAX_STROKE_POINTS = 50_000
MAX_TOTAL_POINTS = 500_000        # součet bodů všech tahů v projektu
MAX_COORD = 1_000_000.0           # největší povolená souřadnice bodu tahu (px)


@dataclass
class Brush:
    size: float = 60.0        # průměr v pixelech plátna
    hardness: float = 0.5     # 0..1
    tolerance: float = 1.0    # 0..1; 1 = bez omezení podle barvy
    brightness: float = 0.0   # -1..1 (zdroj se násobí 1 + brightness)

    def __post_init__(self):
        if not 1 <= self.size <= 20_000:
            raise ValueError(tr("Velikost štětce musí být 1–20 000 px."))
        if not (0 <= self.hardness <= 1 and 0 < self.tolerance <= 1
                and -1 <= self.brightness <= 1):
            raise ValueError(tr("Neplatné parametry štětce."))


def _clip_segment(p0: tuple[float, float], p1: tuple[float, float], w: int, h: int,
                  margin: float) -> tuple[float, float] | None:
    """Úsek parametru t∈<0,1> úsečky p0–p1 uvnitř obdélníku plátna rozšířeného o `margin`
    (Liang–Barsky); None, pokud úsečka plátno vůbec neprotíná."""
    t0, t1 = 0.0, 1.0
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    for p, q in ((-dx, p0[0] + margin), (dx, w + margin - p0[0]),
                 (-dy, p0[1] + margin), (dy, h + margin - p0[1])):
        if p == 0:
            if q < 0:
                return None
            continue
        t = q / p
        if p < 0:
            t0 = max(t0, t)
        else:
            t1 = min(t1, t)
        if t0 > t1:
            return None
    return t0, t1


def brush_alpha(brush: Brush, shape: tuple[int, int], center: tuple[float, float]) -> np.ndarray:
    """Průhlednost štětce (1 uvnitř tvrdého jádra, lineární útlum k okraji)."""
    h, w = shape
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)
    r = np.hypot(xs - center[0], ys - center[1])
    radius = brush.size / 2.0
    inner = radius * brush.hardness
    return np.clip((radius - r) / max(radius - inner, 1e-6), 0.0, 1.0).astype(np.float32)


@dataclass
class TileGeometry:
    name: str
    x: int
    y: int
    h: int
    w: int
    paths: list[Path]            # snímky v pořadí, v jakém se zpracovaly
    warps: np.ndarray            # (n, 2, 3): souřadnice dlaždice -> souřadnice snímku
    gains: np.ndarray            # (n,): zisk jasu použitý při zarovnání


class RetouchContext:
    """Zdrojové snímky všech dlaždic plátna, zarovnané do souřadnic plátna."""

    def __init__(self, tiles: dict[str, TileGeometry], loader, cache_size: int = 3):
        if cache_size < 1:
            raise ValueError(tr("cache_size musí být alespoň 1."))
        self.tiles = tiles
        self._loader = loader
        self._cache: OrderedDict = OrderedDict()
        self._cache_size = cache_size

    def tile_at(self, x: float, y: float) -> str | None:
        """Dlaždice pod bodem; v překryvu ta, od jejíhož okraje je bod nejdál (váha prolnutí)."""
        best, best_d = None, -1.0
        for name, g in self.tiles.items():
            lx, ly = x - g.x, y - g.y
            if 0 <= lx < g.w and 0 <= ly < g.h:
                d = min(lx + 1, g.w - lx, ly + 1, g.h - ly)
                if d > best_d:
                    best, best_d = name, d
        return best

    def frame_names(self, tile: str) -> list[str]:
        return [p.name for p in self.tiles[tile].paths]

    def _frame(self, tile: str, idx: int) -> np.ndarray:
        key = (tile, idx)
        if key in self._cache:
            self._cache.move_to_end(key)
            return self._cache[key]
        g = self.tiles[tile]
        img = np.clip(self._loader(g.paths[idx]) * float(g.gains[idx]), 0, 1).astype(np.float32)
        self._cache[key] = img
        while len(self._cache) > self._cache_size:
            self._cache.popitem(last=False)
        return img

    def patch(self, tile: str, idx: int, x0: int, y0: int, x1: int, y1: int
              ) -> tuple[np.ndarray, np.ndarray]:
        """Obdélník <x0,x1) × <y0,y1) plátna ze snímku `idx` dlaždice; (výřez, platnost)."""
        g = self.tiles[tile]
        src = self._frame(tile, idx)
        m = g.warps[idx].astype(np.float64)
        shifted = m.copy()
        shifted[:, 2] = m[:, :2] @ np.array([x0 - g.x, y0 - g.y], np.float64) + m[:, 2]
        size = (x1 - x0, y1 - y0)
        flags = cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP
        patch = cv2.warpAffine(src, shifted, size, flags=flags, borderMode=cv2.BORDER_REFLECT)
        ones = np.ones(src.shape[:2], np.float32)
        valid = cv2.warpAffine(ones, shifted, size, flags=flags, borderMode=cv2.BORDER_CONSTANT)
        return patch, (valid > 0.99).astype(np.float32)


def context_from_result(result, used_groups: dict[str, list[Path]], cfg,
                        only: str | None = None) -> RetouchContext | None:
    """Sestaví kontext z výsledku běhu. only=<název> = výstup je jedna dlaždice (pozice 0, 0).

    Pro mozaiku bez pozic (cv2.Stitcher) vrací None: retuš zdrojovými snímky tam není
    možná, protože neznáme transformace dlaždic.
    """
    names = list(result.tiles)
    if only is None and len(names) > 1 and (
            result.positions is None or len(result.positions) != len(names)):
        return None
    flat = result.flatfield

    def loader(path) -> np.ndarray:
        img, _ = load_image(path, cfg.scale)
        return flat.apply(img) if flat is not None else img

    tiles: dict[str, TileGeometry] = {}
    for k, name in enumerate(names):
        if only is not None and name != only:
            continue
        if name not in result.frame_warps or name not in used_groups:
            continue
        h, w = result.tiles[name].shape[:2]
        x, y = (0, 0) if only is not None or result.positions is None \
            else (int(result.positions[k][0]), int(result.positions[k][1]))
        order = result.frame_orders[name]
        paths = [Path(used_groups[name][i]) for i in order]
        tiles[name] = TileGeometry(name, x, y, h, w, paths, result.frame_warps[name],
                                   result.frame_gains[name])
    return RetouchContext(tiles, loader) if tiles else None


@dataclass
class SourceRef:
    tile: str | None = None            # None = dlaždice pod štětcem
    frame: int = 0                     # index snímku v dlaždici
    image: np.ndarray | None = None    # jiný výstup stejné velikosti jako plátno
    output: str | None = None          # jeho název (jen pro záznam tahů a pozdější přehrání)


def _to_float(a: np.ndarray) -> np.ndarray:
    if a.dtype == np.uint16:
        return a.astype(np.float32) / 65535.0
    return a.astype(np.float32, copy=False)


def _from_float(a: np.ndarray, dtype) -> np.ndarray:
    a = np.clip(a, 0, 1)
    return (a * 65535 + 0.5).astype(np.uint16) if dtype == np.uint16 else a.astype(np.float32)


def source_map_to_rgb(source_map: np.ndarray, n: int) -> np.ndarray:
    """Barevné zobrazení source mapy (index snímku -> barva) jako uint8 RGB."""
    gray = (source_map.astype(np.float32) * 255.0 / max(n - 1, 1)).clip(0, 255).astype(np.uint8)
    return cv2.cvtColor(cv2.applyColorMap(gray, cv2.COLORMAP_JET), cv2.COLOR_BGR2RGB)


def depth_to_rgb(depth: np.ndarray) -> np.ndarray:
    gray = (np.clip(depth, 0, 1) * 255 + 0.5).astype(np.uint8)
    return np.repeat(gray[..., None], 3, axis=2)


@dataclass
class _Stamp:
    x0: int
    y0: int
    pixels: np.ndarray
    mask: np.ndarray


class RetouchSession:
    """Malování do plátna s undo/redo; vrací změněný obdélník (x0, y0, x1, y1) pro překreslení."""

    def __init__(self, canvas: np.ndarray, context: RetouchContext | None = None,
                 max_undo: int = 50, max_undo_bytes: int = 512 * 1024 * 1024):
        if canvas.ndim != 3 or canvas.dtype not in (np.float32, np.uint16):
            raise ValueError(tr("Plátno musí být pole (h, w, 3) typu float32 nebo uint16."))
        self.canvas = canvas
        self.context = context
        self.mask: np.ndarray | None = None
        self._undo: list[list[_Stamp]] = []
        self._redo: list[list[_Stamp]] = []
        self.strokes: list[dict] = []          # záznam platných tahů (pro uložení do projektu)
        self._redo_strokes: list[dict] = []
        self._rec: dict | None = None
        self._current: list[_Stamp] | None = None
        self._last: tuple[float, float] | None = None
        self._max_undo, self._max_bytes = max_undo, max_undo_bytes

    def _ensure_mask(self) -> np.ndarray:
        if self.mask is None:
            self.mask = np.zeros(self.canvas.shape[:2], np.uint8)
        return self.mask

    # ----- tah štětcem -----
    def begin_stroke(self) -> None:
        self._current = []
        self._rec = None
        self._last = None

    def stroke_to(self, x: float, y: float, brush: Brush, source: SourceRef,
                  spacing: float = 0.2) -> tuple[int, int, int, int] | None:
        """Razítkuje podél úsečky z minulého bodu (rozestup = spacing × velikost štětce)."""
        if self._current is None:
            self.begin_stroke()
        if not (math.isfinite(x) and math.isfinite(y)):
            raise ValueError(tr("Souřadnice tahu musí být konečná čísla."))
        x, y = round(float(x), 2), round(float(y), 2)       # přehrání musí dát stejný výsledek
        if self._rec is None:
            self._rec = {"brush": {"size": brush.size, "hardness": brush.hardness,
                                   "tolerance": brush.tolerance, "brightness": brush.brightness},
                         "source": {"tile": source.tile, "frame": source.frame,
                                    "output": source.output},
                         "points": []}
        if len(self._rec["points"]) < MAX_STROKE_POINTS:
            self._rec["points"].append([x, y])
        points = [(x, y)]
        if self._last is not None:
            dist = math.hypot(x - self._last[0], y - self._last[1])
            step = max(1.0, spacing * brush.size)
            count = int(dist // step)
            h, w = self.canvas.shape[:2]
            # razítkuje se jen úsek úsečky, který zasahuje do plátna (jinak by velmi vzdálené
            # body vytvořily miliardy zbytečných razítek); polohy razítek zůstávají stejné
            span = _clip_segment(self._last, (x, y), w, h, brush.size / 2.0 + 2.0)
            lo = hi = 0
            if span is not None:
                lo = max(1, math.ceil(span[0] * (count + 1)))
                hi = min(count, math.floor(span[1] * (count + 1)))
            points = [(self._last[0] + (x - self._last[0]) * (i / (count + 1)),
                       self._last[1] + (y - self._last[1]) * (i / (count + 1)))
                      for i in range(lo, hi + 1)] + [(x, y)]
        self._last = (x, y)
        rect = None
        for px, py in points:
            r = self.stamp(px, py, brush, source)
            if r is not None:
                rect = r if rect is None else (min(rect[0], r[0]), min(rect[1], r[1]),
                                               max(rect[2], r[2]), max(rect[3], r[3]))
        return rect

    def stamp(self, x: float, y: float, brush: Brush, source: SourceRef
              ) -> tuple[int, int, int, int] | None:
        h, w = self.canvas.shape[:2]
        radius = brush.size / 2.0
        x0, y0 = max(0, math.floor(x - radius) - 1), max(0, math.floor(y - radius) - 1)
        x1, y1 = min(w, math.ceil(x + radius) + 2), min(h, math.ceil(y + radius) + 2)
        if x1 <= x0 or y1 <= y0:
            return None
        if source.image is not None:
            if source.image.shape != self.canvas.shape:
                raise ValueError(tr("Zdrojový výstup má jiný rozměr než plátno."))
            patch = _to_float(source.image[y0:y1, x0:x1])
            valid = np.ones(patch.shape[:2], np.float32)
        else:
            if self.context is None:
                raise ValueError(tr("Retuš zdrojovými snímky není pro tento výstup dostupná."))
            tile = source.tile or self.context.tile_at(x, y)
            if tile is None:
                return None
            patch, valid = self.context.patch(tile, source.frame, x0, y0, x1, y1)
        cur = _to_float(self.canvas[y0:y1, x0:x1])
        alpha = brush_alpha(brush, (y1 - y0, x1 - x0), (x - x0, y - y0)) * valid
        if brush.brightness:
            patch = np.clip(patch * (1.0 + brush.brightness), 0, 1)
        if brush.tolerance < 1.0:
            diff = np.abs(patch - cur).max(axis=2)
            alpha = alpha * np.clip(1.0 - (diff - brush.tolerance) / 0.05, 0.0, 1.0)
        if self._current is None:
            self.begin_stroke()
        mask = self._ensure_mask()
        self._current.append(_Stamp(x0, y0, self.canvas[y0:y1, x0:x1].copy(),
                                    mask[y0:y1, x0:x1].copy()))
        new = cur * (1.0 - alpha[..., None]) + patch * alpha[..., None]
        self.canvas[y0:y1, x0:x1] = _from_float(new, self.canvas.dtype)
        mask[y0:y1, x0:x1] = np.maximum(mask[y0:y1, x0:x1], (alpha * 255 + 0.5).astype(np.uint8))
        return x0, y0, x1, y1

    def end_stroke(self) -> None:
        if self._current:
            self._undo.append(self._current)
            self._redo.clear()
            self._redo_strokes.clear()
            if self._rec is not None:
                self.strokes.append(self._rec)
            self._trim()
        self._rec = None
        self._current = None
        self._last = None

    def abort_stroke(self) -> None:
        """Vrátí změny rozdělaného tahu; historie Zpět/Znovu zůstane beze změny."""
        if self._current:
            self._swap(self._current[::-1])
        self._rec = None
        self._current = None
        self._last = None

    def _trim(self) -> None:
        def size(stroke: list[_Stamp]) -> int:
            return sum(s.pixels.nbytes + s.mask.nbytes for s in stroke)

        while len(self._undo) > self._max_undo or (
                len(self._undo) > 1 and sum(size(s) for s in self._undo) > self._max_bytes):
            self._undo.pop(0)

    # ----- undo / redo -----
    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    def _swap(self, stamps: list[_Stamp]) -> tuple[list[_Stamp], tuple[int, int, int, int]]:
        mask = self._ensure_mask()
        out, rect = [], None
        for s in stamps:
            y1, x1 = s.y0 + s.pixels.shape[0], s.x0 + s.pixels.shape[1]
            now = _Stamp(s.x0, s.y0, self.canvas[s.y0:y1, s.x0:x1].copy(),
                         mask[s.y0:y1, s.x0:x1].copy())
            self.canvas[s.y0:y1, s.x0:x1] = s.pixels
            mask[s.y0:y1, s.x0:x1] = s.mask
            out.append(now)
            r = (s.x0, s.y0, x1, y1)
            rect = r if rect is None else (min(rect[0], r[0]), min(rect[1], r[1]),
                                           max(rect[2], r[2]), max(rect[3], r[3]))
        return out, rect

    def undo(self) -> tuple[int, int, int, int] | None:
        if not self._undo:
            return None
        stroke = self._undo.pop()
        swapped, rect = self._swap(stroke[::-1])
        self._redo.append(swapped[::-1])
        if self.strokes:
            self._redo_strokes.append(self.strokes.pop())
        return rect

    def redo(self) -> tuple[int, int, int, int] | None:
        if not self._redo:
            return None
        stroke = self._redo.pop()
        swapped, rect = self._swap(stroke)
        self._undo.append(swapped)
        if self._redo_strokes:
            self.strokes.append(self._redo_strokes.pop())
        return rect


def strokes_from_json(raw) -> list[dict]:
    """Zkontroluje seznam tahů načtený z projektu (omezí počty, ověří štětec a souřadnice)."""
    if not isinstance(raw, list) or len(raw) > MAX_STROKES:
        raise ValueError(tr("Neplatný záznam retuše."))
    out = []
    total = 0
    for item in raw:
        try:
            b, src, pts = item["brush"], item.get("source", {}), item["points"]
            Brush(float(b["size"]), float(b["hardness"]), float(b["tolerance"]),
                  float(b["brightness"]))
            arr = np.asarray(pts, dtype=float)
            if (arr.ndim != 2 or arr.shape[1] != 2 or not 1 <= len(arr) <= MAX_STROKE_POINTS
                    or not np.all(np.isfinite(arr)) or np.abs(arr).max() > MAX_COORD):
                raise ValueError(tr("body tahu"))
            total += len(arr)
            if total > MAX_TOTAL_POINTS:
                raise ValueError(tr("příliš mnoho bodů retuše v projektu"))
            tile, frame, output = src.get("tile"), int(src.get("frame", 0)), src.get("output")
            if frame < 0 or not (tile is None or isinstance(tile, str)) \
                    or not (output is None or isinstance(output, str)):
                raise ValueError(tr("zdroj tahu"))
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            raise ValueError(tr("Neplatný tah retuše: {0}",
                                exc)) from exc
        keys = ("size", "hardness", "tolerance", "brightness")
        out.append({"brush": {k: float(b[k]) for k in keys},
                    "source": {"tile": tile, "frame": frame, "output": output},
                    "points": arr.tolist()})
    return out


def replay_strokes(session: RetouchSession, strokes: list[dict], resolve_output=None
                   ) -> tuple[int, int, tuple[int, int, int, int] | None]:
    """Přehraje uložené tahy na `session`; vrací (použito, přeskočeno, změněný obdélník).

    resolve_output(název) -> pole jiného výstupu (zdroj „z jiného výstupu“) nebo None.
    Tah se přeskočí, pokud jeho zdroj není k dispozici nebo se nehodí na toto plátno.
    """
    applied = skipped = 0
    rect = None
    for st in strokes:
        b, src = st["brush"], st["source"]
        brush = Brush(b["size"], b["hardness"], b["tolerance"], b["brightness"])
        image = None
        if src.get("output"):
            image = resolve_output(src["output"]) if resolve_output else None
            if image is None or image.shape != session.canvas.shape:
                skipped += 1
                continue
        ref = SourceRef(src.get("tile"), int(src.get("frame", 0)), image, src.get("output"))
        try:
            session.begin_stroke()
            for x, y in st["points"]:
                r = session.stroke_to(x, y, brush, ref)
                if r is not None:
                    rect = r if rect is None else (min(rect[0], r[0]), min(rect[1], r[1]),
                                                   max(rect[2], r[2]), max(rect[3], r[3]))
            session.end_stroke()
            applied += 1
        except (ValueError, IndexError, KeyError, OSError, cv2.error):
            session.abort_stroke()          # polovičatý tah se neukládá
            skipped += 1
    return applied, skipped, rect
