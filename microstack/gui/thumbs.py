"""Miniatury zdrojových snímků: načítají se na pozadí ve dvou vláknech a ukládají do cache."""
from __future__ import annotations

from collections.abc import Callable

import cv2
import numpy as np
from PySide6.QtCore import QObject, QThreadPool
from PySide6.QtGui import QIcon, QImage, QPixmap

from ..files import load_image
from .qt_tasks import Worker
from .tile_pyramid import tone_map_to_8bit
from .viewport import to_qimage

THUMB_SIDE = 64
MAX_REQUESTS = 300           # u obřích sad se miniatury načtou jen pro prvních 300 snímků


def make_thumbnail(path: str, side: int = THUMB_SIDE) -> QImage:
    """Zmenšený náhled snímku (8 bitů RGB) jako QImage; bezpečné volat z vlákna."""
    img = load_image(path)[0]
    k = side / max(img.shape[:2])
    small = cv2.resize(img, None, fx=k, fy=k, interpolation=cv2.INTER_AREA) if k < 1 else img
    return to_qimage(np.ascontiguousarray(tone_map_to_8bit(small)))


class ThumbLoader(QObject):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.pool = QThreadPool()
        self.pool.setMaxThreadCount(2)       # miniatury nesmí zablokovat render
        self.cache: dict[str, QIcon] = {}
        self._pending: set[str] = set()
        self._workers: set[Worker] = set()

    def request(self, paths: list[str], on_ready: Callable[[str, QIcon], None]) -> None:
        """Pro každou cestu zavolá `on_ready(cesta, ikona)` – ihned z cache, nebo později."""
        for path in paths[:MAX_REQUESTS]:
            if path in self.cache:
                on_ready(path, self.cache[path])
            elif path not in self._pending:
                self._pending.add(path)
                self._start(path, on_ready)

    def _start(self, path: str, on_ready) -> None:
        worker = Worker(lambda progress, cancel, p=path: make_thumbnail(p))
        self._workers.add(worker)

        def done(image) -> None:
            self._workers.discard(worker)
            self._pending.discard(path)
            icon = QIcon(QPixmap.fromImage(image))
            self.cache[path] = icon
            on_ready(path, icon)

        def failed(_message: str) -> None:           # nečitelný snímek: miniatura prostě chybí
            self._workers.discard(worker)
            self._pending.discard(path)

        worker.signals.finished.connect(done)
        worker.signals.failed.connect(failed)
        self.pool.start(worker)

    def shutdown(self) -> None:
        self.pool.clear()
        self.pool.waitForDone(3000)
