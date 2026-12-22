"""Spouštění úloh na pozadí (QThreadPool) s průběhem a zrušením."""
from __future__ import annotations

from PySide6.QtCore import QObject, QRunnable, Signal, Slot

from ..i18n import tr
from ..tasks import Cancelled, CancelToken


class WorkerSignals(QObject):
    progress = Signal(float, str)   # podíl 0..1, text
    finished = Signal(object)
    failed = Signal(str)


class Worker(QRunnable):
    """fn(progress, cancel) -> výsledek. Instanci drží volající, dokud úloha neskončí."""

    def __init__(self, fn):
        super().__init__()
        self.setAutoDelete(False)
        self.fn = fn
        self.cancel = CancelToken()
        self.signals = WorkerSignals()

    @Slot()
    def run(self) -> None:
        def progress(done: float, total: float = 1.0, text: str = "") -> None:
            self.signals.progress.emit(float(done) / max(float(total), 1e-12), text)

        try:
            result = self.fn(progress, self.cancel)
        except Cancelled:
            self.signals.failed.emit(tr("Úloha byla zrušena."))
        except Exception as exc:  # noqa: BLE001 – hranice vlákna: chyba se předá GUI
            self.signals.failed.emit(f"{type(exc).__name__}: {exc}")
        else:
            self.signals.finished.emit(result)
