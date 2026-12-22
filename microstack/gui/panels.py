"""Ovládací panely záložek: Rendering, Retouching, Text/Scale, Saving."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QPushButton,
    QRadioButton,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..calibration import CalibrationStore
from ..grid import GridSpec
from ..i18n import tr
from ..pipeline import StackConfig
from ..retouch import Brush
from .collapsible import CollapsibleBox


def _slider_spin(minimum: int, maximum: int, value: int,
                 suffix: str = "") -> tuple[QWidget, QSpinBox]:
    box = QWidget()
    lay = QHBoxLayout(box)
    lay.setContentsMargins(0, 0, 0, 0)
    slider = QSlider(Qt.Orientation.Horizontal)
    slider.setRange(minimum, maximum)
    spin = QSpinBox()
    spin.setRange(minimum, maximum)
    spin.setSuffix(suffix)
    slider.valueChanged.connect(spin.setValue)
    spin.valueChanged.connect(slider.setValue)
    spin.setValue(value)
    lay.addWidget(slider, 1)
    lay.addWidget(spin)
    return box, spin


class RenderingPanel(QWidget):
    def __init__(self):
        super().__init__()
        self._flat_bg = "bright"        # bez ovládacího prvku; zachová se z projektu
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(tr("Metoda skládání:")))
        self.methods = QButtonGroup(self)
        for key, text in (("A", tr("Metoda A (vážený průměr)")), ("B",
                                                                  tr("Metoda B (hloubková mapa)")),
                          ("C", tr("Metoda C (pyramida)"))):
            radio = QRadioButton(text)
            radio.setProperty("key", key)
            radio.setChecked(key == "C")
            self.methods.addButton(radio)
            lay.addWidget(radio)
        form = QFormLayout()
        box, self.radius = _slider_spin(0, 50, 8)
        self.radius.setToolTip(tr("Metody A a B: poloměr okolí (px), v němž se hodnotí "
                                  "ostrost.\nVětší = klidnější výsledek, ale rozmazanější "
                                  "hrany.\nMetoda C ho nepoužívá."))
        form.addRow(tr("Poloměr:"), box)
        box, self.smoothing = _slider_spin(0, 50, 4)
        self.smoothing.setToolTip(tr("Metody A a B: vyhlazení váhových map mezi "
                                     "snímky.\nVětší = plynulejší přechody, menší = přesnější "
                                     "ostré hrany."))
        form.addRow(tr("Vyhlazení:"), box)
        lay.addLayout(form)

        pre = QWidget()
        pform = QFormLayout(pre)
        pform.setContentsMargins(8, 6, 8, 6)
        self.align = QCheckBox(tr("Zarovnat snímky"))
        self.align.setToolTip(tr("Vyrovná posun a změnu měřítka mezi snímky stacku (focus "
                                 "breathing)."))
        self.align.setChecked(True)
        self.motion = QComboBox()
        self.motion.addItems(["affine", "euclidean", "translation"])
        self.sort = QCheckBox(tr("Automaticky seřadit snímky"))
        self.sort.setToolTip(tr("Seřadí snímky podle polohy zaostření; použij, když názvy "
                                "souborů neodpovídají pořadí snímání."))
        self.flat = QComboBox()
        self.flat.setToolTip(tr("off = bez korekce; auto = pozadí se odhadne ze snímků; "
                                "reference = použije se snímek prázdného pozadí."))
        self.flat.addItems(["off", "auto", "reference"])
        self.flat_path = QLineEdit()
        self.flat_path.setPlaceholderText(tr("snímek prázdného pozadí"))
        browse = QPushButton("…")
        browse.clicked.connect(self._browse_flat)
        row = QHBoxLayout()
        row.addWidget(self.flat_path, 1)
        row.addWidget(browse)
        pform.addRow(self.align)
        pform.addRow(tr("Pohyb:"), self.motion)
        pform.addRow(self.sort)
        pform.addRow(tr("Korekce osvětlení:"), self.flat)
        pform.addRow(row)
        self.prep_box = CollapsibleBox(tr("Příprava snímků"), pre)
        lay.addWidget(self.prep_box)

        self.grid_box = QCheckBox(tr("Skládat dlaždice do mozaiky (mřížka, 16 bitů)"))
        self.grid_box.setChecked(False)
        self.grid_box.toggled.connect(self._grid_toggled)
        self.grid_fields = QWidget()
        self.grid_fields.setEnabled(False)
        gform = QFormLayout(self.grid_fields)
        gform.setContentsMargins(0, 4, 0, 0)
        self.rows, self.cols = QSpinBox(), QSpinBox()
        for s in (self.rows, self.cols):
            s.setRange(1, 50)
        self.ov_rows, self.ov_cols = QSpinBox(), QSpinBox()
        for s in (self.ov_rows, self.ov_cols):
            s.setRange(0, 80)
            s.setSuffix(" %")
            s.setValue(20)
        self.order = QComboBox()
        for label, key in ((tr("Hadovitě (snake)"), "snake"), (tr("Po řádcích (raster)"),
                                                               "raster")):
            self.order.addItem(label, key)
        self.auto_grid = QCheckBox(tr("Zjistit mřížku automaticky"))
        self.auto_grid.setToolTip(tr("Rozměry mřížky, pořadí snímání a překryv se odhadnou z "
                                     "obsahu dlaždic.\nNa hladkém pozadí bez textury to "
                                     "nemusí vyjít."))
        self.auto_grid.toggled.connect(self._auto_toggled)
        self.blend = QComboBox()
        for label, key in ((tr("Vážený průměr (softmax)"), "softmax"),
                           (tr("Laplaceova pyramida (multiband)"), "multiband")):
            self.blend.addItem(label, key)
        self.blend.setToolTip(tr("Laplaceova pyramida: jas pozadí se prolne plynule na "
                                 "široké ploše, ostré hrany zůstanou ostré. Je pomalejší."))
        gform.addRow(self.auto_grid)
        gform.addRow(tr("Řádky:"), self.rows)
        gform.addRow(tr("Sloupce:"), self.cols)
        gform.addRow(tr("Překryv řádků:"), self.ov_rows)
        gform.addRow(tr("Překryv sloupců:"), self.ov_cols)
        gform.addRow(tr("Pořadí snímání:"), self.order)
        gform.addRow(tr("Prolnutí švů:"), self.blend)
        mosaic = QWidget()
        mlay = QVBoxLayout(mosaic)
        mlay.setContentsMargins(8, 6, 8, 6)
        mlay.addWidget(self.grid_box)
        mlay.addWidget(self.grid_fields)
        self.mosaic_box = CollapsibleBox(tr("Skládání dlaždic (mozaika)"), mosaic)
        lay.addWidget(self.mosaic_box)
        lay.addStretch(1)
        for signal in (self.align.toggled, self.grid_box.toggled, self.auto_grid.toggled,
                       self.flat.currentIndexChanged, self.sort.toggled):
            signal.connect(self._update_titles)
        self._update_titles()

    def _update_titles(self, *_args) -> None:
        """Záhlaví rollboxů ukazují stav i ve sbaleném stavu."""
        prep = [tr("zarovnání") if self.align.isChecked() else tr("bez zarovnání")]
        if self.flat.currentText() != "off":
            prep.append(tr("korekce osvětlení"))
        if self.sort.isChecked():
            prep.append(tr("řazení"))
        self.prep_box.set_title(tr("Příprava snímků: {0}",
                                   ', '.join(prep)))
        grid = tr("zapnuto") + (tr(" (automaticky)") if self.auto_grid.isChecked() else "") \
            if self.grid_box.isChecked() else tr("vypnuto")
        self.mosaic_box.set_title(tr("Skládání dlaždic: {0}",
                                     grid))

    def _grid_toggled(self, on: bool) -> None:
        self.grid_fields.setEnabled(on)
        if on and self.rows.value() == 1 and self.cols.value() == 1:
            self.rows.setValue(2)           # mřížka 1×1 nic neskládá
            self.cols.setValue(2)

    def _auto_toggled(self, on: bool) -> None:
        for widget in (self.rows, self.cols, self.ov_rows, self.ov_cols, self.order):
            widget.setEnabled(not on)

    def show_detected_grid(self, spec) -> None:
        """Po Auto-Grid ukáže zjištěné hodnoty (jen pro informaci, pole jsou zamčená)."""
        self.rows.setValue(spec.rows)
        self.cols.setValue(spec.cols)
        self.ov_rows.setValue(round(spec.overlap_rows * 100))
        self.ov_cols.setValue(round(spec.overlap_cols * 100))
        if spec.cells is None:
            self._set_combo(self.order, spec.order)

    @staticmethod
    def _set_combo(combo, key: str) -> None:
        idx = combo.findData(key)
        if idx >= 0:
            combo.setCurrentIndex(idx)

    def _browse_flat(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, tr("Snímek prázdného pozadí"), "",
                                              tr("Obrázky (*.tif *.tiff *.png *.jpg *.jpeg)"))
        if path:
            self.flat_path.setText(path)
            self.flat.setCurrentText("reference")

    def reset(self) -> None:
        self.radius.setValue(8)
        self.smoothing.setValue(4)
        self.align.setChecked(True)
        self.flat.setCurrentText("off")
        self._flat_bg = "bright"
        self.sort.setChecked(False)
        self.grid_box.setChecked(False)
        self.auto_grid.setChecked(False)
        self._set_combo(self.blend, "softmax")

    def method(self) -> str:
        return self.methods.checkedButton().property("key")

    def set_config(self, cfg: StackConfig, grid: GridSpec | None) -> None:
        """Nastaví ovládací prvky podle uloženého nastavení (např. z projektu)."""
        for button in self.methods.buttons():
            button.setChecked(button.property("key") == cfg.method.upper())
        self.radius.setValue(int(min(max(cfg.radius, 0), 50)))
        self.smoothing.setValue(int(min(max(cfg.smoothing, 0), 50)))
        self.align.setChecked(cfg.align)
        self.motion.setCurrentText(cfg.motion)
        self.sort.setChecked(cfg.sort_frames)
        self.flat.setCurrentText(cfg.flatfield)
        self.flat_path.setText(cfg.flatfield_path or "")
        self._flat_bg = cfg.flatfield_bg
        self._set_combo(self.blend, cfg.blend)
        self.grid_box.setChecked(grid is not None)
        self.auto_grid.setChecked(grid is not None and grid.auto)
        if grid is not None:
            self.mosaic_box.set_expanded(True)            # projekt s mozaikou ukáže její nastavení
        if grid is not None and not grid.auto:
            self.rows.setValue(grid.rows)
            self.cols.setValue(grid.cols)
            self.ov_rows.setValue(round(grid.overlap_rows * 100))
            self.ov_cols.setValue(round(grid.overlap_cols * 100))
            self._set_combo(self.order, grid.order)

    def config(self) -> tuple[StackConfig, GridSpec | None]:
        """Vyvolá ValueError při neplatném nastavení."""
        cfg = StackConfig(method=self.method(), radius=self.radius.value(),
                          smoothing=self.smoothing.value(), align=self.align.isChecked(),
                          motion=self.motion.currentText(), sort_frames=self.sort.isChecked(),
                          flatfield=self.flat.currentText(),
                          flatfield_path=self.flat_path.text().strip() or None,
                          flatfield_bg=self._flat_bg, blend=self.blend.currentData())
        grid = None
        if self.grid_box.isChecked() and self.auto_grid.isChecked():
            grid = GridSpec(1, 1, self.ov_rows.value() / 100, self.ov_cols.value() / 100,
                            self.order.currentData(), auto=True)
        elif self.grid_box.isChecked():
            grid = GridSpec(self.rows.value(), self.cols.value(), self.ov_rows.value() / 100,
                            self.ov_cols.value() / 100, self.order.currentData())
        return cfg, grid


class RetouchingPanel(QWidget):
    paintToggled = Signal(bool)
    undoRequested = Signal()
    redoRequested = Signal()
    viewModeChanged = Signal(str)        # "result" | "depth" | "source"

    def __init__(self):
        super().__init__()
        lay = QVBoxLayout(self)
        self.paint_button = QPushButton(tr("Štětec (malovat do výsledku)"))
        self.paint_button.setCheckable(True)
        self.paint_button.toggled.connect(self.paintToggled.emit)
        lay.addWidget(self.paint_button)
        lay.addWidget(QLabel(tr("Zdrojový snímek:")))
        self.frames = QListWidget()
        self.frames.setMaximumHeight(130)
        lay.addWidget(self.frames)
        self.use_other = QCheckBox(tr("Použít jiný výstup jako zdroj"))
        self.other = QComboBox()
        lay.addWidget(self.use_other)
        lay.addWidget(self.other)
        form = QFormLayout()
        box, self.size = _slider_spin(5, 500, 60, " px")
        form.addRow(tr("Velikost štětce:"), box)
        box, self.hardness = _slider_spin(0, 100, 50, " %")
        self.hardness.setToolTip(tr("100 % = ostrý okraj štětce, 0 % = plynulý přechod."))
        form.addRow(tr("Tvrdost štětce:"), box)
        box, self.tolerance = _slider_spin(1, 100, 100, " %")
        self.tolerance.setToolTip(tr("100 % = štětec přepíše vše; menší hodnota přepíše jen "
                                     "místa, kde se zdroj málo liší od výsledku."))
        form.addRow(tr("Tolerance barvy:"), box)
        box, self.brightness = _slider_spin(-100, 100, 0, " %")
        form.addRow(tr("Jas:"), box)
        lay.addLayout(form)
        self.show_depth = QCheckBox(tr("Zobrazit hloubkovou mapu"))
        self.show_source = QCheckBox(tr("Zobrazit mapu zdrojů"))
        self.show_depth.toggled.connect(lambda on: self._mode_toggled("depth", on))
        self.show_source.toggled.connect(lambda on: self._mode_toggled("source", on))
        lay.addWidget(self.show_depth)
        lay.addWidget(self.show_source)
        row = QHBoxLayout()
        self.undo_button, self.redo_button = QPushButton(tr("Zpět")), QPushButton(tr("Znovu"))
        self.undo_button.clicked.connect(self.undoRequested.emit)
        self.redo_button.clicked.connect(self.redoRequested.emit)
        self.undo_button.setEnabled(False)
        self.redo_button.setEnabled(False)
        row.addWidget(self.undo_button)
        row.addWidget(self.redo_button)
        lay.addLayout(row)
        self.info = QLabel("")
        self.info.setWordWrap(True)
        lay.addWidget(self.info)
        lay.addStretch(1)

    def _mode_toggled(self, mode: str, on: bool) -> None:
        other = self.show_source if mode == "depth" else self.show_depth
        if on and other.isChecked():
            other.setChecked(False)
        self.viewModeChanged.emit(mode if on else
                                  ("depth" if self.show_depth.isChecked() else
                                   "source" if self.show_source.isChecked() else "result"))

    def view_mode(self) -> str:
        return ("depth" if self.show_depth.isChecked()
                else "source" if self.show_source.isChecked() else "result")

    def brush(self) -> Brush:
        return Brush(size=self.size.value(), hardness=self.hardness.value() / 100,
                     tolerance=self.tolerance.value() / 100,
                     brightness=self.brightness.value() / 100)

    def set_frames(self, names: list[str]) -> None:
        """Zachová vybraný index, pokud existuje i v nové dlaždici."""
        row = max(self.frames.currentRow(), 0)
        self.frames.clear()
        self.frames.addItems(names)
        if names:
            self.frames.setCurrentRow(min(row, len(names) - 1))

    def selected_frame(self) -> int:
        return max(self.frames.currentRow(), 0)

    def set_outputs(self, labels: list[str]) -> None:
        self.other.clear()
        self.other.addItems(labels)

    def other_output(self) -> int | None:
        if self.use_other.isChecked() and self.other.currentIndex() >= 0:
            return self.other.currentIndex()
        return None

    def set_undo_state(self, can_undo: bool, can_redo: bool) -> None:
        self.undo_button.setEnabled(can_undo)
        self.redo_button.setEnabled(can_redo)

    def set_info(self, text: str) -> None:
        self.info.setText(text)


class TextScalePanel(QWidget):
    scaleRequested = Signal(float)   # um_per_px

    def __init__(self, store: CalibrationStore):
        super().__init__()
        self.store = store
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.profile = QComboBox()
        self.profile.addItem(tr("(ruční hodnota)"))
        self.profile.addItems(sorted(store.profiles))
        self.um = QDoubleSpinBox()
        self.um.setDecimals(4)
        self.um.setRange(0.0001, 1000.0)
        self.um.setValue(1.0)
        self.um.setSuffix(" µm/px")
        self._um_known = False          # výchozí 1,0 není kalibrace
        self.um.valueChanged.connect(self._um_edited)
        self.profile.currentTextChanged.connect(self._profile_changed)
        form.addRow(tr("Objektiv:"), self.profile)
        form.addRow(tr("Měřítko:"), self.um)
        lay.addLayout(form)
        button = QPushButton(tr("Vložit měřítko do vybraného výstupu"))
        button.clicked.connect(lambda: self.scaleRequested.emit(self.um.value()))
        lay.addWidget(button)
        lay.addStretch(1)

    def _um_edited(self, _value: float) -> None:
        self._um_known = True

    def current_um(self) -> float | None:
        """Měřítko µm/px z profilu nebo zadané ručně; None = nekalibrováno."""
        return self.um.value() if self.current_profile() or self._um_known else None

    def _profile_changed(self, name: str) -> None:
        if name in self.store.profiles:
            self.um.setValue(self.store.profiles[name].um_per_px)

    def reload_profiles(self, store: CalibrationStore) -> None:
        self.store = store
        current = self.profile.currentText()
        self.profile.clear()
        self.profile.addItem(tr("(ruční hodnota)"))
        self.profile.addItems(sorted(store.profiles))
        if current in store.profiles:
            self.profile.setCurrentText(current)

    def current_profile(self) -> str | None:
        name = self.profile.currentText()
        return name if name in self.store.profiles else None

    def set_scale(self, um_per_px: float | None, profile: str | None) -> None:
        if profile and profile in self.store.profiles:
            self.profile.setCurrentText(profile)
        else:
            self.profile.setCurrentIndex(0)           # ruční hodnota
        self.um.setValue(um_per_px or 1.0)
        self._um_known = bool(um_per_px)


class SavingPanel(QWidget):
    saveSelected = Signal(str, int)   # přípona, bitová hloubka
    saveAll = Signal(str, int)

    def __init__(self):
        super().__init__()
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.fmt = QComboBox()
        self.fmt.addItems([".tif", ".png", ".jpg"])
        self.bits = QComboBox()
        self.bits.addItems(["16", "8"])
        self.fmt.currentTextChanged.connect(self._on_fmt_changed)
        form.addRow(tr("Formát:"), self.fmt)
        form.addRow(tr("Bitová hloubka:"), self.bits)
        lay.addLayout(form)
        one = QPushButton(tr("Uložit vybraný výstup"))
        one.clicked.connect(lambda: self.saveSelected.emit(self.fmt.currentText(),
                                                           int(self.bits.currentText())))
        everything = QPushButton(tr("Uložit všechny výstupy"))
        everything.clicked.connect(lambda: self.saveAll.emit(self.fmt.currentText(),
                                                             int(self.bits.currentText())))
        lay.addWidget(one)
        lay.addWidget(everything)
        lay.addStretch(1)
        self._on_fmt_changed(self.fmt.currentText())

    def _on_fmt_changed(self, ext: str) -> None:
        """JPEG je jen 8bitový: bitovou hloubku přepne na 8 a uzamkne ji."""
        is_jpg = ext == ".jpg"
        if is_jpg:
            self.bits.setCurrentText("8")
        self.bits.setEnabled(not is_jpg)
