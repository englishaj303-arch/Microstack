"""Zobrazení velkých obrazů přes ImagePyramid; zoom kolečkem, posun tažením."""
from __future__ import annotations

import math

import numpy as np
from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QGraphicsEllipseItem,
    QGraphicsLineItem,
    QGraphicsPixmapItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsView,
)

from .tile_pyramid import ImagePyramid

MIN_SCALE = 0.02     # 2 %
MAX_SCALE = 32.0     # 3200 %


def to_qimage(arr: np.ndarray) -> QImage:
    arr = np.ascontiguousarray(arr)
    if arr.ndim == 3 and arr.shape[2] == 1:
        arr = arr[..., 0]
    if arr.ndim == 2:                       # šedotónové pole: 1 bajt na pixel
        h, w = arr.shape
        return QImage(arr.data, w, h, w, QImage.Format.Format_Grayscale8).copy()
    h, w = arr.shape[:2]
    return QImage(arr.data, w, h, 3 * w, QImage.Format.Format_RGB888).copy()


class ImageView(QGraphicsView):
    viewChanged = Signal()
    pressed = Signal(float, float)    # souřadnice v obraze (levé tlačítko v režimu malování)
    moved = Signal(float, float)
    released = Signal()
    hovered = Signal(float, float)
    picked = Signal(float, float)     # klik v režimu výběru bodu (profil, posun dlaždic)
    arrow = Signal(int, int)          # šipka na klávesnici v režimu výběru (dx, dy)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._paint = False
        self._pick = False
        self._overlays: list = []
        self._brush_item: QGraphicsEllipseItem | None = None
        self._brush_d = 0.0
        self._placeholder = ""
        self.setAcceptDrops(False)          # přetažení souborů zpracuje hlavní okno
        self.viewport().setAcceptDrops(False)
        self._painting = False
        self.wheel_step = 1.25
        self.viewport().setMouseTracking(True)
        self._scene = QGraphicsScene(self)
        self._item = QGraphicsPixmapItem()
        self._scene.addItem(self._item)
        self.setScene(self._scene)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        self._pyramid: ImagePyramid | None = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(30)
        self._timer.timeout.connect(self._refresh)
        self.horizontalScrollBar().valueChanged.connect(self._changed)
        self.verticalScrollBar().valueChanged.connect(self._changed)

    @property
    def pyramid(self) -> ImagePyramid | None:
        return self._pyramid

    def set_pyramid(self, pyramid: ImagePyramid | None, keep_view: bool = False) -> None:
        """keep_view=True: vymění obraz bez změny přiblížení a posunu (živý náhled úprav)."""
        self._pyramid = pyramid
        if pyramid is None:
            self._item.setPixmap(QPixmap())
            return
        w, h = pyramid.size
        self._scene.setSceneRect(0, 0, w, h)
        if keep_view:
            self._changed()
        else:
            self.fit()

    def sizeHint(self) -> QSize:  # noqa: N802 – název dán Qt
        """Pevná doporučená velikost: výchozí sizeHint QGraphicsView závisí na velikosti
        obrazu, takže by zdrojový a výsledný pohled dostaly rozdílnou šířku."""
        return QSize(480, 360)

    def minimumSizeHint(self) -> QSize:  # noqa: N802 – název dán Qt
        return QSize(120, 90)

    def set_placeholder(self, text: str) -> None:
        """Text uprostřed prázdného pohledu (návod, co dělat)."""
        self._placeholder = text
        self.viewport().update()

    def paintEvent(self, event) -> None:  # noqa: N802 – název dán Qt
        super().paintEvent(event)
        if self._pyramid is None and self._placeholder:
            painter = QPainter(self.viewport())
            painter.setPen(QColor("#b4b4b4"))
            font = painter.font()
            if font.pixelSize() > 0:                 # písmo zadané v px (styl QSS)
                font.setPixelSize(round(font.pixelSize() * 1.3))
            elif font.pointSizeF() > 0:
                font.setPointSizeF(font.pointSizeF() * 1.3)
            painter.setFont(font)
            painter.drawText(self.viewport().rect().adjusted(24, 24, -24, -24),
                             int(Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap),
                             self._placeholder)
            painter.end()

    def set_zoom_percent(self, percent: float) -> None:
        """Nastaví přiblížení (v mezích 2–3200 %) vůči středu pohledu."""
        current = self.transform().m11()
        if current <= 0:
            return
        target = min(max(percent / 100.0, self._min_scale()), MAX_SCALE)
        if abs(target - current) > 1e-9:
            self.scale(target / current, target / current)
        self._changed()

    def fit(self) -> None:
        if self._pyramid is not None:
            self.fitInView(self._scene.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)
            self._changed()

    def zoom_percent(self) -> float:
        return self.transform().m11() * 100.0

    def set_wheel_speed(self, percent: int) -> None:
        """Rychlost zoomu kolečkem (100 % = krok 1,25×)."""
        self.wheel_step = 1.0 + 0.25 * percent / 100.0

    def set_paint_mode(self, on: bool) -> None:
        self._paint = on
        if not on:
            self._hide_brush_circle()
        if on:
            self.setDragMode(QGraphicsView.DragMode.NoDrag)
            self.viewport().setCursor(Qt.CursorShape.CrossCursor)
        else:
            # unsetCursor vrátí kurzor řízený QGraphicsView (otevřená/zavřená ruka)
            self.viewport().unsetCursor()
            self.setDragMode(QGraphicsView.DragMode.NoDrag if self._pick
                             else QGraphicsView.DragMode.ScrollHandDrag)
            if self._pick:
                self.viewport().setCursor(Qt.CursorShape.CrossCursor)

    def set_pick_mode(self, on: bool) -> None:
        """Levé tlačítko vysílá `picked` (souřadnice v obraze) místo posunu obrazu."""
        self._pick = on
        if self._paint:
            return
        if on:
            self.setDragMode(QGraphicsView.DragMode.NoDrag)
            self.viewport().setCursor(Qt.CursorShape.CrossCursor)
        else:
            self.viewport().unsetCursor()
            self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)

    def set_brush_diameter(self, diameter: float) -> None:
        """Průměr kruhu (v pixelech obrazu), který ukazuje velikost štětce pod kurzorem."""
        self._brush_d = max(0.0, float(diameter))
        if self._brush_d <= 0 and self._brush_item is not None:
            self._brush_item.setVisible(False)

    def _move_brush_circle(self, event) -> None:
        if not self._paint or self._brush_d <= 0:
            self._hide_brush_circle()
            return
        x, y = self._scene_pos(event)
        if self._brush_item is None:
            self._brush_item = QGraphicsEllipseItem()
            self._brush_item.setPen(self._pen("#ffffff"))
            self._brush_item.setZValue(10)
            self._scene.addItem(self._brush_item)
        r = self._brush_d / 2.0
        self._brush_item.setRect(x - r, y - r, self._brush_d, self._brush_d)
        self._brush_item.setVisible(True)

    def _hide_brush_circle(self) -> None:
        if self._brush_item is not None:
            self._brush_item.setVisible(False)

    def leaveEvent(self, event) -> None:  # noqa: N802 – název dán Qt
        self._hide_brush_circle()
        super().leaveEvent(event)

    def clear_overlay(self) -> None:
        for item in self._overlays:
            self._scene.removeItem(item)
        self._overlays.clear()

    def _pen(self, color: str) -> QPen:
        pen = QPen(QColor(color))
        pen.setCosmetic(True)           # tloušťka v pixelech obrazovky, ne obrazu
        pen.setWidth(2)
        return pen

    def set_overlay_line(self, p0: tuple[float, float], p1: tuple[float, float]) -> None:
        self.clear_overlay()
        item = QGraphicsLineItem(p0[0], p0[1], p1[0], p1[1])
        item.setPen(self._pen("#ffd400"))
        self._scene.addItem(item)
        self._overlays.append(item)

    def set_overlay_rect(self, x: float, y: float, w: float, h: float) -> None:
        self.clear_overlay()
        item = QGraphicsRectItem(x, y, w, h)
        item.setPen(self._pen("#00c8ff"))
        self._scene.addItem(item)
        self._overlays.append(item)

    def refresh(self) -> None:
        """Překreslí zobrazenou oblast (po změně dat v pyramidě)."""
        self._timer.start()

    def _scene_pos(self, event) -> tuple[float, float]:
        p = self.mapToScene(event.position().toPoint())
        return p.x(), p.y()

    def mousePressEvent(self, event) -> None:
        if self._paint and event.button() == Qt.MouseButton.LeftButton:
            self._painting = True
            self.pressed.emit(*self._scene_pos(event))
            return
        if self._pick and event.button() == Qt.MouseButton.LeftButton:
            self.setFocus()
            self.picked.emit(*self._scene_pos(event))
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        self._move_brush_circle(event)
        if self._painting:
            self.moved.emit(*self._scene_pos(event))
            return
        if self._paint:
            self.hovered.emit(*self._scene_pos(event))
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self._painting and event.button() == Qt.MouseButton.LeftButton:
            self._painting = False
            self.released.emit()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802 – název dán Qt
        arrows = {Qt.Key.Key_Left: (-1, 0), Qt.Key.Key_Right: (1, 0),
                  Qt.Key.Key_Up: (0, -1), Qt.Key.Key_Down: (0, 1)}
        if self._pick and event.key() in arrows:
            self.arrow.emit(*arrows[event.key()])
            event.accept()
            return
        super().keyPressEvent(event)

    def _min_scale(self) -> float:
        """Nejmenší přiblížení: 2 %, nebo méně, pokud je obraz tak velký, že se jinak nevejde."""
        rect = self._scene.sceneRect()
        if rect.width() <= 0 or rect.height() <= 0:
            return MIN_SCALE
        fit = min(self.viewport().width() / rect.width(), self.viewport().height() / rect.height())
        return min(MIN_SCALE, fit)

    def zoom_by(self, factor: float) -> None:
        current = self.transform().m11()
        if current > 0 and factor > 0:
            factor = min(max(current * factor, self._min_scale()), MAX_SCALE) / current
        if factor != 1.0:
            self.scale(factor, factor)
        self._changed()

    def wheelEvent(self, event) -> None:
        step = self.wheel_step
        self.zoom_by(step if event.angleDelta().y() > 0 else 1 / step)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._changed()

    def _changed(self) -> None:
        self._timer.start()
        self.viewChanged.emit()

    def _refresh(self) -> None:
        if self._pyramid is None:
            return
        rect = self.mapToScene(self.viewport().rect()).boundingRect()
        x0, y0 = max(0, math.floor(rect.left())), max(0, math.floor(rect.top()))
        x1, y1 = math.ceil(rect.right()), math.ceil(rect.bottom())
        try:
            arr, level = self._pyramid.region(x0, y0, x1, y1, max(self.transform().m11(), 1e-6))
        except ValueError:
            return
        f = 2 ** level
        self._item.setPixmap(QPixmap.fromImage(to_qimage(arr)))
        self._item.setScale(f)
        self._item.setPos((x0 // f) * f, (y0 // f) * f)
