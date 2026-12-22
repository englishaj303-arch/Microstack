"""Jednoduché obrysové ikony kreslené kódem (bez souborů s obrázky)."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPolygonF

from ..i18n import tr

NORMAL = "#d4d4d4"
DISABLED = "#7a7a7a"
GREEN = "#5fbf5f"


def _poly(*pts) -> QPolygonF:
    return QPolygonF([QPointF(x, y) for x, y in pts])


def _page(p: QPainter) -> None:
    p.drawPolyline(_poly((6, 3), (14, 3), (19, 8), (19, 21), (6, 21), (6, 3)))
    p.drawPolyline(_poly((14, 3), (14, 8), (19, 8)))


def _draw(name: str, p: QPainter) -> None:
    if name == "open":                       # stránka s plusem
        _page(p)
        p.drawLine(QPointF(12.5, 11), QPointF(12.5, 18))
        p.drawLine(QPointF(9, 14.5), QPointF(16, 14.5))
    elif name == "remove":                   # stránka s mínusem
        _page(p)
        p.drawLine(QPointF(9, 14.5), QPointF(16, 14.5))
    elif name == "clear":                    # křížek
        p.drawLine(QPointF(6, 6), QPointF(18, 18))
        p.drawLine(QPointF(18, 6), QPointF(6, 18))
    elif name == "side":                     # dvě okna vedle sebe
        p.drawRoundedRect(QRectF(3, 5, 8, 14), 1.5, 1.5)
        p.drawRoundedRect(QRectF(13, 5, 8, 14), 1.5, 1.5)
    elif name == "stack":                    # dvě okna pod sebou
        p.drawRoundedRect(QRectF(4, 3, 16, 8), 1.5, 1.5)
        p.drawRoundedRect(QRectF(4, 13, 16, 8), 1.5, 1.5)
    elif name == "single":                   # jedno okno (jen výsledek)
        p.drawRoundedRect(QRectF(4, 4, 16, 16), 1.5, 1.5)
        p.drawEllipse(QRectF(9, 9, 6, 6))
    elif name == "render":                   # prázdný trojúhelník „přehrát“
        p.drawPolygon(_poly((7, 4), (19, 12), (7, 20)))
    elif name == "help":
        p.drawEllipse(QRectF(3.5, 3.5, 17, 17))
        path = QPainterPath(QPointF(9.5, 10))
        path.cubicTo(9.5, 6.5, 14.5, 6.5, 14.5, 10)
        path.cubicTo(14.5, 12, 12, 12, 12, 14.5)
        p.drawPath(path)
        p.drawPoint(QPointF(12, 17.5))
    elif name == "save":                     # disketa
        p.drawPolyline(_poly((4, 4), (17, 4), (20, 7), (20, 20), (4, 20), (4, 4)))
        p.drawRect(QRectF(8, 4, 7, 5))
        p.drawRect(QRectF(7, 13, 10, 7))
    elif name == "settings":                 # ozubené kolo (zjednodušeně)
        p.drawEllipse(QRectF(8, 8, 8, 8))
        for k in range(8):
            p.save()
            p.translate(12, 12)
            p.rotate(45 * k)
            p.drawLine(QPointF(0, -6), QPointF(0, -9))
            p.restore()
    elif name == "up":
        p.drawPolyline(_poly((6, 15), (12, 9), (18, 15)))
    elif name == "down":
        p.drawPolyline(_poly((6, 9), (12, 15), (18, 9)))
    elif name == "fit":                      # rohy rámečku
        for sx, sy in ((1, 1), (-1, 1), (1, -1), (-1, -1)):
            x, y = 12 + sx * 8, 12 + sy * 7
            p.drawPolyline(_poly((x - sx * 4, y), (x, y), (x, y - sy * 4)))
    elif name == "zoom_in":
        p.drawLine(QPointF(5, 12), QPointF(19, 12))
        p.drawLine(QPointF(12, 5), QPointF(12, 19))
    elif name == "zoom_out":
        p.drawLine(QPointF(5, 12), QPointF(19, 12))
    elif name == "one":                      # 1:1
        p.drawPolyline(_poly((7, 8), (10, 6), (10, 18)))
        p.drawPoint(QPointF(14, 10))
        p.drawPoint(QPointF(14, 15))
        p.drawPolyline(_poly((17, 8), (20, 6), (20, 18)))
    else:
        raise ValueError(tr("Neznámá ikona: {0}", name))


def _pixmap(name: str, color: str, size: int) -> QPixmap:
    ratio = 2
    pix = QPixmap(size * ratio, size * ratio)
    pix.setDevicePixelRatio(ratio)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    try:                                     # painter se musí ukončit i při chybě (jinak pád Qt)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.scale(size / 24.0, size / 24.0)
        pen = QPen(QColor(color))
        pen.setWidthF(1.7)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        _draw(name, p)
    finally:
        p.end()
    return pix


def icon(name: str, color: str = NORMAL, size: int = 24) -> QIcon:
    result = QIcon()
    result.addPixmap(_pixmap(name, color, size), QIcon.Mode.Normal)
    result.addPixmap(_pixmap(name, DISABLED, size), QIcon.Mode.Disabled)
    return result


def app_icon() -> QIcon:
    """Ikona programu: tři naskládané vrstvy."""
    size = 64
    pix = QPixmap(size, size)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    for k, color in enumerate(("#4a7fb5", "#6fa8dc", "#d9e8f5")):
        y = 34 - k * 11
        p.setBrush(QColor(color))
        p.setPen(QPen(QColor("#1f3b57"), 2))
        p.drawPolygon(_poly((32, y - 14), (58, y), (32, y + 14), (6, y)))
    p.end()
    return QIcon(pix)
