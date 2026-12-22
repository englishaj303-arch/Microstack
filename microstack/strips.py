"""Zpracování stacku po vodorovných pruzích (s přesahem), aby se vešel do paměti.

Každý pruh se zpracuje samostatně včetně přesahu (halo), který odpovídá dosahu filtrů,
a do výsledku se zapíše jen jeho vnitřní část. U metod A a B je výsledek prakticky shodný
s celoplošným zpracováním. U metody C je dosah filtrů pyramidy velký (řádově 10 · 2^úrovní
řádků), proto se v pruhovém režimu počet úrovní omezuje na 5; výsledek se od celoplošného
mírně liší.
"""
from __future__ import annotations

import math

import numpy as np

from .i18n import tr
from .stacking import METHODS, StackResult, conf_threshold, smax_of, validate_source
from .tasks import check, scaled

BYTES_PER_PIXEL = 120      # odhad paměti akumulátorů na pixel (metody A, B, C)
MIN_ROWS = 64
STRIP_LEVELS_C = 5
SUBSAMPLE_ABOVE_PIXELS = 50_000_000


class StripSource:
    """Pohled na řádky <ya, yb) zdroje snímků."""

    def __init__(self, src, ya: int, yb: int):
        self.src, self.ya, self.yb = src, ya, yb
        self.n = src.n
        self.shape = (yb - ya, src.shape[1])

    def get(self, i: int) -> tuple[np.ndarray, np.ndarray]:
        return self.src.get_rows(i, self.ya, self.yb)


def auto_strip_rows(shape: tuple[int, int], memory_limit_mb: int) -> int | None:
    """None = pruhy nejsou potřeba (akumulátory se vejdou do limitu)."""
    h, w = shape
    if h * w * BYTES_PER_PIXEL <= memory_limit_mb * 1_000_000:
        return None
    return max(MIN_ROWS, int(memory_limit_mb * 1_000_000 // (w * BYTES_PER_PIXEL)))


def _pyramid_levels(shape: tuple[int, int]) -> int:
    return max(2, min(7, int(math.log2(min(shape))) - 3))


def halo_for(method: str, params: dict, levels: int = 0) -> int:
    """Počet řádků přesahu, který pokrývá dosah filtrů dané metody."""
    method = method.upper()
    if method == "C":
        return 10 * 2 ** levels + 8
    radius = params.get("radius", 8 if method == "A" else 4)
    smoothing = params.get("smoothing", 4 if method == "A" else 8)
    return math.ceil(3 * radius + 3 * smoothing + (6 if method == "A" else 14))


def focus_stack_strips(src, method: str, rows: int, cancel=None, progress=None,
                       **params) -> StackResult:
    """Jako focus_stack_source, ale po pruzích o `rows` řádcích (min. 64)."""
    validate_source(src, method)
    method = method.upper()
    h, w = src.shape
    rows = max(MIN_ROWS, int(rows))
    if rows >= h:
        return METHODS[method](src, cancel=cancel, progress=progress, **params)
    params = dict(params)
    align = 1
    levels = 0
    if method == "C":
        levels = min(_pyramid_levels(src.shape), STRIP_LEVELS_C)
        params["levels"] = levels
        align = 2 ** levels
    halo = halo_for(method, params, levels)
    starts = list(range(0, h, rows))

    def bounds(y0: int) -> tuple[int, int, int]:
        y1 = min(h, y0 + rows)
        ya = max(0, ((y0 - halo) // align) * align)
        yb = min(h, -(-(y1 + halo) // align) * align)
        return y1, ya, yb

    share = 0.0
    if method == "B":
        # práh spolehlivosti textury musí být pro celý obraz stejný (medián z celé mapy)
        share = 0.3
        # malé a střední obrazy: přesný medián; velké (> 50 Mpx): odhad z každého 4. pixelu,
        # aby se nedržela celá mapa ostrosti v paměti
        step = 1 if h * w <= SUBSAMPLE_ABOVE_PIXELS else 4
        samples = []
        radius = params.get("radius", 4)
        for k, y0 in enumerate(starts):
            check(cancel)
            y1, ya, yb = bounds(y0)
            part = smax_of(StripSource(src, ya, yb), radius, cancel)
            samples.append(part[y0 - ya:y1 - ya:step, ::step].ravel())
            if progress is not None:
                progress(share * (k + 1) / len(starts), 1.0, tr("ostrost"))
        params["conf_thr"] = conf_threshold(np.concatenate(samples))
        del samples

    image = np.empty((h, w, 3), np.float32)
    depth = source_map = None
    for k, y0 in enumerate(starts):
        check(cancel)
        y1, ya, yb = bounds(y0)
        span = (1.0 - share) / len(starts)
        res = METHODS[method](StripSource(src, ya, yb), cancel=cancel,
                              progress=scaled(progress, share + k * span, span), **params)
        image[y0:y1] = res.image[y0 - ya:y1 - ya]
        if res.depth is not None:
            if depth is None:
                depth = np.empty((h, w), np.float32)
            depth[y0:y1] = res.depth[y0 - ya:y1 - ya]
        if res.source_map is not None:
            if source_map is None:
                source_map = np.empty((h, w), np.uint16)
            source_map[y0:y1] = res.source_map[y0 - ya:y1 - ya]
    return StackResult(image, depth, source_map)
