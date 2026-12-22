"""Kontrola volné paměti před velkými alokacemi (načtení snímku, sestavení mozaiky).

Bez předběžné kontroly může obří obraz spotřebovat veškerou paměť dřív, než Python vyhodí
MemoryError (Linux obvykle program rovnou ukončí); uživatel pak místo srozumitelné
zprávy ztratí rozdělanou práci.
"""
from __future__ import annotations

import ctypes
import sys
from pathlib import Path

from .i18n import tr

GIB = 1024 ** 3


class _MemStatus(ctypes.Structure):
    """Struktura MEMORYSTATUSEX z Windows API (na jiných systémech se nepoužívá)."""
    _fields_ = [("dwLength", ctypes.c_uint32), ("dwMemoryLoad", ctypes.c_uint32),
                ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]


def parse_meminfo(text: str) -> int | None:
    """Z obsahu /proc/meminfo vrátí MemAvailable v bajtech."""
    for line in text.splitlines():
        if line.startswith("MemAvailable:"):
            parts = line.split()
            if len(parts) >= 2 and parts[1].isdigit():
                return int(parts[1]) * 1024
    return None


def available_bytes() -> int | None:
    """Volná fyzická paměť v bajtech; None, pokud ji na tomto systému nelze zjistit."""
    try:
        if sys.platform == "win32":
            status = _MemStatus()
            status.dwLength = ctypes.sizeof(_MemStatus)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                return int(status.ullAvailPhys)
            return None
        meminfo = Path("/proc/meminfo")
        if meminfo.is_file():
            return parse_meminfo(meminfo.read_text("utf-8", errors="replace"))
    except (OSError, AttributeError, ValueError):
        return None
    return None


def require(needed: int, what: str, available: int | None = None) -> None:
    """Vyhodí MemoryError se srozumitelným textem, pokud `needed` bajtů není k dispozici."""
    if available is None:
        available = available_bytes()
    if available is None or needed <= available:
        return
    raise MemoryError(tr("Na {0} je potřeba přibližně {1:.1f} GB paměti, volných je jen "
                         "{2:.1f} GB. Zavři jiné programy, nebo použij menší snímky "
                         "(případně zmenšení při načtení).",
                         what,
                         needed / GIB,
                         available / GIB))
