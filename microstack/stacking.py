"""Tři metody focus stackingu (A, B, C) nad streamovaným zdrojem snímků.

Zdroj (`src`) má `n`, `shape` a `get(i) -> (snímek, maska)`; v paměti je vždy jen
jeden snímek plus akumulátory, takže velké stacky se vejdou do RAM.
"""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from .files import check_frames
from .i18n import tr
from .stream import ListSource
from .tasks import check, report


@dataclass
class StackResult:
    image: np.ndarray                       # float32 RGB 0..1
    depth: np.ndarray | None = None         # float32 0..1 (0 = první snímek) – jen metoda B
    source_map: np.ndarray | None = None    # uint16: index zdrojového snímku v každém pixelu


def _gauss(a: np.ndarray, sigma: float) -> np.ndarray:
    return cv2.GaussianBlur(a, (0, 0), sigma) if sigma > 0 else a


def sharpness(img: np.ndarray, radius: float) -> np.ndarray:
    """Lokální ostrost = |Laplacian| vyhlazený gaussem o poloměru `radius`."""
    g = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
    g = cv2.GaussianBlur(g, (0, 0), 0.8)
    return _gauss(np.abs(cv2.Laplacian(g, cv2.CV_32F, ksize=3)), radius)


def method_a(src, radius: float = 8, smoothing: float = 4, power: float = 2.0,
             cancel=None, progress=None) -> StackResult:
    """Vážený průměr: váha = lokální kontrast^power, váhy ještě vyhlazeny (2 průchody)."""
    n, (h, w) = src.n, src.shape
    smax = np.zeros((h, w), np.float32)
    for i in range(n):
        check(cancel)
        f, m = src.get(i)
        smax = np.maximum(smax, sharpness(f, radius) * m)
        report(progress, i + 1, 2 * n, tr("ostrost"))
    out = np.zeros((h, w, 3), np.float32)
    den = np.zeros((h, w), np.float32)
    best = np.full((h, w), -1.0, np.float32)
    best_i = np.zeros((h, w), np.uint16)
    for i in range(n):
        check(cancel)
        f, m = src.get(i)
        wi = (sharpness(f, radius) * m) / (smax + 1e-3)
        # malý základ => v plochých oblastech (přepálené pozadí) se průměruje rovnoměrně
        wi = (wi ** power + 1e-6) * m
        if smoothing > 0:
            wi = _gauss(wi, smoothing) * m
        out += f * wi[..., None]
        den += wi
        upd = wi > best
        best = np.where(upd, wi, best)
        best_i = np.where(upd, i, best_i).astype(np.uint16)
        report(progress, n + i + 1, 2 * n, tr("skládání"))
    out /= (den + 1e-12)[..., None]
    return StackResult(np.clip(out, 0, 1), None, best_i)


def smax_of(src, radius: float, cancel=None) -> np.ndarray:
    """Největší lokální ostrost přes všechny snímky (maskované pixely se nepočítají)."""
    smax = np.zeros(src.shape, np.float32)
    for i in range(src.n):
        check(cancel)
        f, m = src.get(i)
        smax = np.maximum(smax, sharpness(f, radius) * m)
    return smax


def conf_threshold(smax: np.ndarray) -> float:
    """Práh spolehlivosti textury pro metodu B (pixely pod ním se doplní ze sousedů)."""
    return max(1e-4, 0.25 * float(np.median(smax)))


def method_b(src, radius: float = 4, smoothing: float = 8,
             cancel=None, progress=None, conf_thr: float | None = None) -> StackResult:
    """Depth map: nejostřejší snímek pro každý pixel, vyhlazená mapa, lineární interpolace."""
    n, (h, w) = src.n, src.shape
    best_s = np.full((h, w), -1.0, np.float32)
    idx = np.zeros((h, w), np.int32)
    for i in range(n):
        check(cancel)
        f, m = src.get(i)
        s = np.where(m > 0, sharpness(f, radius), -1.0).astype(np.float32)
        upd = s > best_s
        idx = np.where(upd, i, idx)
        best_s = np.where(upd, s, best_s)
        report(progress, i + 1, 2 * n, tr("ostrost"))
    smax = np.maximum(best_s, 0)
    if n <= 256:
        idx = cv2.medianBlur(idx.astype(np.uint8), 9)
    else:                                  # uint16 podporuje medián jen s jádrem do 5
        idx = cv2.medianBlur(idx.astype(np.uint16), 5)
    d = idx.astype(np.float32)
    if smoothing > 0:
        # normalizovaná konvoluce: pixely bez textury (nespolehlivé) se doplní ze sousedů
        thr = conf_thr if conf_thr is not None else conf_threshold(smax)
        conf = (smax > thr).astype(np.float32)
        num, den = _gauss(d * conf, smoothing), _gauss(conf, smoothing)
        d = np.where(den > 1e-3, num / np.maximum(den, 1e-3), (n - 1) / 2.0).astype(np.float32)
    out = np.zeros((h, w, 3), np.float32)
    total = np.zeros((h, w), np.float32)
    for i in range(n):
        check(cancel)
        f, m = src.get(i)
        tri = np.clip(1.0 - np.abs(d - i), 0, 1)
        # neplatné (zrcadlené) okraje po zarovnání se nepřimíchávají; když jsou neplatné oba
        # sousední snímky, převezme pixel nejbližší platný, a teprve pak cokoli (ne černá)
        wgt = (m * (tri + 1e-6 / (1.0 + (d - i) ** 2)) + 1e-12 * tri).astype(np.float32)
        out += f * wgt[..., None]
        total += wgt
        report(progress, n + i + 1, 2 * n, tr("skládání"))
    out /= total[..., None]
    source_map = np.clip(np.rint(d), 0, n - 1).astype(np.uint16)
    return StackResult(np.clip(out, 0, 1), (d / max(n - 1, 1)).astype(np.float32), source_map)


def method_c(src, levels: int | None = None, energy_sigma: float = 2.0,
             cancel=None, progress=None) -> StackResult:
    """Pyramida: v každé úrovni Laplaceovy pyramidy vyber koeficient s největší energií."""
    n, (h, w) = src.n, src.shape
    if levels is None:
        levels = max(2, min(7, int(np.log2(min(h, w))) - 3))
    elif levels < 1 or 2 ** levels > min(h, w):
        raise ValueError(tr("levels musí být 1 až {0} (obraz {1}×{2}).",
                            int(np.log2(min(h, w))),
                            h,
                            w))
    best_c: list = [None] * levels
    best_e: list = [None] * levels
    best_i = np.zeros((h, w), np.uint16)
    top_sum = top_w = None
    for i in range(n):
        check(cancel)
        f, m = src.get(i)
        gp, mp = [f], [m]
        for _ in range(levels):
            gp.append(cv2.pyrDown(gp[-1]))
            size = (gp[-1].shape[1], gp[-1].shape[0])
            mp.append(cv2.resize(mp[-1], size, interpolation=cv2.INTER_NEAREST))
        for k in range(levels):
            lap = gp[k] - cv2.pyrUp(gp[k + 1], dstsize=(gp[k].shape[1], gp[k].shape[0]))
            en = _gauss((lap ** 2).sum(axis=2), energy_sigma)
            en = np.where(mp[k] > 0.5, en, -1.0)
            if best_c[k] is None:
                best_c[k], best_e[k] = lap, en
                continue
            upd = en > best_e[k]
            best_c[k] = np.where(upd[..., None], lap, best_c[k])
            best_e[k] = np.where(upd, en, best_e[k])
            if k == 0:
                best_i = np.where(upd, i, best_i).astype(np.uint16)
        t = gp[levels] * mp[levels][..., None]
        top_sum = t if top_sum is None else top_sum + t
        top_w = mp[levels].copy() if top_w is None else top_w + mp[levels]
        report(progress, i + 1, n, tr("pyramida"))
    cur = top_sum / np.maximum(top_w, 1e-6)[..., None]
    for k in range(levels - 1, -1, -1):
        cur = cv2.pyrUp(cur, dstsize=(best_c[k].shape[1], best_c[k].shape[0])) + best_c[k]
    return StackResult(np.clip(cur, 0, 1).astype(np.float32), None, best_i)


METHODS = {"A": method_a, "B": method_b, "C": method_c}


def validate_source(src, method: str) -> None:
    if src.n < 1:
        raise ValueError(tr("Prázdný stack – žádné snímky ke zpracování."))
    if src.n > 65535:
        raise ValueError(tr("Maximální podporovaný počet snímků ve stacku je 65535."))
    if min(src.shape) < 32:
        raise ValueError(tr("Snímky jsou příliš malé (min. 32 px na kratší straně)."))
    if method.upper() not in METHODS:
        raise ValueError(tr("Neznámá metoda {0!r}; povoleno A, B, C.",
                            method))


def focus_stack_source(src, method: str = "C", cancel=None, progress=None,
                       **params) -> StackResult:
    validate_source(src, method)
    return METHODS[method.upper()](src, cancel=cancel, progress=progress, **params)


def focus_stack(frames, masks=None, method: str = "C", cancel=None, progress=None,
                **params) -> StackResult:
    """Seznamová verze (snímky už jsou v paměti)."""
    check_frames(frames)
    if masks is not None and len(masks) != len(frames):
        raise ValueError(tr("Počet masek neodpovídá počtu snímků."))
    return focus_stack_source(ListSource(frames, masks), method, cancel, progress, **params)
