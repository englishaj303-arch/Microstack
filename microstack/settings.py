"""Uživatelské předvolby (settings.json) a šablona názvu souboru."""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, fields, replace
from datetime import datetime
from pathlib import Path

from .align import MOTIONS
from .atomic import atomic_target
from .i18n import LANGUAGES, tr
from .pipeline import StackConfig
from .strips import MIN_ROWS

MAGNIFIER_SIZES = ("small", "medium", "large")


class SettingsError(ValueError):
    pass


@dataclass
class Settings:
    # General
    mouse_speed: int = 100               # % (rychlost zoomu kolečkem), 10–500
    magnifier_size: str = "medium"
    dpi: int = 300                       # zapisuje se do TIFF
    filename_template: str = "[DATE] [TIME] ([PARAMS])"
    jpeg_quality: int = 95
    # Autoadjustments
    max_shift_pct: float = 5.0           # nejvyšší povolený posun při zarovnání (% rozměru)
    max_scale_pct: float = 10.0          # nejvyšší změna měřítka (%)
    motion: str = "affine"
    # Performance
    cache_dir: str | None = None
    memory_limit_mb: int = 2000
    strip_rows: int | None = None        # None = automaticky, 0 = nikdy
    language: str = "cs"                 # jazyk rozhraní: cs / en (platí po restartu)
    # Calibration
    last_profile: str | None = None

    def __post_init__(self):
        def whole(*names: str) -> None:
            for name in names:          # bool je v Pythonu podtyp int, proto zvlášť
                value = getattr(self, name)
                if isinstance(value, bool) or not isinstance(value, int):
                    raise SettingsError(tr("{0} musí být celé číslo.",
                                           name))

        whole("mouse_speed", "dpi", "jpeg_quality", "memory_limit_mb")
        if self.strip_rows is not None:
            whole("strip_rows")
        for name in ("max_shift_pct", "max_scale_pct"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int | float):
                raise SettingsError(tr("{0} musí být číslo.",
                                       name))
        checks = [
            (isinstance(self.language, str) and self.language in LANGUAGES,
             tr("Neznámý jazyk.")),
            (10 <= self.mouse_speed <= 500, tr("mouse_speed musí být 10–500.")),
            (self.magnifier_size in MAGNIFIER_SIZES, tr("Neznámá velikost lupy.")),
            (30 <= self.dpi <= 2400, tr("dpi musí být 30–2400.")),
            (1 <= self.jpeg_quality <= 100, tr("jpeg_quality musí být 1–100.")),
            (0 < self.max_shift_pct <= 50, tr("max_shift_pct musí být v intervalu (0, 50>.")),
            (0 < self.max_scale_pct <= 50, tr("max_scale_pct musí být v intervalu (0, 50>.")),
            (self.memory_limit_mb >= 100, tr("memory_limit_mb musí být alespoň 100.")),
            (self.strip_rows is None or self.strip_rows == 0 or self.strip_rows >= MIN_ROWS,
             tr("strip_rows musí být None, 0 nebo alespoň {0}.", MIN_ROWS)),
            (isinstance(self.filename_template, str) and 0 < len(self.filename_template) <= 200,
             tr("Šablona názvu musí mít 1–200 znaků.")),
            (self.motion in MOTIONS, tr("Neznámý typ pohybu.")),
            (self.cache_dir is None or isinstance(self.cache_dir, str),
             tr("cache_dir musí být text nebo prázdné.")),
            (self.last_profile is None or isinstance(self.last_profile, str),
             tr("last_profile musí být text nebo prázdné.")),
        ]
        for ok, message in checks:
            if not ok:
                raise SettingsError(message)

    def apply_to(self, cfg: StackConfig) -> StackConfig:
        """Přenese předvolby (limity zarovnání, paměť, cache, pruhy) do nastavení výpočtu."""
        return replace(cfg, max_shift=self.max_shift_pct / 100, max_scale=self.max_scale_pct / 100,
                       motion=self.motion, cache_dir=self.cache_dir or None,
                       memory_limit_mb=self.memory_limit_mb, strip_rows=self.strip_rows)

    @classmethod
    def load(cls, path: str | Path) -> Settings:
        """Chybějící soubor = výchozí hodnoty; poškozený nebo neplatný soubor = SettingsError."""
        path = Path(path)
        if not path.exists():
            return cls()
        try:
            if path.stat().st_size > 1_000_000:
                raise SettingsError(tr("Soubor předvoleb je neobvykle velký."))
            data = json.loads(path.read_text(encoding="utf-8"))
            known = {f.name for f in fields(cls)}
            return cls(**{k: v for k, v in data.items() if k in known})
        except (OSError, ValueError, TypeError) as exc:
            if isinstance(exc, SettingsError):
                raise
            raise SettingsError(tr("Neplatný soubor předvoleb: {0}",
                                   exc)) from exc

    def save(self, path: str | Path) -> None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with atomic_target(path) as tmp:
            tmp.write_text(json.dumps(asdict(self), indent=2, ensure_ascii=False),
                           encoding="utf-8")


_FORBIDDEN = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
             *(f"LPT{i}" for i in range(1, 10))}


def saved_language(path: str | Path) -> str:
    """Jazyk z předvoleb; chybějící nebo poškozený soubor = čeština (nikdy nevyhazuje)."""
    try:
        return Settings.load(path).language
    except SettingsError:
        return "cs"


def sanitize_filename(name: str, max_len: int = 150) -> str:
    """Odstraní znaky zakázané ve Windows i jinde (včetně lomítek, tedy bez path traversal);
    zachová mezery a závorky; vyhrazená jména Windows (CON, NUL, COM1 …) dostanou prefix."""
    cleaned = (_FORBIDDEN.sub("", name).strip(" .")[:max_len]).rstrip(" .") or "output"
    if cleaned.split(".")[0].upper() in _RESERVED:
        cleaned = "_" + cleaned
    return cleaned


def expand_template(template: str, params: dict[str, str] | None = None,
                    now: datetime | None = None) -> str:
    """[DATE] -> RRRR-MM-DD, [TIME] -> HH-MM-SS, ostatní značky z `params` (např. [PARAMS],
    [NAME]); neznámé značky se odstraní. Výsledek je platný název souboru."""
    now = now or datetime.now()  # noqa: DTZ005 – místní čas je tady žádoucí
    values = {"DATE": now.strftime("%Y-%m-%d"), "TIME": now.strftime("%H-%M-%S")}
    values.update({k.upper(): str(v) for k, v in (params or {}).items()})
    emptied = []

    def fill(match: re.Match) -> str:
        value = values.get(match.group(1).upper(), "")
        if not value:
            emptied.append(match.group(0))
        return value

    text = re.sub(r"\(\s*\)", "", re.sub(r"\[([A-Za-z_]+)\]", fill, template)).strip()
    if emptied:                     # po prázdné značce nezůstane viset oddělovač
        text = text.strip(" -_,;+")
    return sanitize_filename(text)
