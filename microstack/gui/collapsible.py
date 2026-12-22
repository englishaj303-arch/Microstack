"""Sbalovací rámeček („rollbox“): záhlaví se šipkou, obsah se po kliknutí ukáže nebo schová."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QSizePolicy, QToolButton, QVBoxLayout, QWidget


class CollapsibleBox(QWidget):
    toggled = Signal(bool)

    def __init__(self, title: str, content: QWidget, expanded: bool = False):
        super().__init__()
        self._title = title
        self.content = content
        self.header = QToolButton()
        self.header.setObjectName("rollHeader")
        self.header.setCheckable(True)
        self.header.setChecked(expanded)
        self.header.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.header.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.header.toggled.connect(self._on_toggled)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.header)
        lay.addWidget(content)
        self._apply(expanded)

    def _apply(self, expanded: bool) -> None:
        self.content.setVisible(expanded)
        self.header.setArrowType(Qt.ArrowType.DownArrow if expanded else Qt.ArrowType.RightArrow)
        self.header.setText(self._title)

    def _on_toggled(self, expanded: bool) -> None:
        self._apply(expanded)
        self.toggled.emit(expanded)

    def is_expanded(self) -> bool:
        return self.header.isChecked()

    def set_expanded(self, expanded: bool) -> None:
        self.header.setChecked(expanded)

    def set_title(self, title: str) -> None:
        self._title = title
        self.header.setText(title)
