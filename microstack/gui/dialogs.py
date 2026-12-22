"""Dialogy: Preferences (předvolby, kalibrace objektivů) a Batch (fronta složek)."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QThreadPool
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..batch import BatchJob, run_batch, write_report
from ..calibration import CalibrationError, CalibrationStore, Profile, um_per_px_from_points
from ..files import safe_name
from ..grid import GridSpec
from ..i18n import LANGUAGES, tr
from ..pipeline import StackConfig, build_groups
from ..settings import MAGNIFIER_SIZES, Settings, SettingsError
from ..strips import MIN_ROWS
from . import safe
from .qt_tasks import Worker


class PreferencesDialog(QDialog):
    """Čtyři záložky podle předlohy: General, Autoadjustments, Performance, Calibration."""

    def __init__(self, settings: Settings, store: CalibrationStore, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Předvolby"))
        self.setMinimumWidth(520)       # jinak se záložky nevejdou vedle sebe
        self.settings = settings
        self.store = CalibrationStore(list(store.profiles.values()))
        tabs = QTabWidget()
        tabs.addTab(self._general_tab(), tr("Obecné"))
        tabs.addTab(self._auto_tab(), tr("Automatické úpravy"))
        tabs.addTab(self._performance_tab(), tr("Výkon"))
        tabs.addTab(self._calibration_tab(), tr("Kalibrace"))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        reset = QPushButton(tr("Obnovit výchozí"))
        reset.clicked.connect(self._reset)
        buttons.addButton(reset, QDialogButtonBox.ButtonRole.ResetRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addWidget(tabs)
        lay.addWidget(buttons)
        self._load(settings)

    # ----- záložky -----
    def _general_tab(self) -> QWidget:
        w = QWidget()
        form = QFormLayout(w)
        self.mouse = QSpinBox()
        self.mouse.setRange(10, 500)
        self.mouse.setSuffix(" %")
        self.magnifier = QComboBox()
        self.magnifier.addItems(MAGNIFIER_SIZES)
        self.dpi = QSpinBox()
        self.dpi.setRange(30, 2400)
        self.template = QLineEdit()
        self.template.setToolTip(tr("Značky: [DATE] [TIME] [PARAMS] [NAME]"))
        self.jpeg = QSpinBox()
        self.jpeg.setRange(1, 100)
        self.language = QComboBox()
        for code, name in LANGUAGES.items():
            self.language.addItem(name, code)
        form.addRow(tr("Jazyk / Language:"), self.language)
        form.addRow(tr("Rychlost zoomu kolečkem:"), self.mouse)
        form.addRow(tr("Velikost lupy:"), self.magnifier)
        form.addRow(tr("DPI výstupního obrazu (TIFF):"), self.dpi)
        form.addRow(tr("Šablona názvu souboru:"), self.template)
        form.addRow(tr("Kvalita JPEG:"), self.jpeg)
        return w

    def _auto_tab(self) -> QWidget:
        w = QWidget()
        form = QFormLayout(w)
        self.shift = QDoubleSpinBox()
        self.shift.setRange(0.1, 50)
        self.shift.setSuffix(" %")
        self.scale = QDoubleSpinBox()
        self.scale.setRange(0.1, 50)
        self.scale.setSuffix(" %")
        self.motion = QComboBox()
        self.motion.addItems(["affine", "euclidean", "translation"])
        form.addRow(tr("Největší posun při zarovnání:"), self.shift)
        form.addRow(tr("Největší změna měřítka:"), self.scale)
        form.addRow(tr("Model pohybu:"), self.motion)
        return w

    def _performance_tab(self) -> QWidget:
        w = QWidget()
        form = QFormLayout(w)
        self.cache = QLineEdit()
        self.cache.setPlaceholderText(tr("(systémová dočasná složka)"))
        browse = QPushButton("…")
        browse.clicked.connect(self._browse_cache)
        row = QHBoxLayout()
        row.addWidget(self.cache, 1)
        row.addWidget(browse)
        self.memory = QSpinBox()
        self.memory.setRange(100, 1_000_000)
        self.memory.setSuffix(" MB")
        self.strip_mode = QComboBox()
        self.strip_mode.addItems([tr("Automaticky (podle limitu paměti)"), tr("Nikdy"),
                                  tr("Pevný počet řádků")])
        self.strip_rows = QSpinBox()
        self.strip_rows.setRange(MIN_ROWS, 100_000)
        self.strip_mode.currentIndexChanged.connect(
            lambda i: self.strip_rows.setEnabled(i == 2))
        form.addRow(tr("Složka pro disková cache:"), row)
        form.addRow(tr("Limit paměti:"), self.memory)
        form.addRow(tr("Zpracování po pruzích:"), self.strip_mode)
        form.addRow(tr("Řádků v pruhu:"), self.strip_rows)
        return w

    def showEvent(self, event) -> None:  # noqa: N802 – název dán Qt
        safe.plain_labels(self)             # texty s daty se nikdy nevykreslují jako HTML
        super().showEvent(event)

    def _calibration_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        self.profiles = QListWidget()
        self.profiles.currentTextChanged.connect(self._profile_selected)
        form = QFormLayout()
        self.profile_name = QLineEdit()
        self.profile_um = QDoubleSpinBox()
        self.profile_um.setDecimals(4)
        self.profile_um.setRange(0.0001, 1000)
        self.profile_um.setSuffix(" µm/px")
        self.calib_px = QDoubleSpinBox()
        self.calib_px.setRange(1, 1_000_000)
        self.calib_px.setSuffix(" px")
        self.calib_um = QDoubleSpinBox()
        self.calib_um.setRange(0.01, 1_000_000)
        self.calib_um.setSuffix(" µm")
        form.addRow(tr("Název profilu:"), self.profile_name)
        form.addRow(tr("Měřítko:"), self.profile_um)
        form.addRow(tr("Kalibrační sklíčko – vzdálenost v pixelech:"), self.calib_px)
        form.addRow(tr("… odpovídá vzdálenosti:"), self.calib_um)
        compute = QPushButton(tr("Spočítat µm/px z kalibračního sklíčka"))
        compute.clicked.connect(self._compute_scale)
        add = QPushButton(tr("Přidat / změnit profil"))
        add.clicked.connect(self._add_profile)
        remove = QPushButton(tr("Odebrat vybraný"))
        remove.clicked.connect(self._remove_profile)
        lay.addWidget(QLabel(tr("Profily objektivů:")))
        lay.addWidget(self.profiles)
        lay.addLayout(form)
        for button in (compute, add, remove):
            lay.addWidget(button)
        self._refresh_profiles()
        return w

    # ----- chování -----
    def _load(self, s: Settings) -> None:
        self.language.setCurrentIndex(self.language.findData(s.language))
        self.mouse.setValue(s.mouse_speed)
        self.magnifier.setCurrentText(s.magnifier_size)
        self.dpi.setValue(s.dpi)
        self.template.setText(s.filename_template)
        self.jpeg.setValue(s.jpeg_quality)
        self.shift.setValue(s.max_shift_pct)
        self.scale.setValue(s.max_scale_pct)
        self.motion.setCurrentText(s.motion)
        self.cache.setText(s.cache_dir or "")
        self.memory.setValue(s.memory_limit_mb)
        mode = 0 if s.strip_rows is None else (1 if s.strip_rows == 0 else 2)
        self.strip_mode.setCurrentIndex(mode)
        self.strip_rows.setValue(s.strip_rows if mode == 2 else 1024)
        self.strip_rows.setEnabled(mode == 2)

    def _reset(self) -> None:
        self._load(replace(Settings(), last_profile=self.settings.last_profile))

    def _browse_cache(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, tr("Složka pro disková cache"))
        if folder:
            self.cache.setText(folder)

    def _refresh_profiles(self) -> None:
        self.profiles.clear()
        self.profiles.addItems(sorted(self.store.profiles))

    def _profile_selected(self, name: str) -> None:
        profile = self.store.profiles.get(name)
        if profile:
            self.profile_name.setText(profile.name)
            self.profile_um.setValue(profile.um_per_px)

    def _compute_scale(self) -> None:
        try:
            self.profile_um.setValue(um_per_px_from_points(
                (0.0, 0.0), (self.calib_px.value(), 0.0), self.calib_um.value()))
        except CalibrationError as exc:
            safe.warning(self, tr("Předvolby"), str(exc))

    def _add_profile(self) -> None:
        try:
            self.store.add(Profile(self.profile_name.text().strip(), self.profile_um.value()))
        except CalibrationError as exc:
            safe.warning(self, tr("Předvolby"), str(exc))
            return
        self._refresh_profiles()

    def _remove_profile(self) -> None:
        item = self.profiles.currentItem()
        if item is not None:
            self.store.remove(item.text())
            self._refresh_profiles()

    def accept(self) -> None:
        pending = self.profile_name.text().strip()
        if pending:             # rozpracovaný profil se uloží i bez kliknutí na „Přidat / změnit“
            try:
                self.store.add(Profile(pending, self.profile_um.value()))
            except CalibrationError as exc:
                safe.warning(self, tr("Předvolby"), str(exc))
                return
        mode = self.strip_mode.currentIndex()
        try:
            self.settings = replace(
                self.settings, language=self.language.currentData(),
                mouse_speed=self.mouse.value(),
                magnifier_size=self.magnifier.currentText(), dpi=self.dpi.value(),
                filename_template=self.template.text().strip() or "[DATE] [TIME] ([PARAMS])",
                jpeg_quality=self.jpeg.value(), max_shift_pct=self.shift.value(),
                max_scale_pct=self.scale.value(), motion=self.motion.currentText(),
                cache_dir=self.cache.text().strip() or None, memory_limit_mb=self.memory.value(),
                strip_rows=None if mode == 0 else (0 if mode == 1 else self.strip_rows.value()))
        except SettingsError as exc:
            safe.warning(self, tr("Předvolby"), str(exc))
            return
        super().accept()


class BatchDialog(QDialog):
    """Fronta složek zpracovaná jedna po druhé (nastavení se přebírá z panelu Rendering)."""

    def __init__(self, cfg: StackConfig, grid: GridSpec | None, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Dávkové zpracování"))
        self.resize(760, 460)
        self.cfg, self.grid = cfg, grid
        self.out_root: Path | None = None
        self.worker: Worker | None = None
        self.jobs: list[BatchJob] = []
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels([tr("Název"), tr("Vstup"), tr("Výstup"), tr("Stav")])
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.mode = QComboBox()
        for label, key in ((tr("Podsložky = dlaždice"), "folders"),
                           (tr("Po N snímcích"), "count"),
                           (tr("Podle časové mezery"), "gap")):
            self.mode.addItem(label, key)
        self.mode.setToolTip(tr("Jak se snímky ve vzorku rozdělí do dlaždic:\npodle "
                                "podsložek, po pevném počtu snímků, nebo podle pauzy mezi "
                                "snímky (čas vzniku souboru)."))
        self.mode.currentIndexChanged.connect(self._mode_changed)
        self.per_group = QSpinBox()
        self.per_group.setRange(1, 10_000)
        self.per_group.setValue(10)
        self.gap = QDoubleSpinBox()
        self.gap.setRange(0.1, 3600)
        self.gap.setValue(3.0)
        self.gap.setSuffix(" s")
        self.per_group.setSuffix(tr(" snímků"))
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.ExtendedSelection)
        add = QPushButton(tr("Přidat složku…"))
        add.clicked.connect(self._add_folder)
        remove = QPushButton(tr("Odebrat vybrané"))
        remove.clicked.connect(self._remove)
        out = QPushButton(tr("Výstupní složka…"))
        out.clicked.connect(self._choose_output)
        self.out_label = QLabel(tr("Výstup: (nezvoleno)"))
        self.start = QPushButton(tr("Spustit"))
        self.start.clicked.connect(self._start)
        self.stop = QPushButton(tr("Storno"))
        self.stop.setEnabled(False)
        self.stop.clicked.connect(self._cancel)
        close = QPushButton(tr("Zavřít"))
        close.clicked.connect(self.close)
        self.progress = QProgressBar()
        self.progress.setRange(0, 1000)
        self.status = QLabel("")
        top = QHBoxLayout()
        for widget in (add, remove, out, QLabel(tr("Seskupení:")), self.mode, self.per_group,
                       self.gap):
            top.addWidget(widget)
        bottom = QHBoxLayout()
        for widget in (self.start, self.stop, close):
            bottom.addWidget(widget)
        lay = QVBoxLayout(self)
        lay.addLayout(top)
        lay.addWidget(self.table, 1)
        lay.addWidget(self.out_label)
        lay.addWidget(self.progress)
        lay.addWidget(self.status)
        lay.addLayout(bottom)
        self._mode_changed()

    def showEvent(self, event) -> None:  # noqa: N802 – název dán Qt
        safe.plain_labels(self)
        super().showEvent(event)

    def _mode_changed(self, _index: int = 0) -> None:
        """Pole, která se v daném režimu nepoužijí, jsou zamčená."""
        key = self.mode.currentData()
        self.per_group.setEnabled(key == "count")
        self.gap.setEnabled(key == "gap")

    def _add_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, tr("Složka se vzorkem"))
        if not folder:
            return
        name = Path(folder).name
        row = self.table.rowCount()
        self.table.insertRow(row)
        for col, text in enumerate((name, folder, "", tr("čeká"))):
            self.table.setItem(row, col, QTableWidgetItem(text))

    def _remove(self) -> None:
        if self.worker is not None:
            return
        rows = sorted({i.row() for i in self.table.selectedIndexes()}, reverse=True)
        for row in rows:
            self.table.removeRow(row)

    def _choose_output(self) -> None:
        folder = QFileDialog.getExistingDirectory(
            self, tr("Výstupní složka (podsložka pro každý vzorek)"))
        if folder:
            self.out_root = Path(folder)
            self.out_label.setText(tr("Výstup: {0}",
                                      folder))

    def _start(self) -> None:
        if self.worker is not None:
            return
        if self.table.rowCount() == 0 or self.out_root is None:
            safe.information(self, tr("Dávka"), tr("Přidej složky a zvol výstupní složku."))
            return
        targets = [self.out_root / f"{row + 1:02d}_{safe_name(self.table.item(row, 0).text())}"
                   for row in range(self.table.rowCount())]
        used = [t.name for t in targets if t.is_dir() and any(t.iterdir())]
        if used:
            answer = safe.question(
                self, tr("Dávka"),
                tr("Ve výstupní složce už existuje {0} neprázdných složek vzorků (např. "
                   "{1}). Jejich obsah se přepíše. Pokračovat?",
                   len(used),
                   used[0]),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)
            if answer != QMessageBox.StandardButton.Yes:
                return
        self.jobs = []
        for row in range(self.table.rowCount()):
            name, src = self.table.item(row, 0).text(), self.table.item(row, 1).text()
            out = targets[row]
            self.table.item(row, 2).setText(str(out))
            self.table.item(row, 3).setText(tr("čeká"))
            self.jobs.append(BatchJob(name, src, str(out), self.mode.currentData(),
                                      self.per_group.value(), self.gap.value(), self.cfg,
                                      self.grid))
        # rychlá kontrola, ať se nezačne zbytečně: vstupní složky musí obsahovat snímky
        for row, job in enumerate(self.jobs):
            try:
                if not build_groups(job.mode, job.input_dir, job.per_group, job.gap):
                    self.table.item(row, 3).setText(tr("bez snímků"))
            except (OSError, ValueError) as exc:
                self.table.item(row, 3).setText(tr("chyba: {0}",
                                                   exc))
        jobs = list(self.jobs)
        worker = Worker(lambda progress, cancel: run_batch(jobs, progress, cancel, workers=1))
        worker.signals.progress.connect(self._on_progress)
        worker.signals.finished.connect(self._on_finished)
        worker.signals.failed.connect(self._on_failed)
        self.worker = worker
        self.start.setEnabled(False)
        self.stop.setEnabled(True)
        QThreadPool.globalInstance().start(worker)

    def _on_progress(self, frac: float, text: str) -> None:
        self.progress.setValue(int(frac * 1000))
        self.status.setText(text)

    def _finish(self) -> None:
        self.worker = None
        self.start.setEnabled(True)
        self.stop.setEnabled(False)

    def _on_finished(self, results) -> None:
        self._finish()
        for row, res in enumerate(results):
            if row >= self.table.rowCount():
                break
            first = next(iter(res.errors.values())) if res.errors else None
            text = res.status if first is None else f"{res.status}: {first}"
            item = self.table.item(row, 3)
            if item is not None:
                item.setText(text)
        out_root = self.out_root
        if out_root is None:
            return
        try:
            write_report(results, out_root / "batch_report.json")
        except OSError as exc:
            self.status.setText(tr("Přehled se nepodařilo zapsat: {0}",
                                   exc))
            return
        self.status.setText(tr("Dávka dokončena; přehled: batch_report.json"))

    def _on_failed(self, message: str) -> None:
        self._finish()
        self.status.setText(message)

    def _cancel(self) -> None:
        if self.worker is not None:
            self.worker.cancel.cancel()

    def closeEvent(self, event) -> None:
        if self.worker is not None:
            self.worker.cancel.cancel()
            safe.information(self, tr("Dávka"), tr("Úloha se ruší; po jejím ukončení okno zavři."))
            event.ignore()
            return
        super().closeEvent(event)
