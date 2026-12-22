"""Kontrola a automatické seřazení snímků v rámci dlaždice (nejkratší cesta podle ostrosti)."""
from __future__ import annotations

import cv2
import numpy as np

from .stacking import sharpness


def _rank(a: np.ndarray) -> np.ndarray:
    return np.argsort(np.argsort(a)).astype(np.float64)


def _corr(a: np.ndarray, b: np.ndarray) -> float:
    if not (np.all(np.isfinite(a)) and np.all(np.isfinite(b))):
        return 0.0
    if a.std() < 1e-12 or b.std() < 1e-12:
        return 0.0
    val = float(np.corrcoef(a, b)[0, 1])
    return val if np.isfinite(val) else 0.0


def _path_length(path: list[int], dist: np.ndarray) -> float:
    return float(sum(dist[path[i], path[i + 1]] for i in range(len(path) - 1)))


def _two_opt(path: list[int], dist: np.ndarray) -> list[int]:
    """Zlepšování otevřené cesty obracením úseků, dokud se zkracuje."""
    n = len(path)
    improved = True
    while improved:
        improved = False
        for i in range(n - 1):
            for j in range(i + 1, n):
                before = (dist[path[i - 1], path[i]] if i > 0 else 0.0) + \
                    (dist[path[j], path[j + 1]] if j < n - 1 else 0.0)
                after = (dist[path[i - 1], path[j]] if i > 0 else 0.0) + \
                    (dist[path[i], path[j + 1]] if j < n - 1 else 0.0)
                if after < before - 1e-12:
                    path[i:j + 1] = path[i:j + 1][::-1]
                    improved = True
    return path


_ALL_STARTS_UP_TO = 40


def shortest_path_order(dist: np.ndarray) -> list[int]:
    """Nejkratší otevřená cesta přes všechny body (nejbližší soused z několika startů + 2-opt)."""
    n = len(dist)
    best, best_len = list(range(n)), np.inf
    if n <= _ALL_STARTS_UP_TO:
        starts = list(range(n))
    else:                   # všechny starty by daly O(n^4): 200 snímků = desítky sekund
        far = np.unravel_index(int(np.argmax(dist)), dist.shape)
        starts = sorted({0, n - 1, int(far[0]), int(far[1]), n // 4, n // 2, 3 * n // 4})
    for start in starts:
        path, left = [start], set(range(n)) - {start}
        while left:
            nxt = min(left, key=lambda j: dist[path[-1], j])
            path.append(nxt)
            left.remove(nxt)
        path = _two_opt(path, dist)
        length = _path_length(path, dist)
        if length < best_len - 1e-12:
            best, best_len = path, length
    return best


def check_order(frames: list[np.ndarray], thumb: int = 192) -> tuple[list[int], float]:
    """Navrhne pořadí snímků podle zaostřené roviny.

    Vzdálenost dvou snímků = střední absolutní rozdíl logaritmů jejich map ostrosti
    (roste s rozdílem zaostřené roviny); pořadí = nejkratší cesta přes všechny snímky.
    Směr (zdola nahoru / shora dolů) z dat nejde určit, proto se zvolí ten, který je
    nejblíž původnímu pořadí. Vrací (pořadí = indexy původních snímků, jistota 0..1);
    při nízké jistotě je pořadí jen návrh. Předpoklad: objekt zasahuje do více hloubek;
    u zcela ploché scény pořadí z obrazu určit nelze.
    """
    n = len(frames)
    if n < 3:
        return list(range(n)), 0.0
    feats = []
    for f in frames:
        k = min(1.0, thumb / max(f.shape[:2]))
        small = cv2.resize(f, None, fx=k, fy=k, interpolation=cv2.INTER_AREA) if k < 1 else f
        feats.append(np.log(sharpness(small, 2.0).ravel().astype(np.float64) + 1e-3))
    mat = np.stack(feats)
    dist = np.zeros((n, n))
    for i in range(n):
        dist[i] = np.abs(mat - mat[i]).mean(axis=1)
    order = np.array(shortest_path_order(dist))
    pos = np.empty(n)
    pos[order] = np.arange(n)
    if _corr(pos, np.arange(n, dtype=np.float64)) < 0:
        order = order[::-1]
        pos = (n - 1) - pos
    iu = np.triu_indices(n, 1)
    rho = _corr(_rank(np.abs(pos[iu[0]] - pos[iu[1]])), _rank(dist[iu]))
    return [int(i) for i in order], float(np.clip(rho, 0, 1))
