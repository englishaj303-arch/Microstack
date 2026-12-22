"""Profily objektivů (µm/px) a vykreslení měřítka, které se škáluje s rozlišením obrazu."""
from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from .atomic import atomic_target
from .i18n import tr


class CalibrationError(ValueError):
    pass


@dataclass(frozen=True)
class Profile:
    name: str
    um_per_px: float

    def __post_init__(self):
        if not self.name or len(self.name) > 64:
            raise CalibrationError(tr("Název profilu musí mít 1–64 znaků."))
        if not (isinstance(self.um_per_px, (int, float)) and math.isfinite(self.um_per_px)
                and self.um_per_px > 0):
            raise CalibrationError(tr("um_per_px musí být kladné konečné číslo."))


class CalibrationStore:
    """Profily uložené v JSON (calibrations.json)."""

    def __init__(self, profiles: list[Profile] | None = None):
        self.profiles: dict[str, Profile] = {p.name: p for p in profiles or []}

    def add(self, profile: Profile) -> None:
        self.profiles[profile.name] = profile

    def remove(self, name: str) -> None:
        self.profiles.pop(name, None)

    def get(self, name: str) -> Profile:
        try:
            return self.profiles[name]
        except KeyError:
            raise CalibrationError(tr("Profil {0!r} neexistuje.",
                                      name)) from None

    @classmethod
    def load(cls, path: str | Path) -> CalibrationStore:
        path = Path(path)
        if not path.exists():
            return cls()
        if path.stat().st_size > 1_000_000:
            raise CalibrationError(tr("Soubor kalibrací je neobvykle velký."))
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return cls([Profile(str(p["name"]), float(p["um_per_px"]))
                        for p in data["profiles"]])
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise CalibrationError(tr("Neplatný soubor kalibrací: {0}",
                                      exc)) from exc

    def save(self, path: str | Path) -> None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        data = {"schema": 1, "profiles": [{"name": p.name, "um_per_px": p.um_per_px}
                                          for p in self.profiles.values()]}
        with atomic_target(path) as tmp:
            tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def um_per_px_from_points(p1: tuple[float, float], p2: tuple[float, float],
                          distance_um: float) -> float:
    """Kalibrace dvěma body naklikanými na kalibračním sklíčku."""
    px = math.dist(p1, p2)
    if px <= 0 or distance_um <= 0:
        raise CalibrationError(tr("Body musí být různé a vzdálenost kladná."))
    return distance_um / px


def effective_um_per_px(um_per_px: float, scale: float = 1.0) -> float:
    """Při zmenšení obrazu (scale < 1) připadá na pixel větší fyzická vzdálenost."""
    if not 0 < scale <= 1:
        raise CalibrationError(tr("scale musí být v intervalu (0, 1]."))
    return um_per_px / scale


def format_length(um: float) -> str:
    return f"{um / 1000:g} mm" if um >= 1000 else f"{um:g} µm"


def nice_length_um(width_px: int, um_per_px: float, max_fraction: float = 0.2) -> float:
    """Největší 'hezká' délka (1, 2, 5 × 10^k µm) nepřesahující max_fraction šířky obrazu."""
    limit = width_px * um_per_px * max_fraction
    if limit <= 0:
        raise CalibrationError(tr("Neplatná šířka nebo měřítko."))
    exp = math.floor(math.log10(limit))
    for mant in (5, 2, 1):
        value = mant * 10.0 ** exp
        if value <= limit * (1 + 1e-9):
            return value
    return 10.0 ** exp  # nedosažitelné, pro úplnost


def draw_scale_bar(img: np.ndarray, um_per_px: float,
                   max_fraction: float = 0.2) -> tuple[np.ndarray, float]:
    """Vrátí kopii obrazu s měřítkem vlevo dole a použitou délku v µm.

    Tloušťka a písmo se odvozují od šířky obrazu, takže jsou čitelné i na mozaice
    o stovkách megapixelů. Štítek používá ASCII ('um'), protože písmo OpenCV nezná 'µ';
    GUI kreslí štítek přes Qt s 'µ'.
    """
    out = np.ascontiguousarray(img.copy())
    h, w = out.shape[:2]
    length_um = nice_length_um(w, um_per_px, max_fraction)
    length_px = max(1, round(length_um / um_per_px))
    thick = max(2, round(w * 0.004))
    margin = min(round(w * 0.03), max(4, h // 4))      # i na velmi nízkých obrazech uvnitř
    x0, y0 = margin, max(margin, h - margin)
    white, black = (1.0, 1.0, 1.0), (0.0, 0.0, 0.0)
    pad = max(1, thick // 2)
    cv2.line(out, (x0 - pad, y0), (x0 + length_px + pad, y0), black, thick + 2 * pad)
    cv2.line(out, (x0, y0), (x0 + length_px, y0), white, thick)
    label = format_length(length_um).replace("µ", "u")
    scale = max(0.4, max(12, 0.015 * w) / 22.0)
    t = max(1, round(scale * 2))
    font = cv2.FONT_HERSHEY_SIMPLEX
    (tw, th), base = cv2.getTextSize(label, font, scale, t + 2)
    pad_t = t + 3
    ph, pw = th + base + 2 * pad_t, tw + 2 * pad_t
    # OpenCV kreslí text jen do 8bitových obrazů -> vykreslit do masek a vložit přes alfa
    outline = np.zeros((ph, pw), np.uint8)
    fill = np.zeros((ph, pw), np.uint8)
    org = (pad_t, pad_t + th)
    cv2.putText(outline, label, org, font, scale, 255, t + 2, cv2.LINE_AA)
    cv2.putText(fill, label, org, font, scale, 255, t, cv2.LINE_AA)
    ty0 = max(0, y0 - 2 * thick - ph + pad_t)
    tx0 = x0 - pad_t
    tx0 = max(0, min(tx0, w - pw))
    ty1, tx1 = min(h, ty0 + ph), min(w, tx0 + pw)
    a_out = (outline[:ty1 - ty0, :tx1 - tx0].astype(np.float32) / 255.0)[..., None]
    a_fill = (fill[:ty1 - ty0, :tx1 - tx0].astype(np.float32) / 255.0)[..., None]
    region = out[ty0:ty1, tx0:tx1]
    region *= 1.0 - a_out
    region *= 1.0 - a_fill
    region += a_fill
    return out, length_um
