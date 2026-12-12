"""Uživatelská složka (předvolby, log) – bez závislosti na Qt, aby šla použít i při pádu."""
from __future__ import annotations

import os
import sys
import traceback
from datetime import datetime
from pathlib import Path

LOG_MAX_BYTES = 1_000_000


def user_dir() -> Path:
    """Windows: %APPDATA%\\MicroStack, Linux: ~/.config/MicroStack, macOS: ~/Library/...

    Jinou složku lze zadat proměnnou prostředí MICROSTACK_CONFIG_DIR.
    """
    override = os.environ.get("MICROSTACK_CONFIG_DIR", "").strip()
    if override:
        return Path(override)
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(base) / "MicroStack"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "MicroStack"
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "MicroStack"


def log_path() -> Path:
    return user_dir() / "microstack.log"


def write_log(text: str, path: Path | None = None) -> Path | None:
    """Připíše záznam do logu (po překročení velikosti se začne znovu). Při chybě vrátí None."""
    target = path or log_path()
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        mode = "w" if target.exists() and target.stat().st_size > LOG_MAX_BYTES else "a"
        with open(target, mode, encoding="utf-8") as fh:
            fh.write(f"\n=== {datetime.now():%Y-%m-%d %H:%M:%S} ===\n{text.rstrip()}\n")
        return target
    except OSError:
        return None


def backup_corrupt(path: Path) -> Path | None:
    """Poškozený soubor přejmenuje na <název>.bad, aby ho další uložení nepřepsalo."""
    target = path.with_name(path.name + ".bad")
    try:
        os.replace(path, target)
    except OSError:
        return None
    return target


def format_exception(exc_type, exc, tb) -> str:
    return "".join(traceback.format_exception(exc_type, exc, tb))
