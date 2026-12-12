"""Smoke test GUI proti zástupnému PySide6 (z kořene projektu: python tests/gui_stub_smoke.py).

Chytá jen překlepy, nedefinované názvy a chyby v logice okna (tah štětcem, undo/redo,
zavření okna, prázdný výstup, náhled na pozadí). Správnost volání Qt NEOVĚŘUJE.
"""
from __future__ import annotations

import importlib
import sys
import types
from pathlib import Path
from unittest.mock import MagicMock

import numpy as np


class _Meta(type):
    def __getattr__(cls, name):
        return MagicMock(name=name)


class _Stub(metaclass=_Meta):
    def __init__(self, *args, **kwargs):
        pass

    def __getattr__(self, name):
        return MagicMock(name=name)

    def closeEvent(self, event):  # noqa: N802 – zástupná obdoba Qt metody pro super()
        pass


def _module(name: str) -> types.ModuleType:
    mod = types.ModuleType(name)

    def getter(attr):
        if attr in ("Signal", "Slot"):
            return lambda *args, **kwargs: MagicMock()
        return _Meta(attr, (_Stub,), {})

    mod.__getattr__ = getter
    return mod


class _FakeEvent:
    def __init__(self):
        self.ignored = False

    def ignore(self):
        self.ignored = True


def main() -> int:
    for name in ("PySide6", "PySide6.QtCore", "PySide6.QtGui", "PySide6.QtWidgets"):
        sys.modules[name] = _module(name)
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    main_window = importlib.import_module("microstack.gui.main_window")
    dialogs = importlib.import_module("microstack.gui.dialogs")
    for name in ("panels", "viewport", "qt_tasks", "theme", "app"):
        importlib.import_module(f"microstack.gui.{name}")      # kontrola názvů a syntaxe
    from microstack.pipeline import StackConfig
    from microstack.retouch import Brush, RetouchContext, TileGeometry
    from microstack.tasks import CancelToken

    win = main_window.MainWindow()
    rng = np.random.default_rng(0)
    source = rng.random((100, 120, 3)).astype(np.float32)
    identity = np.stack([np.eye(2, 3)]).astype(np.float32)
    geometry = TileGeometry("A", 0, 0, 100, 120, [Path("a")], identity, np.ones(1, np.float32))
    context = RetouchContext({"A": geometry}, lambda path: source)
    canvas = rng.random((100, 120, 3)).astype(np.float32)
    win._add_output("x", canvas, 16, tile="A", context=context, n_frames=1)
    out = win.outputs[0]
    win._selected_output = lambda: out
    win.retouch.brush = lambda: Brush(size=30, hardness=1.0)
    win.retouch.selected_frame = lambda: 0
    win.retouch.other_output = lambda: None
    win.retouch.frames = MagicMock()
    win.retouch.frames.currentRow.return_value = 0

    before = canvas.copy()
    win._paint_press(50.0, 50.0)
    win._paint_move(60.0, 50.0)
    win._paint_release()
    assert not np.array_equal(canvas, before), "retuš nic nezměnila"
    assert np.allclose(canvas[50, 55], source[50, 55], atol=1e-6)
    win._undo()
    assert np.array_equal(canvas, before)
    win._redo()
    assert not np.array_equal(canvas, before)
    win._paint_hover(10.0, 10.0)
    win._refresh_retouch_panel()
    win._fit_all()
    win._toggle_views()
    win._end_task()

    count = len(win.outputs)
    win._add_output("prázdný", np.zeros((0, 5, 3), np.float32), 16)
    assert len(win.outputs) == count, "prázdný výstup se nemá přidat"

    win._preview_token = 0
    win._load_preview("neexistuje.tif")
    assert win._preview_token == 1 and len(win._previews) == 1

    win.worker = types.SimpleNamespace(cancel=CancelToken())
    event = _FakeEvent()
    win.closeEvent(event)
    assert event.ignored and win.worker.cancel.is_set, "okno se nesmí zavřít za běhu výpočtu"
    win.worker = None
    win.closeEvent(_FakeEvent())

    # ----- verze 0.2: tón, posun dlaždic, profil, retuše z projektu, live capture -----
    from microstack.gui.main_window import MosaicInfo
    from microstack.gui.tile_pyramid import Tone

    win.tone_panel.tone = lambda: Tone()          # ve stubu vrací widgety jen atrapy
    win._tone_changed(Tone(0.1, 0.9, 1.2, 0.2))
    win._apply_tone()
    win._tone_auto()
    win._show_output()

    tiles = [rng.random((60, 80, 3)).astype(np.float32) for _ in range(2)]
    base = np.array([[0.0, 0.0], [60.0, 0.0]])
    from microstack.grid import compose_grid
    img, ipos = compose_grid(tiles, base, out_dtype="uint16")
    win._add_output("mozaika", img, 16, mosaic=MosaicInfo(tiles, base, ipos, 16, "softmax"))
    mout = win.outputs[-1]
    win._selected_output = lambda: mout
    win._refresh_ext_panels()
    win._nudge_pick(100.0, 20.0)
    assert win._nudge_tile == 1
    win._nudge(1, 0)
    win._nudge(0, 2)
    assert win.tile_offsets[1] == (1.0, 2.0)
    win._nudge_reset_tile()
    assert 1 not in win.tile_offsets
    win._nudge_reset_all()

    depth = np.linspace(0, 1, 60 * 80, dtype=np.float32).reshape(60, 80)
    mout.depth, mout.n_frames = depth, 11
    win.depth_panel.z_step_um = lambda: 2.0
    win.textscale.current_profile = lambda: None
    win._measure_pick(5.0, 5.0)
    win._measure_pick(70.0, 50.0)
    assert len(win._measure) == 2
    win._measure_toggled(True)
    assert mout.get_pyramid("hillshade", {"azimuth": 315.0, "altitude": 45.0,
                                          "z_scale": 50.0}).size == (80, 60)

    # retuše uložené v projektu se po vykreslení přehrají
    win._pending_retouches = {"R": [{"brush": {"size": 20.0, "hardness": 1.0, "tolerance": 1.0,
                                               "brightness": 0.0},
                                     "source": {"tile": "A", "frame": 0, "output": None},
                                     "points": [[30.0, 30.0], [40.0, 30.0]]}]}
    win._add_output("R", rng.random((100, 120, 3)).astype(np.float32), 16, tile="A",
                    context=context, n_frames=1)
    assert not win._pending_retouches
    assert win.outputs[-1].session.strokes, "retuše se nepřehrála"

    # live capture
    import tempfile

    from microstack.monitor import FolderMonitor, LiveCapture
    with tempfile.TemporaryDirectory() as tmp:
        win.monitor, win.live = FolderMonitor(tmp), LiveCapture(idle_seconds=0.01, min_new_frames=1)
        win.live.new_tile()
        win._live_poll()
        win.live_next_tile()
        win.live_preview_now()
        win.stop_live()
        assert win.monitor is None

    dialogs.PreferencesDialog(win.settings, win.store, win)
    dialogs.BatchDialog(win.settings.apply_to(StackConfig()), None, win)
    print("stub smoke OK; výstupů:", len(win.outputs))
    return 0


if __name__ == "__main__":
    sys.exit(main())
