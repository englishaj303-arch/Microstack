"""Testy skutečného Qt rozhraní (PySide6, režim offscreen). Bez PySide6 se přeskočí."""
import os
import tempfile
import time
from pathlib import Path

import numpy as np
import pytest
from helpers import make_stack, texture

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtGui import QCloseEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox  # noqa: E402

from microstack.files import save_image  # noqa: E402
from microstack.gui.main_window import MainWindow  # noqa: E402
from microstack.gui.theme import apply_theme  # noqa: E402


@pytest.fixture(scope="module")
def app():
    application = QApplication.instance() or QApplication([])
    apply_theme(application)
    return application


@pytest.fixture
def win(app, monkeypatch):
    monkeypatch.setenv("MICROSTACK_CONFIG_DIR", tempfile.mkdtemp())
    window = MainWindow()
    window.show()
    app.processEvents()
    yield window
    window.film.blockSignals(True)
    window.outputs.clear()                  # zavření bez dotazu na neuložené výstupy
    window.close()


def _answer(monkeypatch, button):
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: button))
    for name in ("information", "warning", "critical"):
        monkeypatch.setattr(QMessageBox, name,
                            staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))


def _pump(app, until=None, limit=60.0, sec=0.0):
    start = time.time()
    while time.time() - start < (limit if until else sec):
        app.processEvents()
        if until and until():
            return True
        time.sleep(0.01)
    return not until


def _image(seed=1):
    return texture(60, 80, seed=seed).astype(np.float32)


def test_window_fits_small_laptop_screen(win, app):
    assert win.minimumSizeHint().height() <= 560
    win.resize(1100, 640)
    app.processEvents()
    assert win.height() == 640


def test_ui_is_czech_and_has_tooltips(win):
    tabs = [win.tabbar.tabText(i) for i in range(win.tabbar.count())]
    assert tabs[0] == "Skládání" and "Rendering" not in tabs and "Saving" not in tabs
    assert win.rendering.radius.toolTip() and win.rendering.auto_grid.toolTip()
    assert [a.text() for a in win.menuBar().actions()][:2] == ["Soubor", "Úpravy"]


def test_save_suffix_keeps_dots_in_name(win):
    f = MainWindow._with_save_suffix
    assert f("vysledek_0.5", ".tif") == Path("vysledek_0.5.tif")
    assert f("a.png", ".tif") == Path("a.png")
    assert f("a.TIF", ".tif") == Path("a.TIF")
    assert f("bez_pripony", ".jpg") == Path("bez_pripony.jpg")


def test_save_all_asks_before_overwriting(win, monkeypatch):
    win._add_output("A", _image(1), 16)
    out_dir = Path(tempfile.mkdtemp())
    monkeypatch.setattr(QFileDialog, "getExistingDirectory",
                        staticmethod(lambda *a, **k: str(out_dir)))
    _answer(monkeypatch, QMessageBox.StandardButton.Yes)
    win.save_all(".tif", 16)
    (target,) = out_dir.iterdir()
    target.write_bytes(b"puvodni")
    _answer(monkeypatch, QMessageBox.StandardButton.No)
    win.save_all(".tif", 16)
    assert target.read_bytes() == b"puvodni"                    # odmítnuto, soubor zůstal
    _answer(monkeypatch, QMessageBox.StandardButton.Yes)
    win.save_all(".tif", 16)
    assert target.read_bytes() != b"puvodni"


def test_close_asks_about_unsaved_outputs(win, monkeypatch):
    win._add_output("A", _image(1), 16)
    _answer(monkeypatch, QMessageBox.StandardButton.No)
    event = QCloseEvent()
    win.closeEvent(event)
    assert not event.isAccepted()
    win.outputs[0].saved = True
    event = QCloseEvent()
    win.closeEvent(event)
    assert event.isAccepted()


def test_remove_output_keeps_indices_consistent(win, monkeypatch):
    for k, name in enumerate("ABC"):
        win._add_output(name, _image(k), 16)
        win.outputs[-1].saved = True
    win.film.setCurrentRow(1)
    win._remove_output()
    assert [o.label for o in win.outputs] == ["A", "C"]
    assert win.film.count() == 2
    win.film.setCurrentRow(1)
    assert win._selected_output().label == "C"
    win.film.setCurrentRow(0)
    win._remove_output()
    win._remove_output()
    assert win.outputs == [] and win.film.count() == 0


def test_unsaved_output_removal_is_confirmed(win, monkeypatch):
    win._add_output("A", _image(1), 16)
    _answer(monkeypatch, QMessageBox.StandardButton.No)
    win._remove_output()
    assert len(win.outputs) == 1


def test_escape_leaves_brush_and_other_modes(win):
    win.retouch.paint_button.setChecked(True)
    win.depth_panel.measure_button.setChecked(True)
    win.tiles_panel.mode_button.setChecked(True)
    win._leave_modes()
    assert not (win.retouch.paint_button.isChecked() or win.depth_panel.measure_button.isChecked()
                or win.tiles_panel.mode_button.isChecked())


def test_tile_label_shows_enabled_frames(win):
    files = [Path(f"{i}.tif") for i in range(5)]
    win.groups = {"Tile_1": files}
    win._fill_tree()
    node = win.tree.topLevelItem(0).child(0)
    assert node.text(0) == "Tile_1 (5)"
    node.child(0).setCheckState(0, Qt.CheckState.Unchecked)
    node.child(1).setCheckState(0, Qt.CheckState.Unchecked)
    assert node.text(0) == "Tile_1 (3/5)"
    node.setCheckState(0, Qt.CheckState.Checked)              # jedním klikem zapnout vše
    assert node.text(0) == "Tile_1 (5)"


def test_grid_defaults_and_combo_keys(win):
    r = win.rendering
    r.grid_box.setChecked(True)
    assert (r.rows.value(), r.cols.value()) == (2, 2)
    cfg, grid = r.config()
    assert grid.order == "snake" and cfg.blend == "softmax"
    r.blend.setCurrentIndex(r.blend.findData("multiband"))
    r.order.setCurrentIndex(r.order.findData("raster"))
    cfg, grid = r.config()
    assert cfg.blend == "multiband" and grid.order == "raster"
    r.auto_grid.setChecked(True)
    assert r.config()[1].auto and not r.rows.isEnabled()


def test_brush_circle_follows_cursor_in_paint_mode(win, app):
    win._add_output("A", _image(1), 16, tile=None)
    win.right_view.set_pyramid(win.outputs[0].get_pyramid("result"))
    win.right_view.set_paint_mode(True)
    win.right_view.set_brush_diameter(30.0)
    QTest.mouseMove(win.right_view.viewport(), QPoint(40, 40))
    app.processEvents()
    item = win.right_view._brush_item
    assert item is not None and item.isVisible() and abs(item.rect().width() - 30.0) < 1e-6
    win.right_view.set_paint_mode(False)
    assert not item.isVisible()


def test_zoom_out_is_possible_for_huge_images(win):
    view = win.right_view
    view._scene.setSceneRect(0, 0, 200_000, 150_000)
    assert view._min_scale() < 0.02
    view.zoom_by(0.5)
    before = view.transform().m11()
    for _ in range(40):
        view.zoom_by(0.5)
    assert view.transform().m11() <= before and view.transform().m11() >= view._min_scale() * 0.99


def test_corrupt_settings_are_backed_up_not_overwritten(app, monkeypatch):
    d = Path(tempfile.mkdtemp())
    (d / "settings.json").write_text("{rozbité")
    monkeypatch.setenv("MICROSTACK_CONFIG_DIR", str(d))
    window = MainWindow()
    window.close()
    assert (d / "settings.json.bad").read_text() == "{rozbité"
    assert not (d / "settings.json").exists()


def test_render_with_auto_grid_reports_confidence(win, app, monkeypatch):
    _answer(monkeypatch, QMessageBox.StandardButton.Ok)
    root = Path(tempfile.mkdtemp())
    big = texture(520, 640, seed=12)
    for i, (x, y) in enumerate([(0, 0), (260, 0)], 1):
        for k, f in enumerate(make_stack(big[y:y + 300, x:x + 380], n=5, depths=(1, 3))):
            save_image(root / f"Tile_{i}" / f"{k}.tif", f, 16)
    monkeypatch.setattr(QFileDialog, "getExistingDirectory",
                        staticmethod(lambda *a, **k: str(root)))
    win.open_folder()
    win.rendering.grid_box.setChecked(True)
    win.rendering.auto_grid.setChecked(True)
    win.render()
    assert _pump(app, until=lambda: win.worker is None, limit=120)
    assert [o.label for o in win.outputs] == ["C 8 4"]
    assert "spolehlivost" in win.statusBar().currentMessage()
    assert (win.rendering.rows.value(), win.rendering.cols.value()) == (1, 2)


def test_batch_dialog_modes_fields_and_multi_remove(win, monkeypatch):
    from PySide6.QtWidgets import QTableWidgetItem, QTableWidgetSelectionRange

    from microstack.gui.dialogs import BatchDialog
    from microstack.pipeline import StackConfig
    dlg = BatchDialog(StackConfig(), None, win)
    assert [dlg.mode.itemData(i) for i in range(3)] == ["folders", "count", "gap"]
    assert not dlg.per_group.isEnabled() and not dlg.gap.isEnabled()
    dlg.mode.setCurrentIndex(1)
    assert dlg.per_group.isEnabled() and not dlg.gap.isEnabled()
    dlg.mode.setCurrentIndex(2)
    assert dlg.gap.isEnabled() and not dlg.per_group.isEnabled()
    for k in range(4):
        dlg.table.insertRow(k)
        for col, text in enumerate((f"v{k}", f"/x/{k}", "", "čeká")):
            dlg.table.setItem(k, col, QTableWidgetItem(text))
    dlg.table.setRangeSelected(QTableWidgetSelectionRange(0, 0, 2, 3), True)
    dlg._remove()
    assert dlg.table.rowCount() == 1 and dlg.table.item(0, 0).text() == "v3"


def test_batch_dialog_warns_before_overwriting_results(win, monkeypatch):
    from PySide6.QtWidgets import QTableWidgetItem

    from microstack.gui.dialogs import BatchDialog
    from microstack.pipeline import StackConfig
    out_root = Path(tempfile.mkdtemp())
    (out_root / "01_vzorek").mkdir()
    (out_root / "01_vzorek" / "stary.tif").write_bytes(b"x")
    dlg = BatchDialog(StackConfig(), None, win)
    dlg.out_root = out_root
    dlg.table.insertRow(0)
    for col, text in enumerate(("vzorek", str(out_root), "", "čeká")):
        dlg.table.setItem(0, col, QTableWidgetItem(text))
    asked = []
    monkeypatch.setattr(QMessageBox, "question", staticmethod(
        lambda *a, **k: asked.append(a[2]) or QMessageBox.StandardButton.No))
    dlg._start()
    assert asked and "01_vzorek" in asked[0] and dlg.worker is None


# ---------- verze 0.4: přetažení souborů, označené panely, vzhled ----------
def _tifs(n=3, seed=2):
    root = Path(tempfile.mkdtemp())
    paths = []
    for k, f in enumerate(make_stack(texture(120, 160, seed=seed), n=n, depths=(1, 2))):
        path = root / f"Safir{k + 1}.tif"
        save_image(path, f, 16)
        paths.append(path)
    return root, paths


def _drop(win, paths):
    """Simuluje přetažení souborů z Průzkumníka do okna (události dragEnter + drop)."""
    import warnings

    from PySide6.QtCore import QMimeData, QPointF, QUrl
    from PySide6.QtGui import QDragEnterEvent, QDropEvent
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(p)) for p in paths])
    pos = QPointF(200, 200)
    with warnings.catch_warnings():                # tento konstruktor Qt označuje za zastaralý
        warnings.simplefilter("ignore", DeprecationWarning)
        enter = QDragEnterEvent(pos.toPoint(), Qt.DropAction.CopyAction, mime,
                                Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    win.dragEnterEvent(enter)
    overlay_visible = win.drop_overlay.isVisible()
    drop = QDropEvent(pos, Qt.DropAction.CopyAction, mime, Qt.MouseButton.LeftButton,
                      Qt.KeyboardModifier.NoModifier)
    win.dropEvent(drop)
    return enter.isAccepted(), overlay_visible, drop.isAccepted()


def test_only_the_window_accepts_drops(win):
    from PySide6.QtWidgets import QWidget
    assert win.acceptDrops()
    offenders = [type(w).__name__ for w in win.findChildren(QWidget) if w.acceptDrops()]
    assert offenders == []                 # jinak by např. textové pole přetažení odmítlo


def test_dropping_files_adds_them_with_thumbnails(win, app):
    _, paths = _tifs(3)
    accepted, overlay, dropped = _drop(win, paths)
    assert accepted and overlay and dropped and not win.drop_overlay.isVisible()
    assert list(win.groups) == ["Tile_1"] and win.groups["Tile_1"] == paths
    assert "Přidáno 3 snímků" in win.statusBar().currentMessage()
    assert win.list_title.text() == "Zdrojové snímky (3):"
    assert _pump(app, until=lambda: all(not i.icon(0).isNull()
                                        for i in win._frame_items.values()), limit=20)
    # přetažení stejných snímků podruhé nic nepřidá
    _drop(win, paths)
    assert "už v seznamu" in win.statusBar().currentMessage()
    assert len(win.groups["Tile_1"]) == 3


def test_dropping_folder_with_subfolders_creates_tiles(win):
    root = Path(tempfile.mkdtemp())
    for name in ("Dlazdice_1", "Dlazdice_2"):
        for k, f in enumerate(make_stack(texture(60, 80, seed=4), n=2, depths=(1, 2))):
            save_image(root / name / f"{k}.tif", f, 16)
    _drop(win, [root])
    assert list(win.groups) == ["Dlazdice_1", "Dlazdice_2"]
    assert all(len(v) == 2 for v in win.groups.values())


def test_dropping_unsupported_items_gives_a_message(win):
    note = Path(tempfile.mkdtemp()) / "poznamky.txt"
    note.write_text("ahoj")
    _drop(win, [note])
    assert win.groups == {} and "žádné podporované snímky" in win.statusBar().currentMessage()


def test_dropping_a_project_file_opens_it(win, monkeypatch):
    from microstack.project import project_from_state, save_project_file
    _answer(monkeypatch, QMessageBox.StandardButton.Ok)
    root, paths = _tifs(2)
    proj = project_from_state({"Tile_X": paths}, {}, win.rendering.config()[0], None)
    target = root / "vzorek.mstack"
    save_project_file(proj, target)
    _drop(win, [target])
    assert list(win.groups) == ["Tile_X"]


def test_pane_headers_name_source_and_result(win, app, monkeypatch):
    assert win.pane_source.badge.text().startswith("ZDROJ")
    assert win.pane_result.badge.text() == "VÝSLEDEK"
    assert win.left_view._placeholder and win.right_view._placeholder
    _answer(monkeypatch, QMessageBox.StandardButton.Ok)
    _, paths = _tifs(4)
    _drop(win, paths)
    win.tree.setCurrentItem(win._frame_items[str(paths[1])])
    assert _pump(app, until=lambda: "px" in win.pane_source.detail.text(), limit=20)
    assert "Safir2.tif" in win.pane_source.detail.text()
    assert "snímek 2/4" in win.pane_source.detail.text()
    win.render()
    assert _pump(app, until=lambda: win.worker is None, limit=120)
    detail = win.pane_result.detail.text()
    assert "C 8 4" in detail and "160×120 px" in detail and "16 bit" in detail


def test_view_mode_buttons_switch_layout(win):
    win.act_stack.trigger()
    assert win.views.orientation() == Qt.Orientation.Vertical and win.two_views.isChecked()
    win.act_single.trigger()
    assert not win.pane_source.isVisibleTo(win) and not win.two_views.isChecked()
    win.act_side.trigger()
    assert win.views.orientation() == Qt.Orientation.Horizontal
    assert win.pane_source.isVisibleTo(win) and win.act_side.isChecked()
    win.two_views.trigger()                               # volba v menu Zobrazení
    assert not win.pane_source.isVisibleTo(win) and win.act_single.isChecked()


def test_remove_and_move_frames_in_the_list(win):
    _, paths = _tifs(4)
    _drop(win, paths)
    names = lambda: [p.name for p in win.groups["Tile_1"]]  # noqa: E731
    win.tree.clearSelection()                              # po přetažení je vybrán první snímek
    win._frame_items[str(paths[2])].setSelected(True)
    win._move_frames(-1)
    assert names() == ["Safir1.tif", "Safir3.tif", "Safir2.tif", "Safir4.tif"]
    assert win._frame_items[str(paths[2])].isSelected()
    win._move_frames(-1)
    win._move_frames(-1)                                   # už je nahoře: nic se nestane
    assert names()[0] == "Safir3.tif"
    win.tree.clearSelection()
    win._frame_items[str(paths[0])].setSelected(True)
    win._remove_frames()
    assert [p.name for p in win.groups["Tile_1"]] == ["Safir3.tif", "Safir2.tif", "Safir4.tif"]
    win.tree.selectAll()
    win._remove_frames()
    assert win.groups == {} and win.list_title.text() == "Zdrojové snímky:"
    assert win.left_view._pyramid is None


def test_clear_list_button_empties_everything(win):
    _, paths = _tifs(2)
    _drop(win, paths)
    win._clear_frames()
    assert win.groups == {} and win.tree.topLevelItemCount() == 1


def test_zoom_controls_in_status_bar(win, app):
    win._add_output("A", _image(1), 16)
    win.film.setCurrentRow(0)
    app.processEvents()
    win._set_zoom(100.0)
    assert abs(win.right_view.zoom_percent() - 100.0) < 0.5
    assert win.zoom_label.text().startswith("100")
    before = win.zoom_slider.value()
    win._zoom_step(2.0)
    assert win.zoom_slider.value() > before
    win.zoom_slider.setValue(0)
    assert abs(win.right_view.zoom_percent() - 2.0) < 0.2
    win._fit_all()
    assert win.zoom_slider.value() > 0


def test_toolbar_icons_and_help(win, monkeypatch):
    from PySide6.QtWidgets import QToolBar
    bar = win.findChild(QToolBar)
    actions = {a.text(): a for a in bar.actions() if a.text()}
    assert {"Vyrenderovat", "Vedle sebe", "Pod sebou", "Jen výsledek"} <= set(actions)
    assert all(not a.icon().isNull() for a in actions.values())
    shown = []
    monkeypatch.setattr(QMessageBox, "information",
                        staticmethod(lambda *a, **k: shown.append(a[2])))
    win.show_help()
    assert "Přetáhni soubory" in shown[0] and "Ctrl+R" in shown[0]


def test_every_icon_renders_and_unknown_name_is_rejected(app):
    from microstack.gui.icons import app_icon, icon
    for name in ("open", "remove", "clear", "side", "stack", "single", "render", "help", "save",
                 "settings", "up", "down", "fit", "zoom_in", "zoom_out", "one"):
        pix = icon(name).pixmap(24, 24)
        assert not pix.isNull()
    assert not app_icon().isNull()
    with pytest.raises(ValueError):
        icon("nesmysl")
