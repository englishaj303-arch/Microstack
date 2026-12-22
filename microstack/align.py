"""Zarovnání snímků jednoho stacku (ECC, coarse-to-fine, kompenzace jasu)."""
from __future__ import annotations

import warnings

import cv2
import numpy as np

from .files import check_frames
from .i18n import tr
from .stream import FrameStore
from .tasks import check, report

MOTIONS = {
    "translation": cv2.MOTION_TRANSLATION,
    "euclidean": cv2.MOTION_EUCLIDEAN,
    "affine": cv2.MOTION_AFFINE,  # posun + rotace + měřítko (focus breathing)
}


def _prep(img: np.ndarray) -> np.ndarray:
    g = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
    g = cv2.GaussianBlur(g, (0, 0), 1.0)
    g = (g - g.mean()) / (g.std() + 1e-6)  # normalizace jasu/kontrastu
    return g.astype(np.float32)


def _ecc(template: np.ndarray, moving: np.ndarray, motion: int,
         levels: int = 4, iters: int = 80, eps: float = 1e-5) -> np.ndarray:
    h, w = template.shape
    while levels > 1 and min(h, w) / 2 ** (levels - 1) < 64:
        levels -= 1
    warp = np.eye(2, 3, dtype=np.float32)
    crit = (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, iters, eps)
    for lvl in range(levels - 1, -1, -1):
        s = 1.0 / 2 ** lvl
        t = (cv2.resize(template, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
             if lvl else template)
        m = (cv2.resize(moving, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
             if lvl else moving)
        if lvl < levels - 1:
            warp[:, 2] *= 2.0
        _, warp = cv2.findTransformECC(t, m, warp, motion, crit, None, 5)
    return warp


def _plausible(warp: np.ndarray, w: int, h: int, max_shift: float, max_scale: float) -> bool:
    """Odmítne nesmyslné výsledky ECC (divergence, zrcadlení, obří posun/měřítko)."""
    if not np.all(np.isfinite(warp)):
        return False
    if abs(warp[0, 2]) > max_shift * w or abs(warp[1, 2]) > max_shift * h:
        return False
    det = float(np.linalg.det(warp[:, :2]))
    return det > 0 and abs(np.sqrt(det) - 1.0) <= max_scale


def _warp(img: np.ndarray, warp: np.ndarray, border=cv2.BORDER_REFLECT) -> np.ndarray:
    h, w = img.shape[:2]
    return cv2.warpAffine(img, warp, (w, h),
                          flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP, borderMode=border)


class StoreSource:
    """Zdroj zarovnaných snímků z FrameStore; masku platných pixelů dopočítá z matice."""

    def __init__(self, store: FrameStore, warps: list[np.ndarray], shape: tuple[int, int]):
        self.store, self.warps, self.shape = store, warps, shape
        self.n = len(warps)
        self._ones = np.ones(shape, np.float32)
        self._identity = [bool(np.allclose(w, np.eye(2, 3))) for w in warps]

    def get(self, i: int) -> tuple[np.ndarray, np.ndarray]:
        if self._identity[i]:
            mask = self._ones
        else:
            mask = (_warp(self._ones, self.warps[i], cv2.BORDER_CONSTANT) > 0.99
                    ).astype(np.float32)
        return self.store.get(i), mask

    def get_rows(self, i: int, ya: int, yb: int) -> tuple[np.ndarray, np.ndarray]:
        """Řádky <ya, yb) snímku a jeho masky (maska se dopočítá jen pro tento pruh)."""
        frame = self.store.get_rows(i, ya, yb)
        if self._identity[i]:
            return frame, self._ones[ya:yb]
        warp = self.warps[i].copy()
        warp[:, 2] += warp[:, 1] * ya       # posun počátku o ya řádků
        raw = cv2.warpAffine(self._ones, warp, (self.shape[1], yb - ya),
                             flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
                             borderMode=cv2.BORDER_CONSTANT)
        return frame, (raw > 0.99).astype(np.float32)


def store_raw(load, n: int, store: FrameStore, progress=None, cancel=None) -> list[np.ndarray]:
    """Bez zarovnání: jen uloží snímky (kontrola rozměrů); vrací jednotkové matice."""
    shape = None
    for i in range(n):
        check(cancel)
        img = load(i)
        if shape is None:
            shape = img.shape
        elif img.shape != shape:
            raise ValueError(tr("Snímek #{0} má rozměr {1}, očekáváno {2}.",
                                i,
                                img.shape[:2],
                                shape[:2]))
        store.put(i, img)
        report(progress, i + 1, n, tr("načítání"))
    return [np.eye(2, 3, dtype=np.float32) for _ in range(n)]


def align_stream(load, n: int, store: FrameStore, motion: str = "affine",
                 match_brightness: bool = True, max_shift: float = 0.05,
                 max_scale: float = 0.10, progress=None, cancel=None,
                 ref_img: np.ndarray | None = None,
                 gains_out: list | None = None) -> list[np.ndarray]:
    """Zarovná snímky k prostřednímu a ukládá je do `store` (v paměti jsou jen 3 snímky).

    Každý snímek se zarovnává k už zarovnanému sousedovi (robustnější při velkém
    rozostření než přímé zarovnání ke vzdálené referenci). Vrací matice 2x3
    (souřadnice v referenčním snímku -> souřadnice v původním snímku i; použití:
    warpAffine s WARP_INVERSE_MAP). max_shift / max_scale: nejvyšší povolený posun
    (podíl rozměru) a změna měřítka; při překročení se použije identita a varování.
    """
    if motion not in MOTIONS:
        raise ValueError(tr("Neznámý typ pohybu {0!r}; povoleno {1}.",
                            motion,
                            sorted(MOTIONS)))
    if n < 1:
        raise ValueError(tr("Prázdný stack – žádné snímky ke zpracování."))
    if gains_out is not None and len(gains_out) < n:
        raise ValueError(tr("gains_out má {0} prvků, potřeba alespoň {1}.",
                            len(gains_out),
                            n))
    ref = n // 2
    check(cancel)
    if ref_img is None:
        ref_img = load(ref)
    h, w = ref_img.shape[:2]
    ones = np.ones((h, w), np.float32)
    store.put(ref, ref_img)
    if gains_out is not None:
        gains_out[ref] = 1.0
    warps: list = [None] * n
    warps[ref] = np.eye(2, 3, dtype=np.float32)
    ref_mean = float(cv2.cvtColor(ref_img, cv2.COLOR_RGB2GRAY).mean())
    ref_prep = _prep(ref_img)
    done = 1
    report(progress, done, n, tr("zarovnání"))
    for order in (range(ref - 1, -1, -1), range(ref + 1, n)):
        prev_prep = ref_prep
        for i in order:
            check(cancel)
            raw = load(i)
            if raw.shape != ref_img.shape:
                raise ValueError(
                    tr("Snímek #{0} má rozměr {1}, očekáváno {2}.",
                       i,
                       raw.shape[:2],
                       ref_img.shape[:2]))
            aligned = True
            try:
                warp = _ecc(prev_prep, _prep(raw), MOTIONS[motion])
                if not _plausible(warp, w, h, max_shift, max_scale):
                    raise cv2.error("implausible transform")
            except cv2.error:
                warnings.warn(tr("Zarovnání snímku {0} selhalo nebo bylo mimo limity; "
                                 "použita identita.",
                                 i), stacklevel=2)
                warp = np.eye(2, 3, dtype=np.float32)
                aligned = False
            img = _warp(raw, warp)
            valid = _warp(ones, warp, cv2.BORDER_CONSTANT) > 0.99
            gain = 1.0
            if match_brightness and valid.any():
                mean_i = float(cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)[valid].mean())
                gain = float(np.clip(ref_mean / max(mean_i, 1e-6), 0.5, 2.0))
                img = img * gain
            if gains_out is not None:
                gains_out[i] = gain
            img = np.clip(img, 0, 1)
            store.put(i, img)
            warps[i] = warp.astype(np.float32)
            if aligned:     # po selhání se další snímek zarovná k poslednímu úspěšnému
                prev_prep = _prep(img)
            done += 1
            report(progress, done, n, tr("zarovnání"))
    return warps


def align_stack_ex(frames: list[np.ndarray], motion: str = "affine",
                   match_brightness: bool = True, max_shift: float = 0.05,
                   max_scale: float = 0.10, progress=None, cancel=None):
    """Seznamová verze: vrací (snímky, masky platných pixelů, matice zarovnání)."""
    check_frames(frames)
    with FrameStore(len(frames), in_memory=True) as store:
        warps = align_stream(lambda i: frames[i], len(frames), store, motion, match_brightness,
                             max_shift, max_scale, progress, cancel)
        src = StoreSource(store, warps, frames[0].shape[:2])
        pairs = [src.get(i) for i in range(len(frames))]
    return [p[0] for p in pairs], [p[1] for p in pairs], warps


def align_stack(frames: list[np.ndarray], motion: str = "affine",
                match_brightness: bool = True, max_shift: float = 0.05,
                max_scale: float = 0.10, progress=None, cancel=None
                ) -> tuple[list[np.ndarray], list[np.ndarray]]:
    """Zarovná snímky k prostřednímu. Vrací (snímky, masky platných pixelů)."""
    out, masks, _ = align_stack_ex(frames, motion, match_brightness, max_shift, max_scale,
                                   progress, cancel)
    return out, masks
