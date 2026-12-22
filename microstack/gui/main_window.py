"""Hlavní okno: strom projektu, dvojitý synchronizovaný náhled, záložky, filmstrip."""
from __future__ import annotations

import html
import math
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np
from PySide6.QtCore import QFileSystemWatcher, QSize, Qt, QThreadPool, QTimer
from PySide6.QtGui import QAction, QActionGroup, QIcon, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSlider,
    QSplitter,
    QStackedWidget,
    QTabBar,
    QToolBar,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .. import __version__
from ..calibration import CalibrationError, CalibrationStore, draw_scale_bar
from ..depth import hillshade_rgb, line_profile
from ..dropping import merge_into, plan_drop
from ..files import SAVE_EXT, list_images, load_image, safe_name, save_image
from ..grid import apply_offsets, compose_grid
from ..i18n import set_language, tr, variants
from ..monitor import FolderMonitor, LiveCapture
from ..pipeline import build_groups, run_project
from ..project import (
    ProjectError,
    config_from_project,
    load_project_file,
    missing_files,
    project_from_state,
    save_project_file,
)
from ..retouch import (
    RetouchContext,
    RetouchSession,
    SourceRef,
    context_from_result,
    depth_to_rgb,
    replay_strokes,
    source_map_to_rgb,
)
from ..settings import Settings, SettingsError, expand_template, saved_language
from ..userdir import backup_corrupt, user_dir, write_log
from . import safe
from .dialogs import BatchDialog, PreferencesDialog
from .icons import GREEN, app_icon, icon
from .panels import RenderingPanel, RetouchingPanel, SavingPanel, TextScalePanel
from .panels_ext import DepthPanel, TilesPanel, TonePanel
from .qt_tasks import Worker
from .thumbs import ThumbLoader
from .tile_pyramid import ImagePyramid, Tone, auto_levels, histogram, tone_map_to_8bit
from .viewpane import ViewPane
from .viewport import ImageView, to_qimage

TABS = ("Skládání", "Retuš", "Tón", "Dlaždice", "Hloubka", "Text a měřítko", "Ukládání")
RETOUCH_TAB, TONE_TAB, TILES_TAB, DEPTH_TAB = 1, 2, 3, 4
LIVE_POLL_MS = 1000
RESULT_HINT = "Výsledek se zobrazí po stisknutí „Vyrenderovat“"


def _file_date(path: Path) -> str:
    """Datum a čas změny souboru pro seznam snímků."""
    try:
        return datetime.fromtimestamp(path.stat().st_mtime).strftime(tr("%d.%m.%Y %H:%M"))
    except OSError:
        return ""


@dataclass
class MosaicInfo:
    """Podklady pro ruční posun dlaždic: dlaždice a jejich pozice v mozaice."""
    tiles: list                           # float32 dlaždice v pořadí snímání
    positions: np.ndarray                 # (N, 2) nezaokrouhlené pozice (bez ručních posunů)
    int_positions: np.ndarray             # (N, 2) pozice použité v zobrazené mozaice
    bits: int = 16
    blend: str = "softmax"


@dataclass
class OutputItem:
    label: str
    image: np.ndarray                     # uint16 nebo float32 (plná data pro export a retuš)
    bits: int = 16
    tile: str | None = None               # název dlaždice, pokud je výstup jedna dlaždice
    context: RetouchContext | None = None
    session: RetouchSession | None = field(default=None, repr=False)
    depth: np.ndarray | None = field(default=None, repr=False)
    source_map: np.ndarray | None = field(default=None, repr=False)
    n_frames: int = 0
    saved: bool = False                   # byl výstup od posledního vzniku / úpravy uložen?
    mosaic: MosaicInfo | None = field(default=None, repr=False)
    pyramid: ImagePyramid | None = field(default=None, repr=False)
    view_pyramids: dict[str, ImagePyramid] = field(default_factory=dict, repr=False)
    hs_params: tuple | None = field(default=None, repr=False)

    def get_pyramid(self, mode: str = "result", hillshade: dict | None = None,
                    tone: Tone | None = None) -> ImagePyramid:
        if mode == "hillshade" and self.depth is not None:
            params = tuple(sorted((hillshade or {}).items()))
            if self.hs_params != params:                  # jiné osvětlení = nový reliéf
                self.view_pyramids.pop("hillshade", None)
                self.hs_params = params
            return self._cached("hillshade",
                                lambda: hillshade_rgb(self.depth, **(hillshade or {})))
        if mode == "depth" and self.depth is not None:
            return self._cached("depth", lambda: depth_to_rgb(self.depth))
        if mode == "source" and self.source_map is not None:
            return self._cached("source", lambda: source_map_to_rgb(self.source_map,
                                                                    max(self.n_frames, 2)))
        if self.pyramid is None:
            self.pyramid = ImagePyramid(self.image, tone=tone)
        return self.pyramid

    def _cached(self, key: str, make) -> ImagePyramid:
        if key not in self.view_pyramids:
            self.view_pyramids[key] = ImagePyramid(make())
        return self.view_pyramids[key]


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"MicroStack {__version__}")
        self.setWindowIcon(app_icon())
        self.setAcceptDrops(True)               # přetažení souborů a složek do okna
        self.resize(1500, 900)
        self.groups: dict[str, list[Path]] = {}
        self.outputs: list[OutputItem] = []
        self.pool = QThreadPool.globalInstance()
        self._close_after_cancel = False
        self._loaded_warps: dict[str, list] = {}
        self.worker: Worker | None = None
        self.last_run: dict | None = None
        self._pending: tuple | None = None
        self._pending_offsets: dict[int, tuple[float, float]] = {}
        self._preview_token = 0
        self._previews: set[Worker] = set()
        self._syncing = False
        self._hover_tile: str | None = None
        self.tone = Tone()
        self._left_pyramid: ImagePyramid | None = None
        self._tone_timer = QTimer(self)
        self._tone_timer.setSingleShot(True)
        self._tone_timer.setInterval(60)
        self._tone_timer.timeout.connect(self._apply_tone)
        self.tile_offsets: dict[int, tuple[float, float]] = {}
        self._nudge_tile: int | None = None
        self._nudge_layout: np.ndarray | None = None
        self._nudge_image: np.ndarray | None = None
        self._nudge_worker: Worker | None = None
        self._nudge_dirty = False
        self._nudge_timer = QTimer(self)
        self._nudge_timer.setSingleShot(True)
        self._nudge_timer.setInterval(150)
        self._nudge_timer.timeout.connect(self._recompose_nudge)
        self._measure: list[tuple[float, float]] = []
        self._pending_retouches: dict[str, list] = {}
        self.live: LiveCapture | None = None
        self.monitor: FolderMonitor | None = None
        self._live_timer = QTimer(self)
        self._live_timer.setInterval(LIVE_POLL_MS)
        self._live_timer.timeout.connect(self._live_poll)
        self._watcher = QFileSystemWatcher(self)
        self._watcher.directoryChanged.connect(lambda _path: self._live_poll())
        cfg_dir = user_dir()
        self.settings_path = cfg_dir / "settings.json"
        self.calibration_path = cfg_dir / "calibrations.json"
        notes = []
        set_language(saved_language(self.settings_path))
        try:
            self.settings = Settings.load(self.settings_path)
        except SettingsError as exc:
            self.settings = Settings()
            saved = backup_corrupt(self.settings_path)
            write_log(tr("Poškozené předvolby: {0}", exc))
            notes.append(tr("Předvolby: {0} Použity výchozí", exc)
                         + (tr("; poškozený soubor je zazálohován jako {0}.",
                               saved.name) if saved
                            else "."))
        try:
            self.store = CalibrationStore.load(self.calibration_path)
        except CalibrationError as exc:
            self.store = CalibrationStore()
            saved = backup_corrupt(self.calibration_path)
            write_log(tr("Poškozené kalibrace: {0}", exc))
            notes.append(tr("Kalibrace: {0}", exc)
                         + (tr(" Poškozený soubor je zazálohován jako {0}.",
                               saved.name) if saved
                            else ""))
        self.thumbs = ThumbLoader(self)
        app = QApplication.instance()
        if app is not None:                  # i při ukončení aplikace bez zavření okna
            app.aboutToQuit.connect(self.thumbs.shutdown)
        self._frame_items: dict[str, QTreeWidgetItem] = {}
        self._source_info = ""
        self._busy_label = ""
        self._labels_pending = False
        self._views_equal = True
        self._pair_mode = "side"
        self._syncing_slider = False
        self._build_ui()
        self._build_menu()
        self._build_toolbar()
        self._finish_ui()
        self._apply_settings()
        if notes:
            self.statusBar().showMessage(" ".join(notes), 15000)

    # ---------- UI ----------
    def _build_ui(self) -> None:
        root = QWidget()
        outer = QVBoxLayout(root)
        self.tabbar = QTabBar()
        for name in TABS:
            self.tabbar.addTab(tr(name))
        outer.addWidget(self.tabbar, 0, Qt.AlignmentFlag.AlignHCenter)

        self.left_view, self.right_view = ImageView(), ImageView()
        self.left_view.viewChanged.connect(lambda: self._sync(self.left_view, self.right_view))
        self.right_view.viewChanged.connect(lambda: self._sync(self.right_view, self.left_view))
        self.right_view.pressed.connect(self._paint_press)
        self.right_view.moved.connect(self._paint_move)
        self.right_view.released.connect(self._paint_release)
        self.right_view.hovered.connect(self._paint_hover)
        self.right_view.picked.connect(self._picked)
        self.right_view.arrow.connect(self._arrow)
        self.left_view.set_placeholder(
            tr("Přetáhni sem snímky nebo složku\nnebo použij Soubor → Otevřít snímky"))
        self.right_view.set_placeholder(tr(RESULT_HINT))
        self.pane_source = ViewPane(tr("ZDROJ – původní snímek"), "source", self.left_view)
        self.pane_result = ViewPane(tr("VÝSLEDEK"), "result", self.right_view)
        self.pane_source.set_detail(tr("vyber snímek v seznamu vpravo"))
        self.pane_result.set_detail(tr("zatím nic nevyrenderováno"))
        self.views = QSplitter()
        self.views.setChildrenCollapsible(False)
        self.views.setStretchFactor(0, 1)
        self.views.setStretchFactor(1, 1)
        self.views.splitterMoved.connect(lambda *_: setattr(self, "_views_equal", False))
        self.views.addWidget(self.pane_source)
        self.views.addWidget(self.pane_result)
        views = self.views

        side = QWidget()
        side_lay = QVBoxLayout(side)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIconSize(QSize(40, 30))
        self.tree.setIndentation(12)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        remove_key = QShortcut(QKeySequence(Qt.Key.Key_Delete), self.tree)
        remove_key.setContext(Qt.ShortcutContext.WidgetShortcut)
        remove_key.activated.connect(self._remove_frames)
        self.tree.itemSelectionChanged.connect(self._tree_selected)
        self.tree.setMinimumHeight(110)
        self.tree.itemChanged.connect(self._tree_item_changed)
        self.side_split = QSplitter(Qt.Orientation.Vertical)
        self.side_split.setChildrenCollapsible(False)
        self.list_title = QLabel(tr("Zdrojové snímky:"))
        self.list_title.setObjectName("listTitle")
        list_box = QWidget()
        list_lay = QVBoxLayout(list_box)
        list_lay.setContentsMargins(0, 0, 0, 0)
        list_lay.setSpacing(2)
        list_lay.addWidget(self.list_title)
        list_lay.addWidget(self.tree, 1)
        buttons = QHBoxLayout()
        for name, tip, slot in (("open", tr("Přidat snímky do seznamu…"), self.add_images),
                                ("remove", tr("Odebrat vybrané snímky ze seznamu (Delete)"),
                                 self._remove_frames),
                                ("clear", tr("Vyprázdnit celý seznam"), self._clear_frames)):
            buttons.addWidget(self._mini_button(name, tip, slot))
        buttons.addStretch(1)
        buttons.addWidget(self._mini_button("down", tr("Posunout vybrané snímky dolů"),
                                            lambda: self._move_frames(1)))
        buttons.addWidget(self._mini_button("up", tr("Posunout vybrané snímky nahoru"),
                                            lambda: self._move_frames(-1)))
        list_lay.addLayout(buttons)
        self.side_split.addWidget(list_box)
        side_lay.addWidget(self.side_split, 1)
        footer = QHBoxLayout()           # vždy viditelné, mimo posuvné panely
        self.reset_button = QPushButton(tr("Obnovit výchozí"))
        self.reset_button.setToolTip(tr("Obnoví výchozí nastavení skládání (metoda, poloměr, "
                                        "vyhlazení, příprava snímků, mozaika)"))
        self.reset_button.clicked.connect(lambda: self.rendering.reset())
        self.render_button = QPushButton(icon("render", GREEN, 18), tr("Vyrenderovat"))
        self.render_button.setObjectName("renderButton")
        self.render_button.setToolTip(tr("Vyrenderovat výsledek ze zaškrtnutých snímků "
                                         "(Ctrl+R)"))
        self.render_button.clicked.connect(self.render)
        footer.addWidget(self.reset_button)
        footer.addStretch(1)
        footer.addWidget(self.render_button)
        side_lay.addLayout(footer)
        self.rendering = RenderingPanel()
        self.retouch = RetouchingPanel()
        self.retouch.paintToggled.connect(lambda _on: self._update_paint_mode())
        self.retouch.size.valueChanged.connect(lambda _v: self._update_paint_mode())
        self.retouch.undoRequested.connect(self._undo)
        self.retouch.redoRequested.connect(self._redo)
        self.retouch.viewModeChanged.connect(lambda _m: self._show_output())
        self.tone_panel = TonePanel()
        self.tone_panel.toneChanged.connect(self._tone_changed)
        self.tone_panel.autoRequested.connect(self._tone_auto)
        self.tiles_panel = TilesPanel()
        self.tiles_panel.modeToggled.connect(lambda _on: self._update_paint_mode())
        self.tiles_panel.nudgeRequested.connect(self._nudge)
        self.tiles_panel.resetTileRequested.connect(self._nudge_reset_tile)
        self.tiles_panel.resetAllRequested.connect(self._nudge_reset_all)
        self.tiles_panel.applyRequested.connect(self._nudge_apply)
        self.depth_panel = DepthPanel()
        self.depth_panel.measureToggled.connect(self._measure_toggled)
        self.depth_panel.hillshadeChanged.connect(self._show_output)
        self.textscale = TextScalePanel(self.store)
        self.textscale.scaleRequested.connect(self.insert_scale)
        self.saving = SavingPanel()
        self.saving.saveSelected.connect(self.save_selected)
        self.saving.saveAll.connect(self.save_all)
        self.stack = QStackedWidget()
        for panel in (self.rendering, self.retouch, self.tone_panel, self.tiles_panel,
                      self.depth_panel, self.textscale, self.saving):
            scroll = QScrollArea()          # na malé obrazovce se panel posouvá, okno se nezvětšuje
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.Shape.NoFrame)
            scroll.setWidget(panel)
            self.stack.addWidget(scroll)
        self.tabbar.currentChanged.connect(self._tab_changed)
        self.side_split.addWidget(self.stack)
        self.side_split.setStretchFactor(0, 5)
        self.side_split.setStretchFactor(1, 2)
        side.setFixedWidth(410)

        body = QHBoxLayout()
        body.addWidget(views, 1)
        body.addWidget(side)
        outer.addLayout(body, 1)

        self.film = QListWidget()
        self.film.setViewMode(QListWidget.ViewMode.IconMode)
        self.film.setFlow(QListWidget.Flow.LeftToRight)
        self.film.setWrapping(False)
        self.film.setIconSize(QSize(96, 96))
        self.film.setFixedHeight(128)
        self.film.itemSelectionChanged.connect(self._output_selected)
        self.film.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.film.customContextMenuRequested.connect(self._film_menu)
        delete_key = QShortcut(QKeySequence(Qt.Key.Key_Delete), self.film)
        delete_key.setContext(Qt.ShortcutContext.WidgetShortcut)
        delete_key.activated.connect(self._remove_output)
        escape = QShortcut(QKeySequence(Qt.Key.Key_Escape), self)
        escape.activated.connect(self._leave_modes)
        film_row = QHBoxLayout()
        film_row.addWidget(self.film, 1)
        film_buttons = QVBoxLayout()
        film_buttons.addWidget(self._mini_button("save", tr("Uložit vybraný výstup… (Ctrl+S)"),
                                                 lambda: self.save_selected(".tif", 16)))
        film_buttons.addStretch(1)
        film_buttons.addWidget(self._mini_button("settings", tr("Nastavení ukládání"),
                                                 lambda: self.tabbar.setCurrentIndex(6)))
        film_row.addLayout(film_buttons)
        outer.addLayout(film_row)
        self.setCentralWidget(root)

        self.progress = QProgressBar()
        self.progress.setRange(0, 1000)
        self.progress.setVisible(False)
        self.progress.setFixedWidth(260)
        self.progress.setTextVisible(True)
        self.cancel_button = QPushButton(tr("Zrušit výpočet"))
        self.cancel_button.setVisible(False)
        self.cancel_button.clicked.connect(self._cancel)
        self.zoom_label = QLabel("")
        status = self.statusBar()
        # trvalé prvky: showMessage() by dočasné (addWidget) schovával, takže by se průběh
        # a tlačítko Zrušit vůbec neukázaly
        status.addPermanentWidget(self.progress)
        status.addPermanentWidget(self.cancel_button)
        status.addPermanentWidget(self.zoom_label)
        status.addPermanentWidget(self._mini_button("one", tr("Přiblížení 100 % (1 : 1)"),
                                                    lambda: self._set_zoom(100.0)))
        status.addPermanentWidget(self._mini_button("fit", tr("Přizpůsobit oknu (Ctrl+0)"),
                                                    self._fit_all))
        status.addPermanentWidget(self._mini_button("zoom_out", tr("Oddálit"),
                                                    lambda: self._zoom_step(1 / 1.25)))
        self.zoom_slider = QSlider(Qt.Orientation.Horizontal)
        self.zoom_slider.setRange(0, 1000)
        self.zoom_slider.setFixedWidth(130)
        self.zoom_slider.setToolTip(tr("Přiblížení (2 % – 3200 %)"))
        self.zoom_slider.valueChanged.connect(self._slider_zoom)
        status.addPermanentWidget(self.zoom_slider)
        status.addPermanentWidget(self._mini_button("zoom_in", tr("Přiblížit"),
                                                    lambda: self._zoom_step(1.25)))

    def _build_menu(self) -> None:
        def action(text, slot, shortcut=None):
            act = QAction(text, self)
            if shortcut:
                act.setShortcut(QKeySequence(shortcut))
            act.triggered.connect(slot)
            return act

        file_menu = self.menuBar().addMenu(tr("Soubor"))
        file_menu.addAction(action(tr("Otevřít snímky…"), self.open_files, "Ctrl+O"))
        file_menu.addAction(action(tr("Otevřít složku (dlaždice)…"), self.open_folder,
                                   "Ctrl+Alt+O"))
        file_menu.addAction(action(tr("Přidat snímky do seznamu…"), self.add_images,
                                   "Ctrl+Shift+O"))
        file_menu.addSeparator()
        file_menu.addAction(action(tr("Dávkové zpracování…"), self.open_batch, "F7"))
        file_menu.addSeparator()
        file_menu.addAction(action(tr("Sledovat složku (živé snímání)…"), self.start_live))
        file_menu.addAction(action(tr("Živé snímání: další dlaždice"), self.live_next_tile, "F8"))
        file_menu.addAction(action(tr("Živé snímání: náhled hned"), self.live_preview_now, "F9"))
        file_menu.addAction(action(tr("Živé snímání: ukončit sledování"), self.stop_live))
        file_menu.addSeparator()
        file_menu.addAction(action(tr("Uložit…"), lambda: self.save_selected(".tif", 16), "Ctrl+S"))
        file_menu.addAction(action(tr("Uložit vše…"), lambda: self.save_all(".tif", 16),
                                   "Ctrl+Shift+S"))
        file_menu.addSeparator()
        file_menu.addAction(action(tr("Uložit projekt…"), self.save_project, "Ctrl+Shift+P"))
        file_menu.addAction(action(tr("Načíst projekt…"), self.load_project))
        file_menu.addSeparator()
        file_menu.addAction(action(tr("Konec"), self.close))
        edit_menu = self.menuBar().addMenu(tr("Úpravy"))
        self.act_render_menu = action(tr("Vyrenderovat"), self.render, "Ctrl+R")
        edit_menu.addAction(self.act_render_menu)
        edit_menu.addAction(action(tr("Zpět (retuš)"), self._undo, "Ctrl+Z"))
        edit_menu.addAction(action(tr("Znovu (retuš)"), self._redo, "Ctrl+Y"))
        edit_menu.addSeparator()
        edit_menu.addAction(action(tr("Předvolby…"), self.open_preferences, "Ctrl+Alt+P"))
        view_menu = self.menuBar().addMenu(tr("Zobrazení"))
        self.two_views = action(tr("Zdroj i výsledek (2 okna)"), self._toggle_views)
        self.two_views.setCheckable(True)
        self.two_views.setChecked(True)
        view_menu.addAction(self.two_views)
        view_menu.addAction(action(tr("Přizpůsobit oknu"), self._fit_all, "Ctrl+0"))
        view_menu.addAction(action(tr("Okna stejně velká"), self._reset_views))
        help_menu = self.menuBar().addMenu(tr("Nápověda"))
        help_menu.addAction(action(tr("Ovládání a zkratky"), self.show_help, "F1"))
        help_menu.addAction(action(tr("O programu"), self.show_about))

    # ---------- panel nástrojů ----------
    def _mini_button(self, name: str, tip: str, slot) -> QToolButton:
        button = QToolButton()
        button.setObjectName("miniButton")
        button.setIcon(icon(name, size=20))
        button.setIconSize(QSize(18, 18))
        button.setAutoRaise(True)
        button.setToolTip(tip)
        button.setStatusTip(tip)
        button.clicked.connect(lambda _checked=False: slot())
        return button

    def _build_toolbar(self) -> None:
        bar = QToolBar(tr("Nástroje"))
        bar.setMovable(False)
        bar.setFloatable(False)
        bar.setIconSize(QSize(22, 22))
        bar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.addToolBar(bar)

        def act(name, text, tip, slot, color="#d4d4d4", checkable=False):
            a = QAction(icon(name, color), text, self)
            a.setToolTip(tip)
            a.setStatusTip(tip)
            a.setCheckable(checkable)
            a.triggered.connect(slot)
            return a

        bar.addAction(act("open", tr("Otevřít snímky"), tr("Otevřít snímky (Ctrl+O)"),
                          self.open_files))
        bar.addSeparator()
        group = QActionGroup(self)
        group.setExclusive(True)
        self.act_side = act("side", tr("Vedle sebe"), tr("Zdroj a výsledek vedle sebe"),
                            lambda: self._set_view_mode("side"), checkable=True)
        self.act_stack = act("stack", tr("Pod sebou"), tr("Zdroj a výsledek pod sebou"),
                             lambda: self._set_view_mode("stack"), checkable=True)
        self.act_single = act("single", tr("Jen výsledek"),
                              tr("Jen výsledek (skrýt zdrojový snímek)"),
                              lambda: self._set_view_mode("single"), checkable=True)
        for a in (self.act_side, self.act_stack, self.act_single):
            group.addAction(a)
            bar.addAction(a)
        self.act_side.setChecked(True)
        bar.addSeparator()
        self.act_render = act("render", tr("Vyrenderovat"),
                              tr("Vyrenderovat výsledek ze zaškrtnutých snímků (Ctrl+R)"),
                              self.render, color=GREEN)
        bar.addAction(self.act_render)
        bar.widgetForAction(self.act_render).setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        bar.addSeparator()
        bar.addAction(act("help", tr("Nápověda"), tr("Ovládání a zkratky (F1)"), self.show_help))

    def _finish_ui(self) -> None:
        """Dokončení po sestavení všeho: nápovědy ve stavovém řádku a přetahování souborů."""
        for widget in self.findChildren(QWidget):
            tip = widget.toolTip()
            # "<qt>…" jsou tooltipy s daty; ve stavovém řádku by se značky ukázaly doslova
            if tip and not tip.startswith("<qt>") and not widget.statusTip():
                widget.setStatusTip(tip.splitlines()[0])
        # přetažení souborů má zpracovat jen okno; vnořené prvky (např. textová pole) by
        # je jinak odmítly
        for widget in self.findChildren(QWidget):
            widget.setAcceptDrops(False)
        self.drop_overlay = QLabel(tr("Pusť sem snímky nebo složky\n(přidají se do seznamu)"),
                                   self.centralWidget())
        self.drop_overlay.setObjectName("dropOverlay")
        self.drop_overlay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.drop_overlay.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.drop_overlay.hide()
        safe.plain_labels(self)             # popisky s názvy z projektů = čistý text, ne HTML

    # ---------- přetažení souborů ----------
    @staticmethod
    def _dropped_paths(mime) -> list[Path]:
        return [Path(u.toLocalFile()) for u in mime.urls() if u.isLocalFile()]

    def _show_overlay(self, on: bool) -> None:
        if on:
            self.drop_overlay.setGeometry(self.centralWidget().rect().adjusted(8, 8, -8, -8))
            self.drop_overlay.raise_()
        self.drop_overlay.setVisible(on)

    def dragEnterEvent(self, event) -> None:  # noqa: N802 – název dán Qt
        if self._dropped_paths(event.mimeData()):
            event.acceptProposedAction()
            self._show_overlay(True)
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:  # noqa: N802 – název dán Qt
        if self._dropped_paths(event.mimeData()):
            event.acceptProposedAction()

    def dragLeaveEvent(self, event) -> None:  # noqa: N802 – název dán Qt
        self._show_overlay(False)
        event.accept()

    def dropEvent(self, event) -> None:  # noqa: N802 – název dán Qt
        self._show_overlay(False)
        paths = self._dropped_paths(event.mimeData())
        if paths:
            event.acceptProposedAction()
            self.add_paths(paths)

    def add_paths(self, paths: list[Path]) -> None:
        """Přidá přetažené soubory a složky do seznamu (nebo otevře projekt .mstack)."""
        if self.worker is not None:
            self.statusBar().showMessage(tr("Počkej na dokončení výpočtu a zkus to znovu."), 5000)
            return
        plan = plan_drop(paths)
        if plan.project is not None:
            self._open_project_path(plan.project)
            return
        if plan.empty:
            self.statusBar().showMessage(
                tr("V přetažených položkách nejsou žádné podporované snímky (.tif .png .jpg "
                   ".bmp)."), 8000)
            return
        self.stop_live()
        added, new_tiles = merge_into(self.groups, plan, self._current_tile_name())
        if not added:
            self.statusBar().showMessage(tr("Všechny přetažené snímky už v seznamu jsou."), 6000)
            return
        enabled = self._enabled_map()
        self._fill_tree(enabled)
        first = next((p for p in (plan.to_current or [f for v in plan.groups.values() for f in v])
                      if str(p) in self._frame_items), None)
        if first is not None and not self.tree.selectedItems():
            self.tree.setCurrentItem(self._frame_items[str(first)])
        text = tr("Přidáno {0} snímků", added)
        if new_tiles:
            text += tr(", nových dlaždic: {0}", new_tiles)
        if plan.ignored:
            text += tr(". Přeskočeno: {0} (nepodporované položky)",
                       len(plan.ignored))
        self.statusBar().showMessage(text, 8000)

    def add_images(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, tr("Přidat snímky"), "",
                                                tr("Obrázky (*.tif *.tiff *.png *.jpg *.jpeg "
                                                   "*.bmp)"))
        if paths:
            self.add_paths([Path(p) for p in paths])

    def _current_tile_name(self) -> str | None:
        item = self.tree.currentItem()
        if item is None:
            return None
        node = item if item.data(0, Qt.ItemDataRole.UserRole + 1) is not None else item.parent()
        return node.data(0, Qt.ItemDataRole.UserRole + 1) if node is not None else None

    # ---------- úpravy seznamu snímků ----------
    def _selected_frames(self) -> list[tuple[str, Path]]:
        """Vybrané snímky jako (dlaždice, cesta); vybraná dlaždice = všechny její snímky."""
        picked: list[tuple[str, Path]] = []
        for item in self.tree.selectedItems():
            tile = item.data(0, Qt.ItemDataRole.UserRole + 1)
            if tile is not None:
                picked.extend((tile, f) for f in self.groups.get(tile, []))
            elif item.data(0, Qt.ItemDataRole.UserRole) and item.parent() is not None:
                picked.append((item.parent().data(0, Qt.ItemDataRole.UserRole + 1),
                               Path(item.data(0, Qt.ItemDataRole.UserRole))))
        return list(dict.fromkeys(picked))

    def _remove_frames(self) -> None:
        picked = self._selected_frames()
        if not picked or self.worker is not None:
            return
        enabled = self._enabled_map()
        for tile, path in picked:
            if path in self.groups.get(tile, []):
                self.groups[tile].remove(path)
        self.groups = {k: v for k, v in self.groups.items() if v}
        self.tile_offsets.clear()
        self._fill_tree(enabled)
        self.statusBar().showMessage(tr("Ze seznamu odebráno snímků: {0}",
                                        len(picked)), 5000)

    def _clear_frames(self) -> None:
        if not self.groups or self.worker is not None:
            return
        self.stop_live()
        self.groups = {}
        self.tile_offsets.clear()
        self._fill_tree()
        self.statusBar().showMessage(tr("Seznam snímků vyprázdněn."), 5000)

    def _move_frames(self, delta: int) -> None:
        """Posune vybrané snímky o jedno místo nahoru (−1) nebo dolů (+1) v rámci dlaždice."""
        picked = self._selected_frames()
        if not picked or self.worker is not None:
            return
        enabled = self._enabled_map()
        for tile in {t for t, _ in picked}:
            files = self.groups[tile]
            chosen = {p for t, p in picked if t == tile}
            order = range(len(files)) if delta < 0 else range(len(files) - 1, -1, -1)
            for i in order:
                j = i + delta
                if files[i] in chosen and 0 <= j < len(files) and files[j] not in chosen:
                    files[i], files[j] = files[j], files[i]
        self._fill_tree(enabled)
        for path in dict.fromkeys(p for _, p in picked):
            item = self._frame_items.get(str(path))
            if item is not None:
                item.setSelected(True)

    # ---------- nápověda ----------
    def show_help(self) -> None:
        QMessageBox.information(self, tr("Ovládání MicroStack"), (
            tr("<b>Přidání snímků</b><br>Přetáhni soubory nebo složky do okna, nebo Soubor → "
               "Otevřít snímky (Ctrl+O) / Přidat snímky (Ctrl+Shift+O). Složka s podsložkami "
               "= každá podsložka je jedna dlaždice mozaiky.<br><br><b>Okna</b><br>Vlevo je "
               "<i>zdrojový snímek</i> (vybraný v seznamu), vpravo <i>výsledek</i> (vybraný "
               "ve filmstripu dole). Obě okna se posouvají a zvětšují "
               "společně.<br><br><b>Zkratky</b><br>Ctrl+R vyrenderovat · Ctrl+0 přizpůsobit "
               "oknu · Ctrl+S uložit · Ctrl+Z / Ctrl+Y zpět / znovu · Delete odebrat vybraný "
               "snímek ze seznamu (ve filmstripu výstup) · Esc ukončit štětec · F7 dávka · "
               "F8 / F9 živé snímání · F1 tato nápověda.<br><br><b>Myš</b><br>Kolečko = "
               "přiblížení, tažení = posun obrazu.")))

    def show_about(self) -> None:
        import sys

        from PySide6 import __version__ as pyside_version
        QMessageBox.about(self, tr("O programu MicroStack"), (
            tr("<b>MicroStack {0}</b><br>Skládání ostrých snímků a mozaik z "
               "mikroskopu.<br><br>Python {1} · PySide6 {2}<br>Předvolby a log: {3}",
               __version__,
               sys.version.split()[0],
               pyside_version,
               html.escape(str(user_dir())))))

    def _apply_settings(self) -> None:
        for view in (self.left_view, self.right_view):
            view.set_wheel_speed(self.settings.mouse_speed)

    # ---------- vstup ----------
    def open_files(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, tr("Otevřít snímky"), "",
                                                tr("Obrázky (*.tif *.tiff *.png *.jpg *.jpeg "
                                                   "*.bmp)"))
        if paths:
            self.stop_live()
            self.tile_offsets.clear()
            self.groups = {"Tile_1": [Path(p) for p in paths]}
            self._fill_tree()

    def open_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, tr("Složka s dlaždicemi (podsložky)"))
        if not folder:
            return
        try:
            groups = build_groups("folders", folder)
            if not groups and list_images(folder):
                groups = {Path(folder).name: list_images(folder)}
        except OSError as exc:
            safe.warning(self, "MicroStack", tr("Složku nelze načíst: {0}",
                                                exc))
            return
        if not groups:
            safe.information(self, "MicroStack", tr("Složka neobsahuje žádné snímky."))
            return
        self.stop_live()
        self.tile_offsets.clear()
        self.groups = groups
        self._fill_tree()

    def _fill_tree(self, enabled: dict[str, bool] | None = None) -> None:
        self.tree.clear()
        self._frame_items = {}
        for name, files in self.groups.items():
            node = QTreeWidgetItem([f"{name} ({len(files)})"])
            node.setData(0, Qt.ItemDataRole.UserRole + 1, name)
            # tristate + zaškrtávací políčko: jedním klikem se vypne/zapne celá dlaždice
            node.setFlags(node.flags() | Qt.ItemFlag.ItemIsAutoTristate
                          | Qt.ItemFlag.ItemIsUserCheckable)
            font = node.font(0)
            font.setBold(True)
            node.setFont(0, font)
            self.tree.addTopLevelItem(node)
            for f in files:
                child = QTreeWidgetItem([f"{f.name}\n{_file_date(f)}"])
                on = True if enabled is None else enabled.get(str(f), True)
                child.setCheckState(0, Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
                child.setData(0, Qt.ItemDataRole.UserRole, str(f))
                child.setToolTip(0, safe.plain_tooltip(str(f)))
                node.addChild(child)
                self._frame_items[str(f)] = child
        self.tree.expandAll()
        self._update_list_title()
        self.thumbs.request(list(self._frame_items), self._thumb_ready)
        if not self.groups:
            self._clear_source_view()

    def _thumb_ready(self, path: str, thumb_icon: QIcon) -> None:
        item = self._frame_items.get(path)
        if item is not None:
            item.setIcon(0, thumb_icon)

    def _update_list_title(self) -> None:
        total = len(self._frame_items)
        on = sum(1 for it in self._frame_items.values()
                 if it.checkState(0) == Qt.CheckState.Checked)
        self.list_title.setText(tr("Zdrojové snímky:") if not total else
                                tr("Zdrojové snímky ({0}):",
                                   total) if on == total
                                else tr("Zdrojové snímky ({0}/{1}):",
                                        on,
                                        total))

    def _clear_source_view(self) -> None:
        self._preview_token += 1
        self._left_pyramid = None
        self.left_view.set_pyramid(None)
        self.pane_source.set_detail(tr("vyber snímek v seznamu vpravo"))

    def _tree_item_changed(self, item: QTreeWidgetItem, _column: int) -> None:
        """Změna zaškrtnutí: popisky se přepočtou jednou po dokončení celé dávky změn.

        Zaškrtnutí dlaždice vyvolá signál pro každý její snímek; přepočet popisku při každém
        z nich byl kvadratický (u 2000 snímků ~6,5 s zamrznutí)."""
        node = item if item.childCount() else item.parent()
        if node is None or node.data(0, Qt.ItemDataRole.UserRole + 1) is None:
            return
        if not self._labels_pending:
            self._labels_pending = True
            QTimer.singleShot(0, self._refresh_labels)

    def _refresh_labels(self) -> None:
        """Popisek dlaždice ukazuje, kolik jejích snímků je zapnuto: Tile_1 (3/5)."""
        self._labels_pending = False
        self.tree.blockSignals(True)
        try:
            for gi in range(self.tree.topLevelItemCount()):
                node = self.tree.topLevelItem(gi)
                name = node.data(0, Qt.ItemDataRole.UserRole + 1)
                total = node.childCount()
                on = sum(1 for i in range(total)
                         if node.child(i).checkState(0) == Qt.CheckState.Checked)
                text = f"{name} ({total})" if on == total else f"{name} ({on}/{total})"
                if node.text(0) != text:
                    node.setText(0, text)
        finally:
            self.tree.blockSignals(False)
        self._update_list_title()

    def _enabled_map(self) -> dict[str, bool]:
        result: dict[str, bool] = {}
        for gi in range(self.tree.topLevelItemCount()):
            node = self.tree.topLevelItem(gi)
            for fi in range(node.childCount()):
                item = node.child(fi)
                result[item.data(0, Qt.ItemDataRole.UserRole)] = \
                    item.checkState(0) == Qt.CheckState.Checked
        return result

    def _checked_groups(self) -> dict[str, list[Path]]:
        """Skupiny jen se zaškrtnutými snímky (vyřazené snímky se nezpracují)."""
        enabled = self._enabled_map()
        result: dict[str, list[Path]] = {}
        for name, files in self.groups.items():
            chosen = [f for f in files if enabled.get(str(f), True)]
            if chosen:
                result[name] = chosen
        return result

    def _tree_selected(self) -> None:
        items = self.tree.selectedItems()
        path = items[0].data(0, Qt.ItemDataRole.UserRole) if items else None
        if not path:
            return
        parent = items[0].parent()
        tile = parent.data(0, Qt.ItemDataRole.UserRole + 1) if parent is not None else ""
        index = (parent.indexOfChild(items[0]) + 1, parent.childCount()) if parent else (1, 1)
        self._source_info = tr("{0} · snímek {1}/{2} · {3}",
                               Path(path).name,
                               index[0],
                               index[1],
                               tile)
        self.pane_source.set_detail(self._source_info)
        self._load_preview(path)

    def _load_preview(self, path: str) -> None:
        """Načte zdrojový snímek na pozadí (velké TIFFy by jinak zamrazily okno).
        Zastaralé odpovědi (uživatel mezitím vybral jiný snímek) se zahodí."""
        self._preview_token += 1
        token = self._preview_token
        tone = self.tone
        worker = Worker(lambda progress, cancel: ImagePyramid(load_image(path)[0], tone=tone))

        def finished(pyramid) -> None:
            self._previews.discard(worker)
            if token == self._preview_token:
                self._left_pyramid = pyramid
                if pyramid.tone != self.tone:          # tón se mezitím změnil
                    pyramid.set_tone(self.tone)
                self.left_view.set_pyramid(pyramid)
                w, h = pyramid.size
                self.pane_source.set_detail(f"{self._source_info} · {w}×{h} px")

        def failed(message: str) -> None:
            self._previews.discard(worker)
            if token == self._preview_token:
                self.statusBar().showMessage(tr("Náhled nelze načíst: {0}",
                                                message), 8000)

        worker.signals.finished.connect(finished)
        worker.signals.failed.connect(failed)
        self._previews.add(worker)
        self.pool.start(worker)

    # ---------- výpočet ----------
    def render(self) -> None:
        if self.worker is not None:
            self.statusBar().showMessage(tr("Výpočet už běží – počkej na dokončení, nebo ho "
                                            "zruš."),
                                         4000)
            return
        if not self.groups:
            safe.information(self, "MicroStack", tr("Nejdřív otevři snímky (Ctrl+O)."))
            return
        try:
            cfg, grid = self.rendering.config()
        except ValueError as exc:
            safe.warning(self, "MicroStack", str(exc))
            return
        cfg = self.settings.apply_to(cfg)
        groups = self._checked_groups()
        if not groups:
            safe.information(self, "MicroStack", tr("Žádný snímek není zaškrtnutý."))
            return
        label = f"{cfg.method} {cfg.radius:g} {cfg.smoothing:g}"
        self._start_render(groups, cfg, grid, label)

    def _start_render(self, groups: dict, cfg, grid, label: str) -> None:
        self._pending = (groups, cfg, grid)
        offsets = {i: o for i, o in self.tile_offsets.items() if i < len(groups)} or None
        self._pending_offsets = dict(offsets or {})
        worker = Worker(lambda progress, cancel: run_project(
            groups, cfg, workers=1, progress=progress, cancel=cancel, grid=grid,
            manual_offsets=offsets))
        worker.signals.progress.connect(self._on_progress)
        worker.signals.finished.connect(lambda res, lb=label: self._on_finished(res, lb))
        worker.signals.failed.connect(self._on_failed)
        self.worker = worker
        self._set_busy(True, label)
        self.pool.start(worker)

    def _cancel(self) -> None:
        if self.worker is not None:
            self.worker.cancel.cancel()

    def _end_task(self) -> None:
        self.worker = None
        self._set_busy(False)

    def _set_busy(self, on: bool, label: str = "") -> None:
        """Zapne nebo vypne všechny signály „počítám“ a znemožní opakované spuštění."""
        self._busy_label = label if on else ""
        self.progress.setValue(0)
        self.progress.setFormat("%p %")
        self.progress.setVisible(on)
        self.cancel_button.setVisible(on)
        for control in (self.render_button, self.act_render, self.act_render_menu):
            control.setEnabled(not on)
        self.render_button.setText(tr("Renderuji…") if on else tr("Vyrenderovat"))
        hint = "" if on else tr(RESULT_HINT)    # nepřekrývat nápis o průběhu
        self.right_view.set_placeholder(hint)
        if on:
            self.pane_result.set_busy(tr("Probíhá skládání ({0})…\n0 %",
                                         label))
            self.pane_result.set_detail(tr("probíhá skládání…"))
            self.setWindowTitle(tr("MicroStack {0} – renderuji…",
                                   __version__))
        else:
            self.pane_result.set_busy(None)
            self.setWindowTitle(f"MicroStack {__version__}")
            self._update_result_header()      # jen záhlaví; zoom a posun výsledku se nemění

    def _on_progress(self, frac: float, text: str) -> None:
        percent = int(frac * 100)
        self.progress.setValue(int(frac * 1000))
        self.statusBar().showMessage(text)
        if self.worker is not None:
            self.render_button.setText(tr("Renderuji… {0} %",
                                          percent))
            self.pane_result.set_busy(tr("Probíhá skládání ({0})…\n{1}\n{2} %",
                                         self._busy_label,
                                         text,
                                         percent))
            self.setWindowTitle(tr("MicroStack {0} – renderuji {1} %",
                                   __version__,
                                   percent))

    def _on_failed(self, message: str) -> None:
        self._end_task()
        if self._close_if_requested():
            return
        safe.warning(self, "MicroStack", message)

    def _on_finished(self, result, label: str) -> None:
        self._end_task()
        groups, cfg, grid = self._pending
        self.last_run = {"groups": groups, "cfg": cfg, "grid": grid, "result": result}
        if result.cancelled:
            self.statusBar().showMessage(tr("Úloha byla zrušena."), 5000)
        if result.grid is not None and grid is not None and grid.auto:
            g = result.grid
            order = g.order if g.cells is None else tr("vlastní pořadí")
            conf = result.grid_confidence or 0.0
            self.statusBar().showMessage(
                tr("Auto-Grid: {0}×{1}, {2}, překryv {3:.0%}/{4:.0%}, spolehlivost {5:.0%}",
                   g.rows,
                   g.cols,
                   order,
                   g.overlap_rows,
                   g.overlap_cols,
                   conf), 15000)
            self.rendering.show_detected_grid(g)
            if result.grid_low_confidence and not self._close_after_cancel:
                safe.warning(
                    self, "MicroStack",
                    tr("Auto-Grid si není jistý, jak dlaždice na sebe navazují (spolehlivost "
                       "{0:.0%}). Zkontroluj mozaiku, případně zadej rozměry mřížky ručně.",
                       conf))
        if result.mosaic is not None:
            ctx = context_from_result(result, groups, cfg)
            info = None
            if result.layout is not None and result.positions is not None:
                base = np.array(result.layout.positions, dtype=np.float64)
                for idx, (ox, oy) in self._pending_offsets.items():
                    base[idx] -= (ox, oy)           # pozice bez ručních posunů
                info = MosaicInfo(list(result.tiles.values()), base,
                                  result.positions, result.mosaic_bits, cfg.blend)
            self._add_output(label, result.mosaic, result.mosaic_bits, context=ctx, mosaic=info)
        else:
            for name, img in result.tiles.items():
                self._add_output(
                    f"{label} – {name}", img, result.bits, tile=name,
                    context=context_from_result(result, groups, cfg, only=name),
                    depth=result.depths.get(name), source_map=result.source_maps.get(name),
                    n_frames=len(result.frame_orders.get(name, [])))
        if result.errors:
            text = "\n".join(f"{k}: {v}" for k, v in result.errors.items())
            if not self._close_after_cancel:
                safe.warning(self, "MicroStack", tr("Některé kroky selhaly:\n{0}",
                                                    text))
        self._close_if_requested()

    def _close_if_requested(self) -> bool:
        """Zavře okno, o jehož zavření uživatel požádal během výpočtu."""
        if not self._close_after_cancel:
            return False
        self._close_after_cancel = False
        QTimer.singleShot(0, self.close)
        return True

    # ---------- výstupy ----------
    def _add_output(self, label: str, image: np.ndarray, bits: int, **extra) -> None:
        h, w = image.shape[:2]
        if h == 0 or w == 0:
            self.statusBar().showMessage(tr("Výstup {0!r} je prázdný a byl vynechán.",
                                            label), 8000)
            return
        self.outputs.append(OutputItem(label, image, bits, **extra))
        self._restore_retouch(self.outputs[-1])
        k = min(1.0, 96 / max(h, w))
        size = (max(1, round(w * k)), max(1, round(h * k)))        # i pro obrazy 2000 × 1 px
        small = cv2.resize(image, size, interpolation=cv2.INTER_AREA)
        item = QListWidgetItem(QIcon(QPixmap.fromImage(to_qimage(tone_map_to_8bit(small)))),
                               label)
        item.setData(Qt.ItemDataRole.UserRole, len(self.outputs) - 1)
        self.film.addItem(item)
        self.retouch.set_outputs([o.label for o in self.outputs])
        self.film.setCurrentItem(item)

    def _film_menu(self, pos) -> None:
        if self.film.itemAt(pos) is None:
            return
        menu = QMenu(self)
        menu.addAction(tr("Odebrat výstup (Delete)"), self._remove_output)
        menu.exec(self.film.viewport().mapToGlobal(pos))

    def _remove_output(self) -> None:
        """Odebere vybraný výstup (uvolní paměť); nesaženou práci jistí potvrzení."""
        items = self.film.selectedItems()
        if not items:
            return
        row = self.film.row(items[0])
        out = self.outputs[items[0].data(Qt.ItemDataRole.UserRole)]
        if not out.saved:
            answer = safe.question(
                self, "MicroStack", tr("Výstup „{0}“ není uložený. Odebrat ho?",
                                       out.label),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)
            if answer != QMessageBox.StandardButton.Yes:
                return
        index = items[0].data(Qt.ItemDataRole.UserRole)
        del self.outputs[index]
        self.film.blockSignals(True)
        self.film.takeItem(row)
        for r in range(self.film.count()):          # indexy ve filmstripu musí sedět
            item = self.film.item(r)
            old = item.data(Qt.ItemDataRole.UserRole)
            item.setData(Qt.ItemDataRole.UserRole, old - 1 if old > index else old)
        self.film.blockSignals(False)
        self.retouch.set_outputs([o.label for o in self.outputs])
        self._nudge_image = None
        if self.film.count():
            self.film.setCurrentRow(min(row, self.film.count() - 1))
        else:
            self.right_view.set_pyramid(None)
            self.right_view.clear_overlay()
            self.pane_result.set_detail(tr("zatím nic nevyrenderováno"))
        self.statusBar().showMessage(tr("Výstup „{0}“ odebrán.",
                                        out.label), 5000)

    def _leave_modes(self) -> None:
        """Esc vypne štětec, měření profilu a posun dlaždic."""
        self.retouch.paint_button.setChecked(False)
        self.depth_panel.measure_button.setChecked(False)
        self.tiles_panel.mode_button.setChecked(False)

    def _selected_output(self) -> OutputItem | None:
        items = self.film.selectedItems()
        return self.outputs[items[0].data(Qt.ItemDataRole.UserRole)] if items else None

    def _output_selected(self) -> None:
        self._hover_tile = None
        self._measure.clear()
        self._nudge_tile = None
        self._nudge_image = None
        self._nudge_layout = None
        self.right_view.clear_overlay()
        self._show_output()
        self._restore_nudge_preview()
        self._refresh_retouch_panel()
        self._refresh_ext_panels()

    def _view_mode(self) -> str:
        out = self._selected_output()
        if out is not None and out.depth is not None and self.depth_panel.hillshade.isChecked():
            return "hillshade"
        return self.retouch.view_mode()

    def _show_output(self) -> None:
        out = self._selected_output()
        if out is not None:
            pyramid = out.get_pyramid(self._view_mode(), self.depth_panel.hillshade_params(),
                                      self.tone)
            if pyramid is out.pyramid and pyramid.tone != self.tone:
                pyramid.set_tone(self.tone)
            if self.right_view.pyramid is not pyramid:      # stejný obraz = zachovat zoom a posun
                self.right_view.set_pyramid(pyramid)
            self.tone_panel.set_histogram(histogram(out.image))
        self._update_result_header()
        self._update_paint_mode()

    def _update_result_header(self) -> None:
        """Záhlaví výsledku podle vybraného výstupu (bez zásahu do zobrazení)."""
        out = self._selected_output()
        if out is None:
            self.pane_result.set_detail(tr("zatím nic nevyrenderováno"))
            return
        h, w = out.image.shape[:2]
        self.pane_result.set_detail(f"{out.label} · {w}×{h} px · {out.bits} bit")

    def insert_scale(self, um_per_px: float) -> None:
        out = self._selected_output()
        if out is None:
            return
        base = out.image.astype(np.float32) / 65535.0 if out.image.dtype == np.uint16 \
            else out.image
        img, length = draw_scale_bar(base, um_per_px)
        # souřadnice se měřítkem nemění, takže retuš ze zdrojových snímků funguje dál;
        # `mosaic` se nepřebírá: posun dlaždic by skládal obraz znovu bez měřítka
        self._add_output(f"{out.label} + {length:g} µm", img, out.bits, tile=out.tile,
                         context=out.context, depth=out.depth, source_map=out.source_map,
                         n_frames=out.n_frames)

    # ---------- retuš ----------
    def _session(self, out: OutputItem) -> RetouchSession:
        if out.session is None:
            out.session = RetouchSession(out.image, out.context)
        return out.session

    def _tab_changed(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        self._update_paint_mode()
        if index == RETOUCH_TAB:
            self._refresh_retouch_panel()

    def _update_paint_mode(self) -> None:
        tab, out = self.tabbar.currentIndex(), self._selected_output()
        on = (tab == RETOUCH_TAB and self.retouch.paint_button.isChecked()
              and self._view_mode() == "result" and out is not None)
        self.right_view.set_paint_mode(on)
        self.right_view.set_brush_diameter(self.retouch.brush().size if on else 0.0)
        pick = out is not None and (
            (tab == DEPTH_TAB and self.depth_panel.measure_button.isChecked()
             and out.depth is not None)
            or (tab == TILES_TAB and self.tiles_panel.mode_button.isChecked()
                and out.mosaic is not None))
        self.right_view.set_pick_mode(bool(pick))
        if not pick:
            self.right_view.clear_overlay()

    def _refresh_retouch_panel(self) -> None:
        out = self._selected_output()
        if out is None:
            self.retouch.set_info(tr("Vyber výstup ve filmstripu."))
            return
        if out.context is None:
            self.retouch.set_info(
                tr("Retuš zdrojovými snímky není pro tento výstup dostupná (mozaika z "
                   "cv2.Stitcher nebo z ní odvozený výstup). Jako zdroj lze použít jiný "
                   "výstup."))
        else:
            self.retouch.set_info(tr("Zdrojové snímky se nabízejí podle dlaždice pod "
                                     "kurzorem.")
                                  if out.tile is None else "")
            if out.tile is not None:
                self.retouch.set_frames(out.context.frame_names(out.tile))
        self._sync_undo_state(out)

    def _sync_undo_state(self, out: OutputItem | None) -> None:
        session = out.session if out is not None else None
        self.retouch.set_undo_state(bool(session and session.can_undo),
                                    bool(session and session.can_redo))

    def _source_ref(self, out: OutputItem, x: float, y: float) -> SourceRef | None:
        other = self.retouch.other_output()
        if other is not None and not 0 <= other < len(self.outputs):
            other = None
        if other is not None:
            if self.outputs[other] is out:
                self.statusBar().showMessage(tr("Zdrojový výstup musí být jiný než "
                                                "retušovaný."), 4000)
                return None
            return SourceRef(image=self.outputs[other].image, output=self.outputs[other].label)
        if out.context is None:
            self.statusBar().showMessage(tr("Pro tento výstup použij jiný výstup jako zdroj."),
                                         4000)
            return None
        tile = out.tile or out.context.tile_at(x, y)
        if tile is None:
            return None
        count = len(out.context.tiles[tile].paths)
        return SourceRef(tile, min(self.retouch.selected_frame(), count - 1))

    def _paint_press(self, x: float, y: float) -> None:
        out = self._selected_output()
        if out is None:
            return
        self._session(out).begin_stroke()
        self._paint_move(x, y)

    def _paint_move(self, x: float, y: float) -> None:
        out = self._selected_output()
        if out is None:
            return
        source = self._source_ref(out, x, y)
        if source is None:
            return
        try:
            rect = self._session(out).stroke_to(x, y, self.retouch.brush(), source)
        except ValueError as exc:
            self.statusBar().showMessage(str(exc), 5000)
            return
        if rect is not None:
            self._after_edit(out, rect)

    def _paint_release(self) -> None:
        out = self._selected_output()
        if out is not None:
            self._session(out).end_stroke()
            self._sync_undo_state(out)

    def _paint_hover(self, x: float, y: float) -> None:
        out = self._selected_output()
        if out is None or out.context is None or out.tile is not None:
            return
        tile = out.context.tile_at(x, y)
        if tile is not None and tile != self._hover_tile:
            self._hover_tile = tile
            self.retouch.set_frames(out.context.frame_names(tile))
            self.statusBar().showMessage(tr("Dlaždice pod kurzorem: {0}",
                                            tile))

    def _after_edit(self, out: OutputItem, rect: tuple[int, int, int, int]) -> None:
        out.saved = False
        out.get_pyramid("result").update_region(*rect)
        self.right_view.refresh()

    def _undo(self) -> None:
        self._history(lambda s: s.undo())

    def _redo(self) -> None:
        self._history(lambda s: s.redo())

    def _history(self, step) -> None:
        out = self._selected_output()
        if out is None or out.session is None:
            return
        rect = step(out.session)
        if rect is not None:
            self._after_edit(out, rect)
        self._sync_undo_state(out)

    # ---------- ukládání obrazů ----------
    def save_selected(self, ext: str, bits: int) -> None:
        out = self._selected_output()
        if out is None:
            safe.information(self, "MicroStack", tr("Vyber výstup ve filmstripu."))
            return
        default = expand_template(self.settings.filename_template,
                                  {"PARAMS": out.label, "NAME": out.label}) + ext
        path, _ = QFileDialog.getSaveFileName(self, tr("Uložit"), default)
        if path:
            self._save(out, self._with_save_suffix(path, ext), bits)

    @staticmethod
    def _with_save_suffix(path: str, ext: str) -> Path:
        """Přípona se doplní, jen když chybí. `with_suffix` by z „vysledek_0.5“ udělalo
        „vysledek_0.tif“ a tiše zahodilo část názvu."""
        p = Path(path)
        return p if p.suffix.lower() in SAVE_EXT else p.with_name(p.name + ext)

    def save_all(self, ext: str, bits: int) -> None:
        if not self.outputs:
            return
        folder = QFileDialog.getExistingDirectory(self, tr("Složka pro uložení"))
        if not folder:
            return
        targets = []
        for i, out in enumerate(self.outputs, 1):
            name = expand_template(self.settings.filename_template,
                                   {"PARAMS": out.label, "NAME": out.label})
            targets.append((out, Path(folder) / f"{i:02d}_{name}{ext}"))
        existing = [p.name for _, p in targets if p.exists()]
        if existing:
            answer = safe.question(
                self, "MicroStack",
                tr("V této složce už existuje {0} souborů se stejným názvem (např. {1}). "
                   "Přepsat je?",
                   len(existing),
                   existing[0]),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)
            if answer != QMessageBox.StandardButton.Yes:
                return
        for out, path in targets:
            self._save(out, path, bits)

    def _save(self, out: OutputItem, path: Path, bits: int) -> None:
        try:
            save_image(path, out.image, bits, self.settings.jpeg_quality, self.settings.dpi)
        except (OSError, ValueError) as exc:
            safe.warning(self, "MicroStack", tr("Uložení selhalo: {0}",
                                                exc))
            return
        out.saved = True
        self.statusBar().showMessage(tr("Uloženo: {0}",
                                        path), 5000)

    # ---------- projekt ----------
    def save_project(self) -> None:
        if not self.groups:
            safe.information(self, "MicroStack", tr("Není co ukládat – otevři snímky."))
            return
        try:
            cfg, grid = self.rendering.config()
        except ValueError as exc:
            safe.warning(self, "MicroStack", str(exc))
            return
        path, _ = QFileDialog.getSaveFileName(self, tr("Uložit projekt"), tr("projekt.mstack"),
                                              tr("MicroStack projekt (*.mstack)"))
        if not path:
            return
        run = self.last_run or {}
        profile = self.textscale.current_profile()
        retouches: dict[str, list] = {}
        for out in self.outputs:
            if out.session is not None and out.session.strokes:
                key, n = out.label, 2
                while key in retouches:
                    key, n = f"{out.label} #{n}", n + 1
                retouches[key] = out.session.strokes
        for label, strokes in self._pending_retouches.items():   # ještě nepřehrané
            retouches.setdefault(label, strokes)
        project = project_from_state(
            self.groups, self._enabled_map(), self.settings.apply_to(cfg), grid,
            run.get("groups"), run.get("result"),
            self.textscale.current_um(), profile,
            retouches=retouches, tile_offsets=self.tile_offsets,
            previous_warps=self._loaded_warps)
        masks = {}
        for i, out in enumerate(self.outputs, 1):
            if out.session is not None and out.session.mask is not None \
                    and out.session.mask.any():
                masks[f"{i:02d}_{safe_name(out.label)}"[:100]] = out.session.mask
        try:
            save_project_file(project, Path(path).with_suffix(".mstack"), masks)
        except (OSError, ProjectError) as exc:
            safe.warning(self, "MicroStack", tr("Projekt se nepodařilo uložit: {0}",
                                                exc))
            return
        self.statusBar().showMessage(tr("Projekt uložen: {0}",
                                        path), 5000)

    def _open_project_path(self, path: Path) -> None:
        self._load_project_from(str(path))

    def load_project(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, tr("Načíst projekt"), "",
                                              tr("MicroStack projekt (*.mstack)"))
        if path:
            self._load_project_from(path)

    def _load_project_from(self, path: str) -> None:
        try:
            project, masks = load_project_file(path)
            cfg, grid = config_from_project(project)
        except ProjectError as exc:
            safe.warning(self, "MicroStack", tr("Projekt nelze načíst: {0}",
                                                exc))
            return
        self.stop_live()
        self.groups = {t.name: [Path(f.path) for f in t.frames] for t in project.tiles}
        self._loaded_warps = {f.path: f.warp for t in project.tiles for f in t.frames
                              if f.warp is not None}
        self._pending_retouches = {r.output: r.strokes for r in project.retouches if r.strokes}
        self.tile_offsets = {int(k): (float(v[0]), float(v[1]))
                             for k, v in (project.tile_offsets or {}).items()}
        self._fill_tree({f.path: f.enabled for t in project.tiles for f in t.frames})
        self.rendering.set_config(cfg, grid)
        self.textscale.set_scale(project.um_per_px, project.calibration_profile)
        notes = []
        missing = missing_files(project)
        if missing:
            notes.append(tr("Chybí {0} souborů (např. {1}).",
                            len(missing),
                            Path(missing[0]).name))
        if self._pending_retouches:
            count = sum(len(s) for s in self._pending_retouches.values())
            names = ", ".join(sorted(self._pending_retouches))
            notes.append(tr("Projekt obsahuje {0} tahů retuše. Přehrají se, jakmile "
                            "vyrenderuješ výstup se stejným názvem ({1}).",
                            count,
                            names))
        elif masks:
            notes.append(tr("Projekt obsahuje {0} masek retuší bez záznamu tahů; starší "
                            "soubor nelze přehrát.",
                            len(masks)))
        if self.tile_offsets:
            notes.append(tr("Obnoveno {0} ručních posunů dlaždic.",
                            len(self.tile_offsets)))
        if notes:
            safe.information(self, "MicroStack", "\n".join(notes))
        self.statusBar().showMessage(tr("Projekt načten: {0}. Spusť Render pro výpočet.",
                                        path), 8000)

    # ---------- obnova retuší z projektu ----------
    def _restore_retouch(self, out: OutputItem) -> None:
        """Přehraje uložené tahy retuše na čerstvě vyrenderovaný výstup stejného názvu."""
        # název se suffixem „posun dlaždic“ mohl vzniknout v jiném jazyce
        names = [out.label]
        for suffix in variants("{0} (posun dlaždic)"):
            for other in variants("{0} (posun dlaždic)"):
                tail = other.format("")
                if out.label.endswith(tail):
                    names.append(suffix.format(out.label[:-len(tail)]))
        key = next((n for n in names if n in self._pending_retouches), None)
        strokes = self._pending_retouches.pop(key, None) if key else None
        if not strokes:
            return
        try:
            session = self._session(out)
        except ValueError as exc:
            self.statusBar().showMessage(tr("Retuš výstupu {0!r} nelze obnovit: {1}",
                                            out.label,
                                            exc), 8000)
            return

        def resolve(label: str):
            for other in self.outputs:
                if other is not out and other.label == label:
                    return other.image
            return None

        applied, skipped, _ = replay_strokes(session, strokes, resolve)
        text = tr("Retuš {0!r}: přehráno {1} tahů",
                  out.label,
                  applied)
        if skipped:
            text += tr(", přeskočeno {0} (chybí zdroj nebo jiná velikost)",
                       skipped)
        self.statusBar().showMessage(text, 8000)

    # ---------- tón (histogram, levels) ----------
    def _tone_changed(self, tone: Tone) -> None:
        self.tone = tone
        self._tone_timer.start()

    def _apply_tone(self) -> None:
        out = self._selected_output()
        if out is not None and out.pyramid is not None:
            out.pyramid.set_tone(self.tone)
            self.right_view.refresh()
        if self._left_pyramid is not None:
            self._left_pyramid.set_tone(self.tone)
            self.left_view.refresh()

    def _tone_auto(self) -> None:
        out = self._selected_output()
        if out is not None:
            black, white = auto_levels(out.image)
            self.tone_panel.set_levels(black, white)

    # ---------- panely Tiles a Depth ----------
    def _refresh_ext_panels(self) -> None:
        out = self._selected_output()
        if out is None or out.mosaic is None:
            self.tiles_panel.set_info(tr("Vyber výstup, který je mozaika sešitá mřížkou "
                                         "(Rendering: Skládání dlaždic)."))
        else:
            self.tiles_panel.set_info(
                tr("Mozaika z {0} dlaždic. Zapni režim, klikni na dlaždici a posuň ji "
                   "šipkami. „Použít“ uloží výsledek jako nový výstup (retuš původního "
                   "výstupu se do něj nepřenáší).",
                   len(out.mosaic.tiles)))
        self.tiles_panel.set_selection(None)
        self.depth_panel.set_info("" if out is not None and out.depth is not None else
                                  tr("Tento výstup nemá hloubkovou mapu (použij metodu B a "
                                     "výstup jedné dlaždice)."))
        self.depth_panel.show_profile(None, "")

    def _picked(self, x: float, y: float) -> None:
        tab = self.tabbar.currentIndex()
        if tab == DEPTH_TAB:
            self._measure_pick(x, y)
        elif tab == TILES_TAB:
            self._nudge_pick(x, y)

    def _arrow(self, dx: int, dy: int) -> None:
        if self.tabbar.currentIndex() == TILES_TAB:
            step = self.tiles_panel.step.value()
            self._nudge(dx * step, dy * step)

    # ----- profil -----
    def _measure_toggled(self, _on: bool) -> None:
        self._measure.clear()
        self.depth_panel.show_profile(None, "")
        self._update_paint_mode()

    def _measure_pick(self, x: float, y: float) -> None:
        out = self._selected_output()
        if out is None or out.depth is None:
            return
        h, w = out.depth.shape[:2]
        point = (min(max(x, 0.0), w - 1.0), min(max(y, 0.0), h - 1.0))
        if len(self._measure) >= 2:
            self._measure.clear()
        self._measure.append(point)
        if len(self._measure) < 2:
            self.right_view.clear_overlay()
            self.statusBar().showMessage(tr("Klikni na druhý bod profilu."), 4000)
            return
        um = self.textscale.current_um()
        try:
            prof = line_profile(out.depth, self._measure[0], self._measure[1], out.n_frames,
                                self.depth_panel.z_step_um(), um)
        except ValueError as exc:
            self.statusBar().showMessage(str(exc), 6000)
            self._measure.clear()
            return
        self.right_view.set_overlay_line(self._measure[0], self._measure[1])
        text = (tr("Délka: {0:.1f} {1}\nRelief (max – min): {2:.3g} {3}",
                   prof.distance[-1],
                   prof.unit_xy,
                   prof.relief,
                   prof.unit_z))
        if prof.unit_z == "rel.":
            text += tr("\nKrok Z neznámý – výška je relativní (0–1).")
        if prof.unit_xy == "px":
            text += tr("\nBez kalibrace – vzdálenost v pixelech.")
        self.depth_panel.show_profile(prof, text)

    # ----- ruční posun dlaždic -----
    def _nudge_pick(self, x: float, y: float) -> None:
        out = self._selected_output()
        if out is None or out.mosaic is None:
            return
        info = out.mosaic
        pos = self._nudge_layout if self._nudge_layout is not None else info.int_positions
        h, w = info.tiles[0].shape[:2]
        best, best_d = None, -1.0
        for i, (tx, ty) in enumerate(pos):
            lx, ly = x - tx, y - ty
            if 0 <= lx < w and 0 <= ly < h:
                d = min(lx + 1, w - lx, ly + 1, h - ly)
                if d > best_d:
                    best, best_d = i, d
        if best is None:
            return
        self._nudge_tile = best
        self.right_view.set_overlay_rect(float(pos[best][0]), float(pos[best][1]), w, h)
        self.tiles_panel.set_selection(f"#{best + 1}", self.tile_offsets.get(best, (0.0, 0.0)))

    def _nudge(self, dx: int, dy: int) -> None:
        if self._nudge_tile is None:
            self.statusBar().showMessage(tr("Nejdřív klikni na dlaždici v mozaice."), 4000)
            return
        ox, oy = self.tile_offsets.get(self._nudge_tile, (0.0, 0.0))
        self.tile_offsets[self._nudge_tile] = (ox + dx, oy + dy)
        self.tiles_panel.set_selection(f"#{self._nudge_tile + 1}",
                                       self.tile_offsets[self._nudge_tile])
        self._nudge_timer.start()

    def _nudge_reset_tile(self) -> None:
        if self._nudge_tile is not None and self._nudge_tile in self.tile_offsets:
            del self.tile_offsets[self._nudge_tile]
            self.tiles_panel.set_selection(f"#{self._nudge_tile + 1}")
            self._nudge_timer.start()

    def _nudge_reset_all(self) -> None:
        self.tile_offsets.clear()
        if self._nudge_tile is not None:
            self.tiles_panel.set_selection(f"#{self._nudge_tile + 1}")
        self._nudge_timer.start()

    def _restore_nudge_preview(self) -> None:
        """Po návratu k mozaice znovu ukáže posuny, které jsou v panelu Dlaždice nenulové."""
        out = self._selected_output()
        if out is None or out.mosaic is None:
            return
        info = out.mosaic
        try:
            positions = apply_offsets(info.positions, self.tile_offsets)
        except ValueError:                  # posuny patří k jiné mřížce
            return
        if not np.array_equal(np.rint(positions - positions.min(axis=0)), info.int_positions):
            self._nudge_timer.start()

    def _recompose_nudge(self) -> None:
        out = self._selected_output()
        if out is None or out.mosaic is None:
            return
        if self._nudge_worker is not None:          # předchozí výpočet ještě běží
            self._nudge_dirty = True
            return
        info = out.mosaic
        try:
            positions = apply_offsets(info.positions, self.tile_offsets)
        except ValueError as exc:
            self.statusBar().showMessage(str(exc), 6000)
            return
        dtype = "uint16" if info.bits == 16 else "float32"
        worker = Worker(lambda progress, cancel: compose_grid(
            info.tiles, positions, 0.2, True, dtype, cancel=cancel, blend=info.blend))

        def done(res) -> None:
            self._nudge_worker = None
            mosaic, pos = res
            if self._selected_output() is out:       # jinak by se použil na cizí výstup
                self._nudge_image, self._nudge_layout = mosaic, pos
                self.right_view.set_pyramid(ImagePyramid(mosaic, tone=self.tone), keep_view=True)
                if self._nudge_tile is not None:
                    h, w = info.tiles[0].shape[:2]
                    self.right_view.set_overlay_rect(float(pos[self._nudge_tile][0]),
                                                     float(pos[self._nudge_tile][1]), w, h)
            if self._nudge_dirty:
                self._nudge_dirty = False
                self._recompose_nudge()

        def failed(message: str) -> None:
            self._nudge_worker = None
            self.statusBar().showMessage(tr("Přeskládání selhalo: {0}",
                                            message), 8000)

        worker.signals.finished.connect(done)
        worker.signals.failed.connect(failed)
        self._nudge_worker = worker
        self.pool.start(worker)

    def _nudge_apply(self) -> None:
        out = self._selected_output()
        if out is None or out.mosaic is None or self._nudge_image is None:
            self.statusBar().showMessage(tr("Žádná změna k uložení."), 4000)
            return
        info = out.mosaic
        moved = MosaicInfo(info.tiles, info.positions, self._nudge_layout, info.bits, info.blend)
        image = self._nudge_image
        self._add_output(tr("{0} (posun dlaždic)", out.label), image, out.bits, mosaic=moved)

    # ---------- sledování složky (live capture) ----------
    def start_live(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, tr("Složka, do které kamera ukládá snímky"))
        if not folder:
            return
        try:
            monitor = FolderMonitor(folder)
        except ValueError as exc:
            safe.warning(self, "MicroStack", str(exc))
            return
        self.stop_live()
        self.monitor, self.live = monitor, LiveCapture()
        self.live.new_tile()
        self.tile_offsets.clear()
        self.groups = self.live.groups
        self._fill_tree()
        self._watcher.addPath(str(monitor.folder))
        self._live_timer.start()
        self.statusBar().showMessage(
            tr("Sleduji {0}: nové snímky půjdou do {1}. F8 = další dlaždice, F9 = náhled "
               "hned.",
               monitor.folder,
               self.live.current), 10000)

    def stop_live(self) -> None:
        if self.monitor is None:
            return
        self._live_timer.stop()
        watched = self._watcher.directories()
        if watched:
            self._watcher.removePaths(watched)
        self.monitor, self.live = None, None
        self.statusBar().showMessage(tr("Sledování složky ukončeno."), 5000)

    def live_next_tile(self) -> None:
        if self.live is None:
            self.statusBar().showMessage(tr("Sledování složky není zapnuté."), 4000)
            return
        name = self.live.new_tile()
        self.groups = self.live.groups
        self._fill_tree(self._enabled_map())
        self.statusBar().showMessage(tr("Další snímky půjdou do {0}.",
                                        name), 5000)

    def live_preview_now(self) -> None:
        if self.live is None:
            self.statusBar().showMessage(tr("Sledování složky není zapnuté."), 4000)
        elif self.worker is not None:
            self.statusBar().showMessage(tr("Výpočet ještě běží."), 4000)
        else:
            self._live_render()

    def _live_poll(self) -> None:
        if self.monitor is None or self.live is None:
            return
        new = self.monitor.poll()
        if new:
            self.live.add(new)
            self.groups = self.live.groups
            self._fill_tree(self._enabled_map())
            self.statusBar().showMessage(tr("Live: +{0} snímků do {1}",
                                            len(new),
                                            self.live.current), 4000)
        if self.worker is None and self.live.preview_due():
            self._live_render()

    def _live_render(self) -> None:
        """Rychlý náhled aktuální dlaždice (poloviční rozlišení, bez mřížky)."""
        groups = self.live.current_group() if self.live is not None else {}
        if not groups:
            self.statusBar().showMessage(tr("Aktuální dlaždice je prázdná – nejdřív přidej "
                                            "snímky."),
                                         5000)
            return
        if self.worker is not None:
            return
        try:
            cfg = self.rendering.config()[0]
            cfg = replace(self.settings.apply_to(cfg), scale=0.5)
        except ValueError as exc:
            self.statusBar().showMessage(str(exc), 6000)
            return
        name = self.live.current
        self.live.mark_previewed()
        self._start_render(groups, cfg, None, f"Live {name} ({len(groups[name])})")

    # ---------- dialogy ----------
    def open_preferences(self) -> None:
        dialog = PreferencesDialog(self.settings, self.store, self)
        if not dialog.exec():
            return
        language_changed = dialog.settings.language != self.settings.language
        self.settings, self.store = dialog.settings, dialog.store
        try:
            self.settings.save(self.settings_path)
            self.store.save(self.calibration_path)
        except OSError as exc:
            safe.warning(self, "MicroStack", tr("Předvolby se nepodařilo uložit: {0}",
                                                exc))
        self._apply_settings()
        self.textscale.reload_profiles(self.store)
        if language_changed:
            # hláška dvojjazyčně: nový jazyk se použije až po restartu
            text = "Jazyk se změní po restartu programu."
            safe.information(self, "MicroStack", "\n".join(variants(text)))

    def open_batch(self) -> None:
        try:
            cfg, grid = self.rendering.config()
        except ValueError as exc:
            safe.warning(self, "MicroStack", str(exc))
            return
        BatchDialog(self.settings.apply_to(cfg), grid, self).exec()

    # ---------- zavření okna ----------
    def closeEvent(self, event) -> None:
        """Během výpočtu okno nezavřít: vlákno by po dokončení posílalo signály zničeným
        widgetům. Výpočet se zruší a okno se zavře, až skončí."""
        unsaved = [o for o in self.outputs if not o.saved]
        if unsaved and self.worker is None:
            answer = safe.question(
                self, "MicroStack",
                tr("Neuložených výstupů: {0}. Při zavření o ně přijdeš. Zavřít přesto?",
                   len(unsaved)),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
        self._preview_token += 1          # zahodit případné dobíhající náhledy
        self.stop_live()
        if self.worker is not None:
            self.worker.cancel.cancel()
            self._close_after_cancel = True
            self.statusBar().showMessage(tr("Ruším výpočet, okno se potom zavře…"))
            event.ignore()
            return
        self.thumbs.shutdown()
        super().closeEvent(event)

    # ---------- zobrazení ----------
    def _sync(self, src: ImageView, dst: ImageView) -> None:
        self.zoom_label.setText(f"{src.zoom_percent():.1f} %")
        self._update_zoom_slider(src)
        if self._syncing or not self.two_views.isChecked():
            return
        self._syncing = True
        try:
            dst.setTransform(src.transform())
            dst.horizontalScrollBar().setValue(src.horizontalScrollBar().value())
            dst.verticalScrollBar().setValue(src.verticalScrollBar().value())
        finally:
            self._syncing = False

    def _toggle_views(self) -> None:
        self._set_view_mode(self._pair_mode if self.two_views.isChecked() else "single")

    def _equalize_views(self) -> None:
        """Zdrojový a výsledný pohled dostanou stejnou velikost (dokud je uživatel neposune)."""
        sizes = self.views.sizes()
        total = sum(sizes)
        if total > 0 and len(set(sizes)) > 1:
            self.views.setSizes([total // 2, total - total // 2])

    def _reset_views(self) -> None:
        self._views_equal = True
        self._equalize_views()

    def resizeEvent(self, event) -> None:  # noqa: N802 – název dán Qt
        super().resizeEvent(event)
        if self._views_equal:
            QTimer.singleShot(0, self._equalize_views)

    def showEvent(self, event) -> None:  # noqa: N802 – název dán Qt
        super().showEvent(event)
        if self._views_equal:
            QTimer.singleShot(0, self._equalize_views)

    def _set_view_mode(self, mode: str) -> None:
        """Rozložení: side = vedle sebe, stack = pod sebou, single = jen výsledek."""
        if mode in ("side", "stack"):
            self._pair_mode = mode
            self.views.setOrientation(Qt.Orientation.Horizontal if mode == "side"
                                      else Qt.Orientation.Vertical)
        self.pane_source.setVisible(mode != "single")
        self._reset_views()
        for widget, checked in ((self.two_views, mode != "single"),
                                (self.act_side, mode == "side"),
                                (self.act_stack, mode == "stack"),
                                (self.act_single, mode == "single")):
            widget.blockSignals(True)
            widget.setChecked(checked)
            widget.blockSignals(False)

    _ZOOM_MIN, _ZOOM_MAX = 2.0, 3200.0

    def _active_view(self) -> ImageView:
        return self.right_view

    def _set_zoom(self, percent: float) -> None:
        self._active_view().set_zoom_percent(percent)

    def _zoom_step(self, factor: float) -> None:
        self._active_view().zoom_by(factor)

    def _slider_zoom(self, value: int) -> None:
        if self._syncing_slider:
            return
        ratio = self._ZOOM_MAX / self._ZOOM_MIN
        self._set_zoom(self._ZOOM_MIN * ratio ** (value / 1000.0))

    def _update_zoom_slider(self, view: ImageView) -> None:
        percent = min(max(view.zoom_percent(), self._ZOOM_MIN), self._ZOOM_MAX)
        value = round(1000 * math.log(percent / self._ZOOM_MIN)
                      / math.log(self._ZOOM_MAX / self._ZOOM_MIN))
        self._syncing_slider = True
        self.zoom_slider.setValue(value)
        self._syncing_slider = False

    def _fit_all(self) -> None:
        self.left_view.fit()
        self.right_view.fit()
