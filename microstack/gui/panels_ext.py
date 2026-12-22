"""Panely verze 0.2: Tone (histogram, levels), Tiles (ruční posun dlaždic), Depth (profil)."""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QCheckBox,
    QDoubleSpinBox,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..depth import Profile
from ..i18n import tr
from .panels import _slider_spin
from .tile_pyramid import Tone


class HistogramWidget(QWidget):
    """Histogram jasu s vyznačeným černým a bílým bodem."""

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(90)
        self._counts = np.zeros(256)
        self._black, self._white = 0.0, 1.0

    def set_data(self, counts: np.ndarray | None, black: float, white: float) -> None:
        self._counts = np.zeros(256) if counts is None else np.asarray(counts, dtype=float)
        self._black, self._white = black, white
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 – název dán Qt
        p = QPainter(self)
        w, h = self.width(), self.height()
        p.fillRect(0, 0, w, h, QColor("#202020"))
        counts = self._counts
        if counts.max() > 0:
            data = np.log1p(counts)                 # logaritmus: i stíny a světla jsou vidět
            data = data / data.max()
            bw = w / len(data)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#b0b0b0"))
            for i, v in enumerate(data):
                bar = int(v * (h - 4))
                p.drawRect(int(i * bw), h - bar, max(1, int(bw) + 1), bar)
        for value, color in ((self._black, "#4aa3ff"), (self._white, "#ffb347")):
            p.setPen(QPen(QColor(color), 2))
            x = int(value * (w - 1))
            p.drawLine(x, 0, x, h)
        p.end()


class TonePanel(QWidget):
    toneChanged = Signal(object)         # Tone
    autoRequested = Signal()

    def __init__(self):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(tr("Histogram (logaritmický):")))
        self.hist = HistogramWidget()
        lay.addWidget(self.hist)
        form = QFormLayout()
        box, self.black = _slider_spin(0, 99, 0, " %")
        form.addRow(tr("Černý bod:"), box)
        box, self.white = _slider_spin(1, 100, 100, " %")
        form.addRow(tr("Bílý bod:"), box)
        self.gamma_slider = QSlider(Qt.Orientation.Horizontal)
        self.gamma_slider.setRange(10, 500)
        self.gamma_slider.setValue(100)
        self.gamma = QDoubleSpinBox()
        self.gamma.setRange(0.1, 5.0)
        self.gamma.setSingleStep(0.05)
        self.gamma.setValue(1.0)
        row = QWidget()
        rl = QHBoxLayout(row)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.addWidget(self.gamma_slider, 1)
        rl.addWidget(self.gamma)
        form.addRow("Gamma:", row)
        box, self.contrast = _slider_spin(-100, 100, 0, " %")
        form.addRow(tr("Kontrast:"), box)
        lay.addLayout(form)
        self.gamma_slider.valueChanged.connect(lambda v: self.gamma.setValue(v / 100))
        self.gamma.valueChanged.connect(lambda v: self.gamma_slider.setValue(round(v * 100)))
        for widget in (self.black, self.white, self.contrast):
            widget.valueChanged.connect(self._changed)
        self.gamma.valueChanged.connect(self._changed)
        buttons = QHBoxLayout()
        auto = QPushButton("Auto")
        auto.clicked.connect(self.autoRequested.emit)
        reset = QPushButton(tr("Obnovit výchozí"))
        reset.clicked.connect(self.reset)
        buttons.addWidget(auto)
        buttons.addWidget(reset)
        lay.addLayout(buttons)
        note = QLabel(tr("Úpravy mění jen zobrazení; ukládaná data zůstávají beze změny."))
        note.setWordWrap(True)
        lay.addWidget(note)
        lay.addStretch(1)

    def tone(self) -> Tone:
        black, white = self.black.value() / 100, self.white.value() / 100
        if black >= white:
            black = max(0.0, white - 0.01)
        return Tone(black, white, self.gamma.value(), self.contrast.value() / 100)

    def _changed(self, *_args) -> None:
        if self.black.value() >= self.white.value():   # posuvníky se nesmějí překřížit
            if self.sender() is self.white:
                self.black.setValue(self.white.value() - 1)
            else:
                self.white.setValue(self.black.value() + 1)
        tone = self.tone()
        self.hist_markers(tone)
        self.toneChanged.emit(tone)

    def hist_markers(self, tone: Tone) -> None:
        self.hist.set_data(self.hist._counts, tone.black, tone.white)

    def set_histogram(self, counts: np.ndarray | None) -> None:
        tone = self.tone()
        self.hist.set_data(counts, tone.black, tone.white)

    def set_levels(self, black: float, white: float) -> None:
        black_pct = round(black * 100)
        self.black.setValue(black_pct)
        self.white.setValue(max(round(white * 100), black_pct + 1))

    def reset(self) -> None:
        # signály se neblokují: přes ně se vracejí i táhla posuvníků
        self.white.setValue(100)
        self.black.setValue(0)
        self.contrast.setValue(0)
        self.gamma.setValue(1.0)
        self._changed()


class TilesPanel(QWidget):
    """Ruční doladění pozice dlaždic v mozaice (Manual Tile Nudge)."""
    modeToggled = Signal(bool)
    nudgeRequested = Signal(int, int)         # dx, dy v pixelech mozaiky
    resetTileRequested = Signal()
    resetAllRequested = Signal()
    applyRequested = Signal()

    def __init__(self):
        super().__init__()
        lay = QVBoxLayout(self)
        self.mode_button = QPushButton(tr("Posun dlaždic (klikni na dlaždici v mozaice)"))
        self.mode_button.setCheckable(True)
        self.mode_button.toggled.connect(self.modeToggled.emit)
        lay.addWidget(self.mode_button)
        self.tile_label = QLabel(tr("Dlaždice: –"))
        lay.addWidget(self.tile_label)
        pad = QGridLayout()
        self.arrows = {}
        for name, text, (r, c), vec in (("up", "↑", (0, 1), (0, -1)),
                                        ("left", "←", (1, 0), (-1, 0)),
                                        ("right", "→", (1, 2), (1, 0)),
                                        ("down", "↓", (2, 1), (0, 1))):
            button = QPushButton(text)
            button.clicked.connect(lambda _=False, v=vec: self._nudge(*v))
            pad.addWidget(button, r, c)
            self.arrows[name] = button
        lay.addLayout(pad)
        form = QFormLayout()
        self.step = QSpinBox()
        self.step.setRange(1, 50)
        self.step.setValue(1)
        self.step.setSuffix(" px")
        form.addRow(tr("Krok:"), self.step)
        lay.addLayout(form)
        self.offset_label = QLabel(tr("Posun: 0, 0 px"))
        lay.addWidget(self.offset_label)
        row = QHBoxLayout()
        reset_tile = QPushButton(tr("Reset dlaždice"))
        reset_tile.clicked.connect(self.resetTileRequested.emit)
        reset_all = QPushButton(tr("Reset všech"))
        reset_all.clicked.connect(self.resetAllRequested.emit)
        row.addWidget(reset_tile)
        row.addWidget(reset_all)
        lay.addLayout(row)
        apply = QPushButton(tr("Použít jako nový výstup"))
        apply.clicked.connect(self.applyRequested.emit)
        lay.addWidget(apply)
        self.info = QLabel(tr("Vyber výstup, který je mozaika sešitá mřížkou. Šipky na "
                              "klávesnici posouvají vybranou dlaždici o jeden krok."))
        self.info.setWordWrap(True)
        lay.addWidget(self.info)
        lay.addStretch(1)

    def _nudge(self, dx: int, dy: int) -> None:
        self.nudgeRequested.emit(dx * self.step.value(), dy * self.step.value())

    def set_selection(self, name: str | None, offset: tuple[float, float] = (0.0, 0.0)) -> None:
        self.tile_label.setText(tr("Dlaždice: {0}", name) if name else tr("Dlaždice: –"))
        self.offset_label.setText(tr("Posun: {0:g}, {1:g} px",
                                     offset[0],
                                     offset[1]))

    def set_info(self, text: str) -> None:
        self.info.setText(text)


class ProfileWidget(QWidget):
    """Výškový profil jako čárový graf."""

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(110)
        self._profile: Profile | None = None

    def set_profile(self, profile: Profile | None) -> None:
        self._profile = profile
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 – název dán Qt
        p = QPainter(self)
        w, h = self.width(), self.height()
        p.fillRect(0, 0, w, h, QColor("#202020"))
        prof = self._profile
        if prof is not None and len(prof.distance) > 1:
            d, z = prof.distance, prof.height
            span = max(float(z.max() - z.min()), 1e-12)
            pts = QPolygonF()
            for x, y in zip(d, z, strict=True):
                pts.append(QPointF(6 + (w - 12) * float(x / d[-1]),
                                   h - 6 - (h - 12) * float((y - z.min()) / span)))
            p.setPen(QPen(QColor("#ffd400"), 2))
            p.drawPolyline(pts)
        p.end()


class DepthPanel(QWidget):
    """Výškový profil podél úsečky a stínovaný reliéf z hloubkové mapy (metoda B)."""
    measureToggled = Signal(bool)
    hillshadeChanged = Signal()

    def __init__(self):
        super().__init__()
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.z_step = QDoubleSpinBox()
        self.z_step.setRange(0.0, 1000.0)
        self.z_step.setDecimals(3)
        self.z_step.setSuffix(" µm")
        self.z_step.setSpecialValueText(tr("neznámý"))
        form.addRow(tr("Krok ostření (Z):"), self.z_step)
        lay.addLayout(form)
        self.measure_button = QPushButton(tr("Profil: klikni na dva body v obraze"))
        self.measure_button.setCheckable(True)
        self.measure_button.toggled.connect(self.measureToggled.emit)
        lay.addWidget(self.measure_button)
        self.plot = ProfileWidget()
        lay.addWidget(self.plot)
        self.result = QLabel("")
        self.result.setWordWrap(True)
        lay.addWidget(self.result)
        self.hillshade = QCheckBox(tr("Zobrazit stínovaný reliéf (hillshade)"))
        self.hillshade.toggled.connect(lambda _on: self.hillshadeChanged.emit())
        lay.addWidget(self.hillshade)
        hform = QFormLayout()
        box, self.azimuth = _slider_spin(0, 359, 315, " °")
        hform.addRow(tr("Azimut světla:"), box)
        box, self.altitude = _slider_spin(5, 90, 45, " °")
        hform.addRow(tr("Výška světla:"), box)
        box, self.z_scale = _slider_spin(1, 500, 50)
        hform.addRow(tr("Zvýraznění výšky:"), box)
        lay.addLayout(hform)
        for widget in (self.azimuth, self.altitude, self.z_scale):
            widget.valueChanged.connect(lambda _v: self.hillshadeChanged.emit()
                                        if self.hillshade.isChecked() else None)
        self.info = QLabel(tr("Dostupné jen pro výstupy s hloubkovou mapou (metoda B)."))
        self.info.setWordWrap(True)
        lay.addWidget(self.info)
        lay.addStretch(1)

    def z_step_um(self) -> float | None:
        return self.z_step.value() or None

    def hillshade_params(self) -> dict:
        return {"azimuth": float(self.azimuth.value()), "altitude": float(self.altitude.value()),
                "z_scale": float(self.z_scale.value())}

    def show_profile(self, profile: Profile | None, text: str = "") -> None:
        self.plot.set_profile(profile)
        self.result.setText(text)

    def set_info(self, text: str) -> None:
        self.info.setText(text)
