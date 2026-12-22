"""Bezpečné zobrazování textů z nedůvěryhodných zdrojů (názvy z projektů, chybová hlášení).

Qt u QLabel, QMessageBox a tooltipů ve výchozím režimu „AutoText“ rozpozná text, který
vypadá jako HTML, a vykreslí ho – včetně obrázků z libovolné cesty a klikatelných odkazů.
Název dlaždice z cizího .mstack projektu by tak mohl vložit cizí obrázek nebo phishingový
odkaz. Proto se všechny texty s daty zobrazují jako čistý text (PlainText) a tooltipy se
escapují.
"""
from __future__ import annotations

import html

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QMessageBox, QWidget

_Button = QMessageBox.StandardButton


def _box(icon: QMessageBox.Icon, parent, title: str, text, buttons, default) -> _Button:
    box = QMessageBox(icon, title, str(text), buttons, parent)
    box.setTextFormat(Qt.TextFormat.PlainText)       # nikdy nevykreslovat HTML
    if default != _Button.NoButton:
        box.setDefaultButton(default)
    return _Button(box.exec())


def information(parent, title: str, text, buttons=_Button.Ok, default=_Button.NoButton) -> _Button:
    return _box(QMessageBox.Icon.Information, parent, title, text, buttons, default)


def warning(parent, title: str, text, buttons=_Button.Ok, default=_Button.NoButton) -> _Button:
    return _box(QMessageBox.Icon.Warning, parent, title, text, buttons, default)


def critical(parent, title: str, text, buttons=_Button.Ok, default=_Button.NoButton) -> _Button:
    return _box(QMessageBox.Icon.Critical, parent, title, text, buttons, default)


def question(parent, title: str, text, buttons=_Button.Yes | _Button.No,
             default=_Button.NoButton) -> _Button:
    return _box(QMessageBox.Icon.Question, parent, title, text, buttons, default)


def plain_labels(root: QWidget) -> None:
    """Všechny popisky pod `root` přepne na čistý text."""
    for label in root.findChildren(QLabel):
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setOpenExternalLinks(False)


def plain_tooltip(text: str) -> str:
    """Tooltip s neškodným obsahem: HTML-escapovaný text zabalený do <qt>…</qt>."""
    return f"<qt>{html.escape(str(text))}</qt>"
