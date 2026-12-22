"""Mřížkové skládání dlaždic (16 bitů, bez cv2.Stitcher).

Nominální pozice vychází z řádků/sloupců a překryvu; jemné doladění dělá fázová korelace
na překrývajících se pásech. Pokud je překryv bez textury (čisté bílé pozadí), použije se
nominální posun. Skládání probíhá po pruzích na původních datech (float32 nebo uint16).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import cv2
import numpy as np

from .i18n import tr
from .memory import require
from .tasks import check, report, scaled

_MAX_PHASE_SIDE = 1024      # pásy delší než toto se pro korelaci zmenší
_NOMINAL_WEIGHT = 0.02      # váha nominálního posunu v globálním vyrovnání
MAX_CANVAS_PIXELS = 2_000_000_000
MAX_GRID_SIDE = 100          # nejvíc řádků / sloupců mřížky
MAX_TILES = 1000             # nejvíc dlaždic v jedné mozaice
MAX_OFFSET_PX = 10_000       # největší povolený ruční posun dlaždice
_MIN_EXPOSURE_MEAN = 0.005   # tmavší překryv se pro vyrovnání expozice nepoužije
# pracovní paměť skládání na pixel pruhu (změřeno: softmax ~52 B, multiband ~83 B)
_STRIP_BYTES = {"softmax": 60, "multiband": 90}


@dataclass
class GridSpec:
    rows: int
    cols: int
    overlap_rows: float = 0.2    # podíl výšky dlaždice
    overlap_cols: float = 0.2    # podíl šířky dlaždice
    order: str = "snake"         # "raster" = po řádcích, "snake" = hadovitě
    cells: tuple | None = None   # explicitní (řádek, sloupec) každé dlaždice v pořadí snímání
    auto: bool = False           # True = mřížku (rows, cols, cells) odhadne autogrid ze snímků

    def __post_init__(self):
        for name in ("rows", "cols"):
            value = getattr(self, name)
            if isinstance(value, bool) or int(value) != value:
                raise ValueError(tr("{0} musí být celé číslo.",
                                    name))
            setattr(self, name, int(value))
        if self.rows < 1 or self.cols < 1:
            raise ValueError(tr("rows a cols musí být alespoň 1."))
        if self.rows > MAX_GRID_SIDE or self.cols > MAX_GRID_SIDE \
                or self.rows * self.cols > MAX_TILES:
            raise ValueError(tr("Mřížka je příliš velká (nejvíc {0} řádků/sloupců a {1} "
                                "dlaždic).",
                                MAX_GRID_SIDE,
                                MAX_TILES))
        if self.cells is not None:
            if len(self.cells) > MAX_TILES:
                raise ValueError(tr("Příliš mnoho dlaždic (nejvíc {0}).",
                                    MAX_TILES))
            cells = tuple((int(r), int(c)) for r, c in self.cells)
            if len(set(cells)) != len(cells):
                raise ValueError(tr("Dvě dlaždice nemohou být ve stejné buňce mřížky."))
            if any(not (0 <= r < self.rows and 0 <= c < self.cols) for r, c in cells):
                raise ValueError(tr("Buňka mimo rozsah mřížky."))
            self.cells = cells
        if not (0 <= self.overlap_rows < 0.9 and 0 <= self.overlap_cols < 0.9):
            raise ValueError(tr("Překryv musí být v intervalu <0, 0.9)."))
        if self.order not in ("raster", "snake"):
            raise ValueError(tr("order musí být 'raster' nebo 'snake'."))

    @property
    def count(self) -> int:
        """Počet dlaždic, který mřížka očekává."""
        return len(self.cells) if self.cells is not None else self.rows * self.cols

    def cell(self, idx: int) -> tuple[int, int]:
        """Pozice (řádek, sloupec) dlaždice podle pořadí snímání."""
        if self.cells is not None:
            return self.cells[idx]
        r, c = divmod(idx, self.cols)
        if self.order == "snake" and r % 2 == 1:
            c = self.cols - 1 - c
        return r, c


@dataclass
class PairInfo:
    a: int
    b: int
    dx: float
    dy: float
    confidence: float
    refined: bool      # False = použit nominální posun


@dataclass
class GridLayout:
    positions: np.ndarray                 # (N, 2) x, y v plátně (nezaokrouhleno)
    nominal: np.ndarray
    pairs: list[PairInfo] = field(default_factory=list)


@dataclass
class GridResult:
    mosaic: np.ndarray
    positions: np.ndarray                 # (N, 2) celočíselné pozice dlaždic v plátně
    layout: GridLayout


def nominal_positions(spec: GridSpec, tile_hw: tuple[int, int]) -> np.ndarray:
    h, w = tile_hw
    n = spec.count
    pos = np.zeros((n, 2), np.float64)
    for i in range(n):
        r, c = spec.cell(i)
        pos[i] = (c * w * (1 - spec.overlap_cols), r * h * (1 - spec.overlap_rows))
    return pos


def _gray(img: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)


def estimate_pair(a: np.ndarray, b: np.ndarray, dx: float, dy: float,
                  max_frac: float = 0.1) -> tuple[float, float, float] | None:
    """Zpřesní nominální posun dlaždice b vůči a (jeho pozice v souřadnicích a = (dx, dy)).

    Vrací (ex, ey, spolehlivost): skutečná pozice b = nominální + (ex, ey); nebo None.
    """
    h, w = a.shape
    ix, iy = round(dx), round(dy)
    ax0, ax1, bx0, bx1 = max(ix, 0), min(w, w + ix), max(-ix, 0), min(w, w - ix)
    ay0, ay1, by0, by1 = max(iy, 0), min(h, h + iy), max(-iy, 0), min(h, h - iy)
    if ax1 - ax0 < 24 or ay1 - ay0 < 24:
        return None
    sa, sb = a[ay0:ay1, ax0:ax1], b[by0:by1, bx0:bx1]
    if sa.std() < 1e-3 or sb.std() < 1e-3:
        return None
    k = min(1.0, _MAX_PHASE_SIDE / max(sa.shape))
    if k < 1:
        sa = cv2.resize(sa, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
        sb = cv2.resize(sb, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
    win = cv2.createHanningWindow((sa.shape[1], sa.shape[0]), cv2.CV_32F)
    (sx, sy), resp = cv2.phaseCorrelate(sa.astype(np.float32), sb.astype(np.float32), win)
    ex, ey = -sx / k, -sy / k
    if abs(ex) > max_frac * w or abs(ey) > max_frac * h:
        return None
    return ex, ey, float(resp)


def solve_positions(n: int, pairs: list[tuple[int, int, float, float, float]]) -> np.ndarray:
    """Vážené nejmenší čtverce: p_b - p_a = (dx, dy); dlaždice 0 je kotva v počátku."""
    rows = len(pairs) + 1
    mat = np.zeros((rows, n))
    rhs = np.zeros((rows, 2))
    wts = np.ones(rows) * 1e3
    for k, (a, b, dx, dy, wt) in enumerate(pairs):
        mat[k, a], mat[k, b] = -1.0, 1.0
        rhs[k] = dx, dy
        wts[k] = wt
    mat[-1, 0] = 1.0
    sol, *_ = np.linalg.lstsq(mat * np.sqrt(wts)[:, None], rhs * np.sqrt(wts)[:, None], rcond=None)
    return sol


def _exposure_gains(tiles, pos: np.ndarray) -> np.ndarray:
    """Zisk každé dlaždice z jasu v překryvech (nejmenší čtverce v log. oblasti)."""
    n = len(tiles)
    h, w = tiles[0].shape[:2]
    rows, rhs = [], []
    for a in range(n):
        for b in range(a + 1, n):
            x0 = max(pos[a][0], pos[b][0])
            x1 = min(pos[a][0] + w, pos[b][0] + w)
            y0, y1 = max(pos[a][1], pos[b][1]), min(pos[a][1] + h, pos[b][1] + h)
            if x1 - x0 < 10 or y1 - y0 < 10:
                continue
            means = []
            for t in (a, b):
                sub = tiles[t][y0 - pos[t][1]:y1 - pos[t][1]:4, x0 - pos[t][0]:x1 - pos[t][0]:4]
                means.append(float(_gray(sub).mean()))
            # (téměř) černý překryv o expozici nic neříká a zkreslil by jas celé mozaiky
            if min(means) < _MIN_EXPOSURE_MEAN:
                continue
            row = np.zeros(n)
            row[a], row[b] = -1.0, 1.0
            rows.append(row)
            rhs.append(np.log(means[0] / means[1]))
    if not rows:
        return np.ones(n)
    rows.append(np.ones(n))        # součet log. zisků = 0 (celkový jas se nemění)
    rhs.append(0.0)
    sol, *_ = np.linalg.lstsq(np.array(rows), np.array(rhs), rcond=None)
    return np.clip(np.exp(sol), 0.7, 1.4)


def _normalized(tiles: list[np.ndarray]) -> list[np.ndarray]:
    """Celočíselné dlaždice (uint16 / uint8) převede na float32 0..1, ostatní nechá být."""
    out = []
    for t in tiles:
        if t.dtype == np.uint16:
            t = t.astype(np.float32) / 65535.0
        elif t.dtype == np.uint8:
            t = t.astype(np.float32) / 255.0
        out.append(t)
    return out


BLEND_MODES = ("softmax", "multiband")


def _gauss_pyramid(img: np.ndarray, levels: int) -> list[np.ndarray]:
    pyr = [img]
    for _ in range(levels):
        pyr.append(cv2.pyrDown(pyr[-1]))
    return pyr


def _up(img: np.ndarray, like: np.ndarray) -> np.ndarray:
    up = cv2.pyrUp(img, dstsize=(like.shape[1], like.shape[0]))
    return up[..., None] if like.ndim == 3 and up.ndim == 2 else up


def multiband_levels(smoothing: float, tile_hw: tuple[int, int]) -> int:
    """Počet pater pyramidy: šířka nejhrubšího přechodu ~ smoothing × menší strana dlaždice."""
    feather = max(2.0, smoothing * min(tile_hw))
    return int(min(6, max(1, math.log2(feather))))


def _compose_strip_multiband(tiles, pos, gains, y0: int, y1: int, width: int, height: int,
                             levels: int) -> np.ndarray:
    """Laplaceovo (multi-band) prolnutí pruhu řádků y0..y1.

    Každý pixel „patří“ dlaždici, od jejíhož okraje je nejdál. Maska vlastnictví se rozmaže
    Gaussovou pyramidou, takže nízké frekvence (jas pozadí) se prolnou na široké ploše
    a vysoké (hrany) jen na úzkém švu. Pruh se počítá s okrajem, aby se u hranic pruhu
    neprojevilo zrcadlení pyramidy.
    """
    h, w = tiles[0].shape[:2]
    margin = 2 ** (levels + 1)
    ya, yb = max(0, y0 - margin), min(height, y1 + margin)
    rows = yb - ya
    xx = np.arange(w)[None, :]
    items = []
    for t, (tx, ty) in enumerate(pos):
        ys, ye = max(ya, ty), min(yb, ty + h)
        if ye <= ys:
            continue
        yy = np.arange(ys - ty, ye - ty)[:, None]
        dist = np.minimum(np.minimum(xx + 1, w - xx), np.minimum(yy + 1, h - yy))
        items.append((t, tx, ys, ye, dist.astype(np.float32)))
    dmax = np.full((rows, width), -1.0, np.float32)
    for _, tx, ys, ye, dist in items:
        reg = dmax[ys - ya:ye - ya, tx:tx + w]
        np.maximum(reg, dist, out=reg)
    num = [np.zeros((s.shape[0], s.shape[1], 3), np.float32)
           for s in _gauss_pyramid(np.zeros((rows, width), np.float32), levels)]
    den = [np.zeros(n.shape[:2], np.float32) for n in num]
    for t, tx, ys, ye, dist in items:
        sub = tiles[t][ys - pos[t][1]:ye - pos[t][1]] * np.float32(gains[t])
        edge = ((ys - ya, yb - ye), (tx, width - tx - w), (0, 0))
        img = np.pad(sub, edge, mode="edge")          # za okrajem dlaždice se okraj opakuje
        own = np.zeros((rows, width), np.float32)
        own[ys - ya:ye - ya, tx:tx + w] = dist >= dmax[ys - ya:ye - ya, tx:tx + w] - 1e-6
        gimg = _gauss_pyramid(img, levels)
        gw = _gauss_pyramid(own, levels)
        for k in range(levels + 1):
            band = gimg[k] if k == levels else gimg[k] - _up(gimg[k + 1], gimg[k])
            num[k] += band * gw[k][..., None]
            den[k] += gw[k]
    res = None
    for k in range(levels, -1, -1):
        band = np.divide(num[k], den[k][..., None], out=np.zeros_like(num[k]),
                         where=den[k][..., None] > 1e-6)
        res = band if res is None else _up(res, band) + band
    covered = dmax >= 0
    res = np.where(covered[..., None], res, 0.0)
    return res[y0 - ya:y1 - ya]


def compose_grid(tiles: list[np.ndarray], positions: np.ndarray, smoothing: float = 0.2,
                 exposure: bool = True, out_dtype: str = "float32", strip: int = 1024,
                 cancel=None, progress=None, blend: str = "softmax"
                 ) -> tuple[np.ndarray, np.ndarray]:
    """Složí dlaždice (float32 RGB 0..1) na plátno po pruzích; vrací (mozaika, celočíselné pozice).

    Prolnutí: softmax vzdáleností od okraje dlaždic; `smoothing` (podíl menší strany
    dlaždice) určuje šířku přechodu na švu. Mimo překryvy je výsledek přesně původní pixel.
    """
    if out_dtype not in ("float32", "uint16"):
        raise ValueError(tr("out_dtype musí být 'float32' nebo 'uint16'."))
    if blend not in BLEND_MODES:
        raise ValueError(tr("blend musí být jedno z {0}.",
                            BLEND_MODES))
    tiles = _normalized(tiles)
    n = len(tiles)
    h, w = tiles[0].shape[:2]
    if not np.all(np.isfinite(positions)):
        raise ValueError(tr("Pozice dlaždic nejsou konečná čísla."))
    pos = np.rint(positions - positions.min(axis=0)).astype(int)
    width, height = int(pos[:, 0].max() + w), int(pos[:, 1].max() + h)
    if width * height > MAX_CANVAS_PIXELS:
        raise ValueError(tr("Mozaika by měla {0}×{1} px, což přesahuje limit.",
                            width,
                            height))
    gains = _exposure_gains(tiles, pos) if exposure and 1 < n <= 100 else np.ones(n)
    feather = max(1.0, smoothing * min(w, h))
    temp = max(0.5, feather / 2.2)
    dtype = np.uint16 if out_dtype == "uint16" else np.float32
    levels = multiband_levels(smoothing, (h, w))
    # celá mozaika je v paměti (3 kanály) + pracovní pole jednoho pruhu přes celou šířku
    margin = 2 ** (levels + 1) if blend == "multiband" else 0
    strip_h = min(height, strip + 2 * margin)
    require(width * height * 3 * np.dtype(dtype).itemsize
            + width * strip_h * _STRIP_BYTES[blend], tr("mozaiku"))
    out = np.zeros((height, width, 3), dtype)
    xx = np.arange(w)[None, :]
    for y0 in range(0, height, strip):
        check(cancel)
        y1 = min(height, y0 + strip)
        if blend == "multiband":
            res = _compose_strip_multiband(tiles, pos, gains, y0, y1, width, height, levels)
            out[y0:y1] = (np.clip(res, 0, 1) * 65535 + 0.5).astype(np.uint16) \
                if dtype is np.uint16 else np.clip(res, 0, 1)
            report(progress, y1, height, tr("skládání mozaiky"))
            continue
        items = []
        for t in range(n):
            tx, ty = pos[t]
            ys, ye = max(y0, ty), min(y1, ty + h)
            if ye <= ys:
                continue
            yy = np.arange(ys - ty, ye - ty)[:, None]
            dist = np.minimum(np.minimum(xx + 1, w - xx), np.minimum(yy + 1, h - yy))
            items.append((t, tx, ys, ye, dist.astype(np.float32)))
        dmax = np.full((y1 - y0, width), -1.0, np.float32)
        for _, tx, ys, ye, dist in items:
            reg = dmax[ys - y0:ye - y0, tx:tx + w]
            np.maximum(reg, dist, out=reg)
        num = np.zeros((y1 - y0, width, 3), np.float32)
        den = np.zeros((y1 - y0, width), np.float32)
        for t, tx, ys, ye, dist in items:
            sub = tiles[t][ys - pos[t][1]:ye - pos[t][1]] * np.float32(gains[t])
            wgt = np.exp((dist - dmax[ys - y0:ye - y0, tx:tx + w]) / temp)
            num[ys - y0:ye - y0, tx:tx + w] += sub * wgt[..., None]
            den[ys - y0:ye - y0, tx:tx + w] += wgt
        res = np.divide(num, den[..., None], out=np.zeros_like(num), where=den[..., None] > 0)
        if dtype is np.uint16:
            out[y0:y1] = (np.clip(res, 0, 1) * 65535 + 0.5).astype(np.uint16)
        else:
            out[y0:y1] = np.clip(res, 0, 1)
        report(progress, y1, height, tr("skládání mozaiky"))
    return out, pos


def stitch_grid(tiles: list[np.ndarray], spec: GridSpec, smoothing: float = 0.2,
                exposure: bool = True, refine: bool = True, max_shift_frac: float = 0.1,
                min_response: float = 0.15, out_dtype: str = "float32",
                manual_offsets: dict[int, tuple[float, float]] | None = None,
                cancel=None, progress=None, blend: str = "softmax") -> GridResult:
    """Sešije dlaždice (v pořadí snímání) do mozaiky; viz modul."""
    n = len(tiles)
    if n != spec.count:
        raise ValueError(tr("Mřížka {0}×{1} vyžaduje {2} dlaždic, ale je jich {3}.",
                            spec.rows,
                            spec.cols,
                            spec.count,
                            n))
    shape = tiles[0].shape
    for i, t in enumerate(tiles):
        if t.shape != shape:
            raise ValueError(tr("Dlaždice #{0} má rozměr {1}, očekáváno {2}.",
                                i,
                                t.shape[:2],
                                shape[:2]))
    tiles = _normalized(tiles)
    nominal = nominal_positions(spec, shape[:2])
    cells = {spec.cell(i): i for i in range(n)}
    n_pairs = sum(((spec.cell(i)[0], spec.cell(i)[1] + 1) in cells)
                  + ((spec.cell(i)[0] + 1, spec.cell(i)[1]) in cells) for i in range(n))
    est_progress = scaled(progress, 0.0, 0.3)       # odhad posunů: 0–30 %, skládání: 30–100 %
    grays = [_gray(t) for t in tiles] if refine and n > 1 else None
    infos: list[PairInfo] = []
    eqs = []
    for i in range(n):
        r, c = spec.cell(i)
        for nb in ((r, c + 1), (r + 1, c)):
            j = cells.get(nb)
            if j is None:
                continue
            check(cancel)
            dx, dy = nominal[j] - nominal[i]
            est = estimate_pair(grays[i], grays[j], dx, dy, max_shift_frac) if grays else None
            if est is not None and est[2] >= min_response:
                ex, ey, resp = est
                infos.append(PairInfo(i, j, dx + ex, dy + ey, resp, True))
                eqs.append((i, j, dx + ex, dy + ey, min(1.0, resp)))
            else:
                infos.append(PairInfo(i, j, dx, dy, 0.0, False))
                eqs.append((i, j, dx, dy, _NOMINAL_WEIGHT))
            report(est_progress, len(infos), max(n_pairs, 1), tr("odhad posunů"))
    positions = solve_positions(n, eqs) if eqs else nominal.copy()
    if not np.all(np.isfinite(positions)):      # degenerovaná soustava -> nominální rozložení
        positions = nominal.copy()
    for idx, (ox, oy) in check_offsets(manual_offsets, n).items():
        positions[idx] += (ox, oy)
    layout = GridLayout(positions, nominal, infos)
    mosaic, pos = compose_grid(tiles, positions, smoothing, exposure, out_dtype,
                               cancel=cancel, progress=scaled(progress, 0.3, 0.7), blend=blend)
    return GridResult(mosaic, pos, layout)


def apply_offsets(positions: np.ndarray, offsets: dict[int, tuple[float, float]]) -> np.ndarray:
    """Kopie pozic dlaždic s přičtenými ručními posuny {index: (dx, dy)} (Manual Tile Nudge)."""
    out = np.array(positions, dtype=np.float64, copy=True)
    for idx, (ox, oy) in check_offsets(offsets, len(out)).items():
        out[idx] += (ox, oy)
    return out


def check_offsets(offsets: dict[int, tuple[float, float]] | None, n_tiles: int
                  ) -> dict[int, tuple[float, float]]:
    """Ověří ruční posuny: existující dlaždice, konečná čísla, rozumná velikost."""
    checked = {}
    for idx, (ox, oy) in (offsets or {}).items():
        if not 0 <= idx < n_tiles:
            raise ValueError(tr("Ruční posun pro neexistující dlaždici #{0} (je jich {1}).",
                                idx,
                                n_tiles))
        if not (np.isfinite(ox) and np.isfinite(oy)):
            raise ValueError(tr("Ruční posun musí být konečné číslo."))
        if abs(ox) > MAX_OFFSET_PX or abs(oy) > MAX_OFFSET_PX:
            raise ValueError(tr("Ruční posun je příliš velký (nejvíc ±{0} px).",
                                MAX_OFFSET_PX))
        checked[idx] = (float(ox), float(oy))
    return checked
