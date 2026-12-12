"""Pojmenovaný panel s pohledem: barevný štítek říká, co se v okně zobrazuje."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget


class ViewPane(QFrame):
    """Záhlaví (štítek + podrobnosti) nad `view`. `role` = "source" nebo "result"."""

    def __init__(self, title: str, role: str, view: QWidget):
        super().__init__()
        self.setObjectName("viewPane")
        self.view = view
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        header = QWidget()
        header.setObjectName("paneHeader")
        row = QHBoxLayout(header)
        row.setContentsMargins(6, 3, 6, 3)
        self.badge = QLabel(title)
        self.badge.setObjectName("paneBadge")
        self.badge.setProperty("role", role)
        self.detail = QLabel("")
        self.detail.setObjectName("paneDetail")
        self.detail.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        self.detail.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        row.addWidget(self.badge)
        row.addWidget(self.detail, 1)
        lay.addWidget(header)
        lay.addWidget(view, 1)

    def set_detail(self, text: str) -> None:
        self.detail.setText(text)
        self.detail.setToolTip(text)
