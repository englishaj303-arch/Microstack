"""Pojmenovaný panel s pohledem: barevný štítek říká, co se v okně zobrazuje."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from . import safe


class ViewPane(QFrame):
    """Záhlaví (štítek + podrobnosti) nad `view`. `role` = "source" nebo "result"."""

    def __init__(self, title: str, role: str, view: QWidget):
        super().__init__()
        self.setObjectName("viewPane")
        self.view = view
        self._busy: QLabel | None = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        header = QWidget()
        header.setObjectName("paneHeader")
        row = QHBoxLayout(header)
        row.setContentsMargins(6, 3, 6, 3)
        self.badge = QLabel(title)
        self.badge.setTextFormat(Qt.TextFormat.PlainText)
        self.badge.setObjectName("paneBadge")
        self.badge.setProperty("role", role)
        self.detail = QLabel("")
        self.detail.setTextFormat(Qt.TextFormat.PlainText)
        self.detail.setObjectName("paneDetail")
        self.detail.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        self.detail.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        row.addWidget(self.badge)
        row.addWidget(self.detail, 1)
        lay.addWidget(header)
        lay.addWidget(view, 1)

    def set_busy(self, text: str | None) -> None:
        """Přes pohled se ukáže nápis o probíhajícím výpočtu; None = zase schovat."""
        if text is None:
            if self._busy is not None:
                self._busy.hide()
            return
        if self._busy is None:
            self._busy = QLabel(self.view)
            self._busy.setTextFormat(Qt.TextFormat.PlainText)
            self._busy.setObjectName("busyOverlay")
            self._busy.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self._busy.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._busy.setText(text)
        self._busy.setGeometry(self.view.rect())
        self._busy.raise_()
        self._busy.show()

    def resizeEvent(self, event) -> None:  # noqa: N802 – název dán Qt
        super().resizeEvent(event)
        if self._busy is not None and self._busy.isVisible():
            self._busy.setGeometry(self.view.rect())

    def set_detail(self, text: str) -> None:
        self.detail.setText(text)
        self.detail.setToolTip(safe.plain_tooltip(text) if text else "")
