"""Sledování složky z mikroskopu (Live Capture) – jádro bez Qt.

`FolderMonitor` hlásí nové snímky teprve ve chvíli, kdy se jejich velikost mezi dvěma
kontrolami nezměnila (kamera soubor ještě zapisuje). `LiveCapture` je ukládá do aktuální
dlaždice a rozhoduje, kdy vyrenderovat náhled (po odmlce, nebo ručně).
"""
from __future__ import annotations

import time
from pathlib import Path

from .files import IMG_EXT, natural_key
from .i18n import tr


class FolderMonitor:
    def __init__(self, folder: str | Path, ignore_existing: bool = True):
        self.folder = Path(folder)
        if not self.folder.is_dir():
            raise ValueError(tr("Složka neexistuje: {0}",
                                self.folder))
        self._sizes: dict[Path, int] = {}
        self._seen: set[Path] = set()
        if ignore_existing:
            self._seen = set(self._images())

    def _images(self) -> list[Path]:
        try:
            return [p for p in self.folder.iterdir()
                    if p.is_file() and p.suffix.lower() in IMG_EXT]
        except OSError:
            return []

    def poll(self) -> list[Path]:
        """Nové, dopsané snímky od minulé kontroly (v přirozeném pořadí názvů)."""
        ready = []
        current = set(self._images())
        for path in sorted(current - self._seen, key=natural_key):
            try:
                size = path.stat().st_size
            except OSError:
                continue
            if size > 0 and self._sizes.get(path) == size:
                ready.append(path)
                self._seen.add(path)
                self._sizes.pop(path, None)
            else:
                self._sizes[path] = size
        for gone in set(self._sizes) - current:
            del self._sizes[gone]
        return ready


class LiveCapture:
    """Skupiny dlaždic sestavované za běhu; nová dlaždice začne na požádání."""

    def __init__(self, idle_seconds: float = 4.0, min_new_frames: int = 3, clock=time.monotonic):
        if idle_seconds <= 0 or min_new_frames < 1:
            raise ValueError(tr("idle_seconds i min_new_frames musí být kladné."))
        self.groups: dict[str, list[Path]] = {}
        self.idle_seconds, self.min_new_frames = idle_seconds, min_new_frames
        self._clock = clock
        self._last_new = None
        self._since_preview = 0
        self.current: str | None = None

    def new_tile(self) -> str:
        name = f"Tile_{len(self.groups) + 1}"
        self.groups[name] = []
        self.current = name
        self._since_preview = 0
        return name

    def add(self, files: list[Path]) -> None:
        if not files:
            return
        if self.current is None:
            self.new_tile()
        self.groups[self.current].extend(files)
        self._since_preview += len(files)
        self._last_new = self._clock()

    def preview_due(self) -> bool:
        """True jednou po odmlce kamery, pokud od minulého náhledu přibyly alespoň 3 snímky."""
        if (self.current is None or self._last_new is None
                or self._since_preview < self.min_new_frames
                or len(self.groups[self.current]) < 2):
            return False
        return self._clock() - self._last_new >= self.idle_seconds

    def mark_previewed(self) -> None:
        self._since_preview = 0

    def current_group(self) -> dict[str, list[Path]]:
        """Jen aktuální dlaždice (pro rychlý náhled)."""
        return {self.current: list(self.groups[self.current])} if self.current else {}
