"""Korekce vinětace a nerovnoměrného osvětlení (flat-field)."""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from .i18n import tr

_PROXY = 256            # odhad se počítá v malém rozlišení
_GAIN_RANGE = (0.25, 4.0)


def _small(img: np.ndarray) -> np.ndarray:
    k = min(1.0, _PROXY / max(img.shape[:2]))
    return cv2.resize(img, None, fx=k, fy=k, interpolation=cv2.INTER_AREA) if k < 1 else img


def _require_rgb(img: np.ndarray) -> None:
    if img.ndim != 3 or img.shape[2] != 3:
        raise ValueError(tr("Flat-field vyžaduje RGB pole (h, w, 3), je {0}.",
                            img.shape))


def _require_mode(mode: str) -> None:
    if mode not in ("bright", "dark"):
        raise ValueError(tr("Neznámý režim pozadí {0!r}; povoleno 'bright' nebo 'dark'.",
                            mode))


def _gain_from_background(bg: np.ndarray) -> np.ndarray:
    mean = bg.reshape(-1, 3).mean(axis=0)
    gain = mean[None, None, :] / np.maximum(bg, 1e-3)
    return np.clip(gain, *_GAIN_RANGE).astype(np.float32)


def _poly_surface(bg: np.ndarray, degree: int) -> np.ndarray:
    """Hladký polynomiální povrch (po kanálech) proložený odhadem pozadí.

    Vinětace je hladká, takže polynom ji popíše i v rozích, kde by rozmazání s odrazem
    na okraji stmívání podhodnotilo.
    """
    h, w = bg.shape[:2]
    ys, xs = np.mgrid[0:h, 0:w]
    x = (xs.ravel() / max(w - 1, 1)) * 2 - 1
    y = (ys.ravel() / max(h - 1, 1)) * 2 - 1
    terms = [(i, j) for i in range(degree + 1) for j in range(degree + 1 - i)]
    design = np.stack([x ** i * y ** j for i, j in terms], axis=1)
    out = np.empty_like(bg, dtype=np.float32)
    for c in range(bg.shape[2]):
        coef, *_ = np.linalg.lstsq(design, bg[..., c].ravel().astype(np.float64), rcond=None)
        out[..., c] = (design @ coef).reshape(h, w)
    return np.maximum(out, 1e-3)


def estimate_background(img: np.ndarray, mode: str = "bright") -> np.ndarray:
    """Hladké osvětlení z obrazu bez preparátu.

    mode="bright": světlé pozadí (procházející světlo) – morfologické uzavření odstraní
    tmavé objekty menší než jádro; mode="dark": tmavé pozadí – otevření odstraní světlé.
    Objekty větší než ~15 % delší strany se odstranit nedají (použij referenční snímek).
    Výsledek je polynom 4. stupně, takže nepostihne ostré lokální vady (prach).
    """
    _require_mode(mode)
    _require_rgb(img)
    small = _small(img)
    side = max(small.shape[:2])
    ksize = max(3, int(0.15 * side) | 1)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (ksize, ksize))
    op = cv2.MORPH_CLOSE if mode == "bright" else cv2.MORPH_OPEN
    bg = cv2.morphologyEx(small, op, kernel)
    return _poly_surface(bg, degree=4)


@dataclass
class FlatField:
    gain: np.ndarray  # (h, w, 3) float32, nízké rozlišení, průměr ≈ 1

    def apply(self, img: np.ndarray) -> np.ndarray:
        _require_rgb(img)
        h, w = img.shape[:2]
        gain = self.gain
        if gain.shape[:2] != (h, w):
            gain = cv2.resize(gain, (w, h), interpolation=cv2.INTER_LINEAR)
        return np.clip(img * gain, 0, 1).astype(np.float32)

    @classmethod
    def from_reference(cls, ref_img: np.ndarray) -> FlatField:
        """Ze snímku prázdného pozadí (bez preparátu)."""
        _require_rgb(ref_img)
        small = _small(ref_img)
        # slabé vyhlazení (jen šum): stíny od prachu na senzoru se mají korigovat také
        bg = cv2.GaussianBlur(small, (0, 0), max(1.0, 0.006 * max(small.shape[:2])))
        return cls(_gain_from_background(bg))

    @classmethod
    def from_frames(cls, frames: list[np.ndarray], mode: str = "bright") -> FlatField:
        """Automaticky; z více snímků (různé dlaždice) se bere medián, který potlačí objekty."""
        _require_mode(mode)
        if not frames:
            raise ValueError(tr("Žádné snímky pro odhad pozadí."))
        bgs = [estimate_background(f, mode) for f in frames]
        shape = bgs[0].shape
        bgs = [b if b.shape == shape else cv2.resize(b, (shape[1], shape[0])) for b in bgs]
        return cls(_gain_from_background(np.median(np.stack(bgs), axis=0)))
