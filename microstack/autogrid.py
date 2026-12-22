"""Auto-Grid: z neuspořádaných dlaždic odhadne řádky, sloupce, pořadí snímání a překryv.

Postup: každá dvojice dlaždic se zkusí přiložit ve čtyřech směrech (vpravo, vlevo, dolů,
nahoru) při několika překryvech; fázová korelace (grid.estimate_pair) dá spolehlivost.
Z nejlepších hran se jako maximální kostra grafu sousednosti přiřadí dlaždicím buňky.
Podporuje neúplné obdélníky (chybějící rohy) – pak má GridSpec explicitní `cells`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

from .grid import GridSpec, _gray, estimate_pair
from .i18n import tr
from .tasks import check, report

_DIRS = {"R": (1, 0), "L": (-1, 0), "D": (0, 1), "U": (0, -1)}
_OVERLAPS = tuple(round(0.05 * k, 2) for k in range(2, 13))     # 10 % … 60 %
# Práh spolehlivosti hrany. Nesouvisející snímky dávají při hledání nejlepší z desítek variant
# odezvu až ~0,4; skutečné sousedy v testech 0,9 a víc. Práh 0,45 odmítne náhodné shody.
MIN_RESPONSE = 0.45
LOW_CONFIDENCE = 0.6          # pod touto průměrnou spolehlivostí GUI upozorní uživatele
_MAX_SIDE = 256
_MAX_ALL_PAIRS = 48          # nad tento počet dlaždic se zkouší jen pár blízkých v pořadí


class AutoGridError(ValueError):
    pass


@dataclass
class Edge:
    a: int
    b: int
    direction: str            # směr dlaždice b vůči a: R / L / D / U
    overlap: float
    response: float


@dataclass
class AutoGridResult:
    spec: GridSpec
    edges: list[Edge] = field(default_factory=list)
    confidence: float = 0.0           # 0..1: průměrná spolehlivost hran použitých v kostře
    weak_edges: int = 0               # hrany kostry se spolehlivostí těsně nad prahem přijetí
    complete: bool = True             # mřížka je plný obdélník

    @property
    def low_confidence(self) -> bool:
        return self.confidence < LOW_CONFIDENCE or self.weak_edges > 0

    @property
    def description(self) -> str:
        s = self.spec
        order = s.order if s.cells is None else tr("vlastní pořadí")
        return tr("{0}×{1}, {2}, překryv {3:.0%}/{4:.0%}",
                  s.rows,
                  s.cols,
                  order,
                  s.overlap_rows,
                  s.overlap_cols)


def _small_gray(tile: np.ndarray) -> np.ndarray:
    g = _gray(tile.astype(np.float32) if tile.dtype != np.float32 else tile)
    k = min(1.0, _MAX_SIDE / max(g.shape))
    return cv2.resize(g, None, fx=k, fy=k, interpolation=cv2.INTER_AREA) if k < 1 else g


def _best_edge(ga: np.ndarray, gb: np.ndarray, a: int, b: int,
               min_response: float = MIN_RESPONSE) -> Edge | None:
    h, w = ga.shape
    best = None
    for name, (sx, sy) in _DIRS.items():
        for ov in _OVERLAPS:
            dx = sx * w * (1 - ov)
            dy = sy * h * (1 - ov)
            est = estimate_pair(ga, gb, dx, dy, max_frac=0.06)
            if est is None:
                continue
            ex, ey, resp = est
            # skutečný posun -> skutečný překryv v ose směru
            real = abs(dx + ex) if sx else abs(dy + ey)
            real_ov = 1.0 - real / (w if sx else h)
            if best is None or resp > best.response:
                best = Edge(a, b, name, float(np.clip(real_ov, 0.0, 0.89)), float(resp))
    if best is None or best.response < min_response:
        return None
    return best


def _candidate_pairs(n: int) -> list[tuple[int, int]]:
    if n <= _MAX_ALL_PAIRS:
        return [(i, j) for i in range(n) for j in range(i + 1, n)]
    span = 2 * int(np.ceil(np.sqrt(n))) + 2
    return [(i, j) for i in range(n) for j in range(i + 1, min(n, i + span + 1))]


def _assign_cells(n: int, edges: list[Edge]) -> tuple[dict[int, tuple[int, int]], list[Edge]]:
    """Maximální kostra podle spolehlivosti; buňky se přidělují postupně, konflikty se přeskočí."""
    cells: dict[int, tuple[int, int]] = {}
    used: list[Edge] = []
    adj: dict[int, list[Edge]] = {i: [] for i in range(n)}
    for e in edges:
        adj[e.a].append(e)
        adj[e.b].append(e)
    start = max(range(n), key=lambda i: sum(e.response for e in adj[i]))
    cells[start] = (0, 0)
    taken = {(0, 0): start}
    frontier = list(adj[start])
    while frontier:
        frontier.sort(key=lambda e: -e.response)
        e = frontier.pop(0)
        a_in, b_in = e.a in cells, e.b in cells
        if a_in == b_in:
            continue
        dx, dy = _DIRS[e.direction]
        if a_in:
            src, dst, sgn = e.a, e.b, 1
        else:
            src, dst, sgn = e.b, e.a, -1
        cell = (cells[src][0] + sgn * dy, cells[src][1] + sgn * dx)
        if cell in taken:
            continue
        cells[dst] = cell
        taken[cell] = dst
        used.append(e)
        frontier.extend(x for x in adj[dst] if (x.a in cells) != (x.b in cells))
    return cells, used


def detect_grid(tiles: list[np.ndarray], cancel=None, progress=None,
                min_response: float = MIN_RESPONSE) -> AutoGridResult:
    """Odhadne GridSpec pro dlaždice v pořadí snímání (float32/uint16/uint8 RGB)."""
    n = len(tiles)
    if n < 2:
        raise AutoGridError(tr("Auto-Grid potřebuje alespoň 2 dlaždice."))
    shape = tiles[0].shape[:2]
    if any(t.shape[:2] != shape for t in tiles):
        raise AutoGridError(tr("Všechny dlaždice musí mít stejný rozměr."))
    grays = [_small_gray(t) for t in tiles]
    pairs = _candidate_pairs(n)
    edges: list[Edge] = []
    for k, (i, j) in enumerate(pairs):
        check(cancel)
        e = _best_edge(grays[i], grays[j], i, j, min_response)
        if e is not None:
            edges.append(e)
        report(progress, k + 1, len(pairs), tr("hledání sousedů"))
    if not edges:
        raise AutoGridError(tr("Mezi dlaždicemi nebyl nalezen žádný překryv (snímky bez "
                               "textury nebo příliš malý překryv)."))
    cells, used = _assign_cells(n, edges)
    if len(cells) != n:
        missing = sorted(set(range(n)) - set(cells))
        raise AutoGridError(tr("Dlaždice ") + ", ".join(f"#{i + 1}" for i in missing)
                            + tr(" nemají spolehlivého souseda; mřížku nelze sestavit."))
    min_r = min(r for r, _ in cells.values())
    min_c = min(c for _, c in cells.values())
    cell_list = tuple((cells[i][0] - min_r, cells[i][1] - min_c) for i in range(n))
    rows = max(r for r, _ in cell_list) + 1
    cols = max(c for _, c in cell_list) + 1
    ov_c = [e.overlap for e in used if e.direction in "RL"]
    ov_r = [e.overlap for e in used if e.direction in "DU"]
    overlap_cols = float(np.median(ov_c)) if ov_c else 0.2
    overlap_rows = float(np.median(ov_r)) if ov_r else 0.2
    complete = rows * cols == n
    order = None
    if complete:
        for cand in ("snake", "raster"):
            probe = GridSpec(rows, cols, order=cand)
            if all(probe.cell(i) == cell_list[i] for i in range(n)):
                order = cand
                break
    spec = GridSpec(rows, cols, overlap_rows, overlap_cols, order or "raster",
                    cells=None if order else cell_list)
    confidence = float(np.mean([min(1.0, e.response) for e in used])) if used else 0.0
    # hrany pod min_response se vůbec nepřijmou, „slabá“ proto musí ležet nad ním
    weak = sum(1 for e in used if e.response < min_response + 0.15)
    return AutoGridResult(spec, edges, confidence, weak, complete)
