"""8bitová zobrazovací pyramida s tone-mappingem z 16 bitů (bez závislosti na Qt).

Plná data (uint16 / float32) zůstávají beze změny pro export a retuš; zobrazuje se jen
8bitová pyramida. Úroveň 0 se z originálu převádí až pro zobrazenou oblast.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import cv2
import numpy as np

from ..i18n import tr


def tone_map_to_8bit(img: np.ndarray, gamma: float = 1.0,
                     black: float = 0.0, white: float = 1.0) -> np.ndarray:
    """uint16 / uint8 / float32 (0..1) -> uint8; volitelně úrovně černé/bílé a gamma."""
    if img.dtype == np.uint8 and gamma == 1.0 and black == 0.0 and white == 1.0:
        return img
    if img.dtype == np.uint16:
        x = img.astype(np.float32) / 65535.0
    elif img.dtype == np.uint8:
        x = img.astype(np.float32) / 255.0
    else:
        x = np.nan_to_num(img.astype(np.float32), nan=0.0, posinf=1.0, neginf=0.0)
    if black != 0.0 or white != 1.0:
        x = (x - black) / max(white - black, 1e-6)
    x = np.clip(x, 0.0, 1.0)
    if gamma != 1.0:
        x = x ** (1.0 / gamma)
    return (x * 255.0 + 0.5).astype(np.uint8)


@dataclass(frozen=True)
class Tone:
    """Živé úpravy zobrazení (neničí data): černý bod, bílý bod (0..1), gamma, kontrast."""
    black: float = 0.0
    white: float = 1.0
    gamma: float = 1.0
    contrast: float = 0.0           # -1..1

    def __post_init__(self):
        if not (0.0 <= self.black < self.white <= 1.0):
            raise ValueError(tr("Musí platit 0 <= černý bod < bílý bod <= 1."))
        if not 0.1 <= self.gamma <= 10.0:
            raise ValueError(tr("Gamma musí být v rozsahu 0,1–10."))
        if not -1.0 <= self.contrast <= 1.0:
            raise ValueError(tr("Kontrast musí být v rozsahu -1..1."))

    @property
    def is_identity(self) -> bool:
        return (self.black, self.white, self.gamma, self.contrast) == (0.0, 1.0, 1.0, 0.0)


def apply_tone(img: np.ndarray, tone: Tone) -> np.ndarray:
    """uint16 / uint8 / float32 -> uint8 podle `tone` (kontrast = sigmoidní S-křivka kolem 0,5)."""
    out = tone_map_to_8bit(img, tone.gamma, tone.black, tone.white)
    if tone.contrast:
        x = out.astype(np.float32) / 255.0
        k = 1.0 + 3.0 * abs(tone.contrast)
        if tone.contrast > 0:
            lo, hi = 1 / (1 + math.exp(k * 0.5)), 1 / (1 + math.exp(-k * 0.5))
            x = (1 / (1 + np.exp(-k * (x - 0.5))) - lo) / (hi - lo)
        else:
            x = 0.5 + np.arctanh(np.clip((x - 0.5) * 2 * math.tanh(k * 0.5), -0.999999, 0.999999)) \
                / k
        out = (np.clip(x, 0, 1) * 255.0 + 0.5).astype(np.uint8)
    return out


def histogram(img: np.ndarray, bins: int = 256, max_side: int = 1024) -> np.ndarray:
    """Histogram jasu (průměr kanálů) v rozsahu 0..1, vrací počty (bins,)."""
    step = max(1, max(img.shape[:2]) // max_side)
    sub = img[::step, ::step]
    x = sub.astype(np.float32)
    if sub.dtype == np.uint16:
        x /= 65535.0
    elif sub.dtype == np.uint8:
        x /= 255.0
    lum = x.mean(axis=2) if x.ndim == 3 else x
    counts, _ = np.histogram(np.clip(lum, 0, 1), bins=bins, range=(0.0, 1.0))
    return counts


def auto_levels(img: np.ndarray, clip: float = 0.001) -> tuple[float, float]:
    """Černý a bílý bod z histogramu (ořízne `clip` podíl pixelů na každém konci)."""
    counts = histogram(img, 1024).astype(np.float64)
    total = counts.sum()
    if total == 0:
        return 0.0, 1.0
    cum = np.cumsum(counts) / total
    lo = int(np.searchsorted(cum, clip))
    hi = int(np.searchsorted(cum, 1.0 - clip))
    black, white = lo / 1024.0, (hi + 1) / 1024.0
    if white - black < 0.01:
        return 0.0, 1.0
    return float(black), float(min(white, 1.0))


class ImagePyramid:
    def __init__(self, source: np.ndarray, min_side: int = 256, gamma: float = 1.0,
                 tone: Tone | None = None):
        self.source = source
        self.gamma = gamma
        self.tone = tone if tone is not None else Tone(gamma=gamma)
        h, w = source.shape[:2]
        self.size = (w, h)
        count = max(1, int(math.log2(max(min(h, w) / min_side, 1))) + 1)
        self.levels: list[np.ndarray | None] = [None]   # úroveň 0 se počítá na požádání
        for k in range(1, count):
            small = cv2.resize(source, None, fx=1 / 2 ** k, fy=1 / 2 ** k,
                               interpolation=cv2.INTER_AREA)
            self.levels.append(apply_tone(small, self.tone))

    def update_region(self, x0: int, y0: int, x1: int, y1: int) -> None:
        """Přepočítá zmenšené úrovně pro oblast, která se změnila (např. po retuši)."""
        w, h = self.size
        x0, y0, x1, y1 = max(0, x0), max(0, y0), min(w, x1), min(h, y1)
        if x1 <= x0 or y1 <= y0:
            return
        for k in range(1, len(self.levels)):
            f = 2 ** k
            lv = self.levels[k]
            lh, lw = lv.shape[:2]
            xa, ya = x0 // f, y0 // f
            xb, yb = min(lw, -(-x1 // f)), min(lh, -(-y1 // f))
            if xb <= xa or yb <= ya:
                continue
            part = self.source[ya * f:min(h, yb * f), xa * f:min(w, xb * f)]
            small = cv2.resize(part, (xb - xa, yb - ya), interpolation=cv2.INTER_AREA)
            lv[ya:yb, xa:xb] = apply_tone(small, self.tone)

    def level_for_scale(self, scale: float) -> int:
        """Nejhrubší úroveň, která ještě není řidší než požadované zvětšení."""
        if scale <= 0:
            raise ValueError(tr("scale musí být kladné."))
        k = int(math.floor(math.log2(1.0 / scale))) if scale < 1 else 0
        return int(min(max(k, 0), len(self.levels) - 1))

    def region(self, x0: int, y0: int, x1: int, y1: int, scale: float) -> tuple[np.ndarray, int]:
        """Oblast v souřadnicích originálu -> (8bitový výřez, použitá úroveň)."""
        w, h = self.size
        x0, y0, x1, y1 = max(0, x0), max(0, y0), min(w, x1), min(h, y1)
        if x1 <= x0 or y1 <= y0:
            raise ValueError(tr("Prázdná oblast."))
        k = self.level_for_scale(scale)
        if k == 0:
            return apply_tone(self.source[y0:y1, x0:x1], self.tone), 0
        f = 2 ** k
        lv = self.levels[k]
        return lv[y0 // f:-(-y1 // f), x0 // f:-(-x1 // f)], k

    def set_tone(self, tone: Tone) -> None:
        """Změní jen zobrazení: přepočte zmenšené úrovně; zdrojová data zůstanou beze změny."""
        self.tone = tone
        small = self.source
        for k in range(1, len(self.levels)):
            # každá úroveň vzniká z předchozí (zdroj se čte jen jednou)
            small = cv2.resize(small, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
            target = self.levels[k]
            if small.shape[:2] != target.shape[:2]:      # liché rozměry: stejný tvar jako dřív
                small = cv2.resize(small, (target.shape[1], target.shape[0]),
                                   interpolation=cv2.INTER_AREA)
            self.levels[k] = apply_tone(small, tone)
