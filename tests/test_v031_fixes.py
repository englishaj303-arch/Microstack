"""Testy oprav verze 0.3.1: bezpečnost projektu, tahy štětce, Auto-Grid, soubory."""
import faulthandler
import json
import os
import tempfile
import time
import zipfile
from pathlib import Path

import numpy as np
import pytest
import tifffile
from helpers import texture

from microstack.autogrid import AutoGridError, detect_grid
from microstack.files import load_image, save_image
from microstack.grid import MAX_OFFSET_PX, GridSpec, apply_offsets, check_offsets
from microstack.gui.app import _install_crash_handlers
from microstack.gui.tile_pyramid import Tone, apply_tone
from microstack.pipeline import StackConfig
from microstack.project import ProjectError, config_from_project, load_project_file
from microstack.retouch import RetouchSession, replay_strokes, strokes_from_json
from microstack.userdir import backup_corrupt, log_path


def _project(cfg=None, grid=None, offsets=None, strokes=None):
    d = Path(tempfile.mkdtemp())
    save_image(d / "a.tif", texture(30, 30), 16)
    data = {"schema": 1, "tiles": [{"name": "T", "frames": [{"path": "a.tif"}]}],
            "config": cfg or {}, "grid": grid, "tile_offsets": offsets,
            "retouches": strokes or []}
    path = d / "x.mstack"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("project.json", json.dumps(data))
    return path


def _stroke(points, size=1):
    return {"brush": {"size": size, "hardness": 0.5, "tolerance": 1, "brightness": 0},
            "source": {"tile": None, "frame": 0, "output": "x"}, "points": points}


# ---------- tahy štětce ----------
def test_distant_stroke_points_are_bounded(monkeypatch):
    calls = []
    original = RetouchSession.stamp

    def counting(self, *args, **kwargs):
        calls.append(1)
        return original(self, *args, **kwargs)

    monkeypatch.setattr(RetouchSession, "stamp", counting)
    canvas, src = np.zeros((100, 100, 3), np.float32), np.ones((100, 100, 3), np.float32)
    strokes = strokes_from_json([_stroke([[0, 0], [900_000, 0]])])
    start = time.time()
    applied, skipped, _ = replay_strokes(RetouchSession(canvas), strokes, lambda _l: src)
    assert (applied, skipped) == (1, 0)
    assert len(calls) < 1000, f"{len(calls)} razítek; před opravou téměř milion"
    assert time.time() - start < 2.0


def test_stroke_clipping_keeps_stamp_positions_identical():
    """Ořez úsečky nesmí změnit výsledek tahu, který leží celý na plátně."""
    rng = np.random.default_rng(0)
    base, src = rng.random((80, 120, 3)).astype(np.float32), rng.random((80, 120, 3)).astype(
        np.float32)
    a, b = base.copy(), base.copy()
    st = strokes_from_json([_stroke([[5, 5], [100, 60], [20, 70]], size=15)])
    replay_strokes(RetouchSession(a), st, lambda _l: src)
    s = RetouchSession(b)
    s.begin_stroke()
    from microstack.retouch import Brush, SourceRef
    for x, y in ([5, 5], [100, 60], [20, 70]):
        s.stroke_to(x, y, Brush(size=15, hardness=0.5), SourceRef(image=src, output="x"))
    s.end_stroke()
    assert np.array_equal(a, b)
    assert not np.array_equal(a, base)


def test_strokes_validation_limits():
    with pytest.raises(ValueError):
        strokes_from_json([_stroke([[0, 0], [2e7, 0]])])              # souřadnice mimo rozsah
    with pytest.raises(ValueError):
        strokes_from_json([_stroke([[0, 0]], size=10**9)])            # obří štětec
    many = [_stroke([[1, 1]] * 50_000) for _ in range(11)]            # 550 000 bodů celkem
    with pytest.raises(ValueError):
        strokes_from_json(many)


# ---------- projekt ----------
def test_project_ignores_machine_specific_settings():
    proj, _ = load_project_file(_project(cfg={"cache_dir": "/cizi/slozka", "memory_limit_mb": 1,
                                              "strip_rows": 3, "radius": 5}))
    cfg = config_from_project(proj)[0]
    assert cfg.cache_dir is None and cfg.memory_limit_mb != 1 and cfg.radius == 5


@pytest.mark.parametrize("path", ["\\\\evil\\share\\x.png", "//evil/share/x.png",
                                  "\\\\?\\C:\\x.png"])
def test_project_rejects_network_flatfield_path(path):
    proj, _ = load_project_file(_project(cfg={"flatfield": "reference", "flatfield_path": path}))
    with pytest.raises(ProjectError):
        config_from_project(proj)


def test_project_rejects_huge_grid_and_offsets():
    proj, _ = load_project_file(_project(grid={"rows": 10**6, "cols": 10**6}))
    with pytest.raises(ProjectError):
        config_from_project(proj)
    with pytest.raises(ProjectError):
        load_project_file(_project(offsets={"0": [1e6, 0]}))


def test_project_rejects_too_many_archive_entries():
    d = Path(tempfile.mkdtemp())
    path = d / "many.mstack"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("project.json", json.dumps({"schema": 1, "tiles": []}))
        for i in range(600):
            zf.writestr(f"masks/{i}.png", b"x")
    with pytest.raises(ProjectError):
        load_project_file(path)


def test_gridspec_limits_and_types():
    with pytest.raises(ValueError):
        GridSpec(1000, 1000)
    with pytest.raises(ValueError):
        GridSpec(2.5, 2)
    with pytest.raises(ValueError):
        GridSpec(True, 2)
    assert GridSpec(3.0, 2).rows == 3
    with pytest.raises(ValueError):
        StackConfig(radius=10**6)


def test_offsets_limits():
    check_offsets({0: (MAX_OFFSET_PX, -MAX_OFFSET_PX)}, 1)
    with pytest.raises(ValueError):
        check_offsets({0: (MAX_OFFSET_PX + 1, 0)}, 1)
    with pytest.raises(ValueError):
        apply_offsets(np.zeros((2, 2)), {0: (float("inf"), 0)})


# ---------- Auto-Grid ----------
def test_autogrid_rejects_unrelated_tiles():
    unrelated = [texture(220, 300, seed=s) for s in range(1, 9)]
    with pytest.raises(AutoGridError):
        detect_grid(unrelated)


# ---------- soubory a tón ----------
def test_cmyk_tiff_is_rejected_but_rgba_is_read():
    d = Path(tempfile.mkdtemp())
    tifffile.imwrite(d / "cmyk.tif", np.zeros((20, 30, 4), np.uint8), photometric="separated")
    with pytest.raises(ValueError, match="CMYK"):
        load_image(d / "cmyk.tif")
    tifffile.imwrite(d / "rgba.tif", np.zeros((20, 30, 4), np.uint8), photometric="rgb",
                     extrasamples=["unassalpha"])
    assert load_image(d / "rgba.tif")[0].shape == (20, 30, 3)


def test_apply_tone_handles_nan_without_warning():
    img = np.random.default_rng(0).random((20, 20, 3)).astype(np.float32)
    img[2, 2] = np.nan
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert apply_tone(img, Tone(0.1, 0.9, 1.2, 0.3)).dtype == np.uint8


# ---------- uživatelská složka ----------
def test_backup_corrupt_keeps_broken_file():
    d = Path(tempfile.mkdtemp())
    f = d / "settings.json"
    f.write_text("{rozbité")
    saved = backup_corrupt(f)
    assert saved == d / "settings.json.bad" and not f.exists()
    assert saved.read_text() == "{rozbité"
    assert backup_corrupt(d / "neexistuje.json") is None


def test_crash_handler_creates_log_folder_on_fresh_install():
    base = Path(tempfile.mkdtemp()) / "nova" / "slozka"
    old = os.environ.get("MICROSTACK_CONFIG_DIR")
    os.environ["MICROSTACK_CONFIG_DIR"] = str(base)
    old_hook = __import__("sys").excepthook
    try:
        _install_crash_handlers()
        assert log_path().parent.is_dir() and faulthandler.is_enabled()
    finally:
        faulthandler.disable()
        __import__("sys").excepthook = old_hook
        if old is None:
            os.environ.pop("MICROSTACK_CONFIG_DIR", None)
        else:
            os.environ["MICROSTACK_CONFIG_DIR"] = old


def test_start_bat_does_not_close_users_terminal():
    text = (Path(__file__).resolve().parent.parent / "start.bat").read_bytes().decode("ascii")
    assert "\r\nexit\r\n" not in text and "exit /b 0" in text
