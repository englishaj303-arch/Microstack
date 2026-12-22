"""Hloubková mapa z metody B: výškový profil podél úsečky a stínovaný reliéf (hillshade).

Depth mapa je normalizovaná 0..1 (index snímku / (n-1)). Skutečnou výšku v µm dá vynásobení
rozsahem ostření: (n_frames - 1) × krok ostření v ose Z (µm).
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import cv2
import numpy as np

from .i18n import tr


@dataclass
class Profile:
    distance: np.ndarray        # vzdálenost od začátku úsečky (µm, nebo px bez kalibrace)
    height: np.ndarray          # relativní výška (µm, nebo 0..1 bez kroku Z)
    unit_xy: str
    unit_z: str

    @property
    def relief(self) -> float:
        """Rozdíl nejvyššího a nejnižšího bodu profilu."""
        if self.height.size == 0:
            return 0.0
        return float(self.height.max() - self.height.min())


def z_range_um(n_frames: int, z_step_um: float | None) -> float | None:
    """Celkový rozsah osy Z v µm; None, pokud krok neznáme."""
    if z_step_um is None:
        return None
    if not (math.isfinite(z_step_um) and z_step_um > 0):
        raise ValueError(tr("Krok ostření musí být kladné číslo."))
    if n_frames < 2:
        raise ValueError(tr("Pro výšku jsou potřeba alespoň 2 snímky."))
    return (n_frames - 1) * z_step_um


def height_map(depth: np.ndarray, n_frames: int, z_step_um: float | None) -> np.ndarray:
    """Depth 0..1 -> výška v µm (nebo beze změny, pokud krok Z neznáme)."""
    rng = z_range_um(n_frames, z_step_um)
    return depth.astype(np.float32) * (rng if rng is not None else 1.0)


def line_profile(depth: np.ndarray, p0: tuple[float, float], p1: tuple[float, float],
                 n_frames: int = 0, z_step_um: float | None = None,
                 um_per_px: float | None = None, samples: int | None = None) -> Profile:
    """Výškový profil mezi body p0 a p1 (x, y v pixelech depth mapy; bilineární vzorkování)."""
    if depth.ndim != 2:
        raise ValueError(tr("Depth mapa musí být 2D pole."))
    h, w = depth.shape
    pts = np.asarray([p0, p1], dtype=np.float64)
    if not np.all(np.isfinite(pts)):
        raise ValueError(tr("Souřadnice úsečky musí být konečná čísla."))
    if np.any(pts[:, 0] < 0) or np.any(pts[:, 0] > w - 1) or np.any(pts[:, 1] < 0) \
            or np.any(pts[:, 1] > h - 1):
        raise ValueError(tr("Úsečka leží mimo obraz."))
    length = float(math.hypot(p1[0] - p0[0], p1[1] - p0[1]))
    if length < 1.0:
        raise ValueError(tr("Úsečka je příliš krátká."))
    count = samples or max(2, int(math.ceil(length)) + 1)
    xs = np.linspace(p0[0], p1[0], count).astype(np.float32)
    ys = np.linspace(p0[1], p1[1], count).astype(np.float32)
    vals = cv2.remap(depth.astype(np.float32), xs[None, :], ys[None, :], cv2.INTER_LINEAR)[0]
    dist = np.linspace(0.0, length, count)
    unit_xy = "px"
    if um_per_px is not None:
        if not (math.isfinite(um_per_px) and um_per_px > 0):
            raise ValueError(tr("um_per_px musí být kladné číslo."))
        dist, unit_xy = dist * um_per_px, "µm"
    rng = z_range_um(n_frames, z_step_um) if z_step_um is not None else None
    height = vals * rng if rng is not None else vals
    return Profile(dist, height.astype(np.float64), unit_xy, "µm" if rng is not None else "rel.")


def hillshade(depth: np.ndarray, azimuth: float = 315.0, altitude: float = 45.0,
              z_scale: float = 1.0, smooth: float = 1.0) -> np.ndarray:
    """Stínovaný reliéf jako uint8 (0..255). `z_scale` zvýrazňuje výšku vůči rozměrům v px."""
    if depth.ndim != 2:
        raise ValueError(tr("Depth mapa musí být 2D pole."))
    if not 0.0 <= altitude <= 90.0:
        raise ValueError(tr("Výška světla musí být v rozsahu 0–90°."))
    if not all(math.isfinite(v) for v in (azimuth, z_scale, smooth)) or smooth < 0:
        raise ValueError(tr("Azimut a zvýraznění musí být konečná čísla, vyhlazení nezáporné."))
    z = depth.astype(np.float32)
    if smooth > 0:
        z = cv2.GaussianBlur(z, (0, 0), smooth)
    dzdy, dzdx = np.gradient(z * np.float32(z_scale))
    az, alt = math.radians(360.0 - azimuth + 90.0), math.radians(altitude)
    slope = np.arctan(np.hypot(dzdx, dzdy))
    aspect = np.arctan2(dzdy, -dzdx)
    shade = (math.sin(alt) * np.cos(slope)
             + math.cos(alt) * np.sin(slope) * np.cos(az - aspect))
    return (np.clip(shade, 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)


def hillshade_rgb(depth: np.ndarray, **kw) -> np.ndarray:
    return np.repeat(hillshade(depth, **kw)[..., None], 3, axis=2)
