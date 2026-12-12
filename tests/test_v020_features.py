"""Testy funkcí verze 0.2: tón, Auto-Grid, multi-band, posun dlaždic, profil/hillshade,
záznam a přehrání retuší, sledování složky."""
import tempfile
from pathlib import Path

import cv2
import numpy as np
from helpers import make_stack, texture

import microstack
from microstack.autogrid import AutoGridError, detect_grid
from microstack.cli import build_parser
from microstack.depth import height_map, hillshade, line_profile
from microstack.files import save_image
from microstack.grid import GridSpec, apply_offsets, compose_grid, stitch_grid
from microstack.gui.tile_pyramid import (
    ImagePyramid,
    Tone,
    apply_tone,
    auto_levels,
    histogram,
    tone_map_to_8bit,
)
from microstack.monitor import FolderMonitor, LiveCapture
from microstack.pipeline import StackConfig, groups_from_folders, run_project
from microstack.project import (
    ProjectError,
    load_project_file,
    project_from_run,
    project_from_state,
    save_project_file,
)
from microstack.retouch import Brush, RetouchSession, SourceRef, replay_strokes, strokes_from_json


def _raises(exc, fn):
    try:
        fn()
    except exc:
        return
    raise AssertionError(f"očekáno {exc.__name__}")


def _scene():
    big = texture(1100, 1300, seed=11)
    return cv2.resize(texture(110, 130, seed=3), (1300, 1100)) * 0.4 + big * 0.6


def _grid_tiles(spec, skip=()):
    scene, (h, w) = _scene(), (220, 300)
    tiles, cells = [], []
    for i in range(spec.rows * spec.cols):
        r, c = spec.cell(i)
        if (r, c) in skip:
            continue
        y, x = int(r * h * 0.75), int(c * w * 0.75)
        tiles.append(scene[y:y + h, x:x + w].copy())
        cells.append((r, c))
    return tiles, cells


def _same_layout(spec, expected):
    got = [spec.cell(i) for i in range(len(expected))]
    off = (expected[0][0] - got[0][0], expected[0][1] - got[0][1])
    return all((g[0] + off[0], g[1] + off[1]) == e for g, e in zip(got, expected, strict=True))


def test_version():
    assert tuple(int(x) for x in microstack.__version__.split(".")) >= (0, 2, 0)


# ---------- tón ----------
def test_tone_validation_and_identity():
    _raises(ValueError, lambda: Tone(0.6, 0.5))
    _raises(ValueError, lambda: Tone(gamma=0))
    _raises(ValueError, lambda: Tone(contrast=2))
    img = (np.random.default_rng(0).random((20, 30, 3)) * 65535).astype(np.uint16)
    assert Tone().is_identity
    assert np.array_equal(apply_tone(img, Tone()), tone_map_to_8bit(img))


def test_tone_levels_stretch_and_do_not_touch_data():
    img = (np.linspace(0.2, 0.4, 100)[None, :, None].repeat(10, 0).repeat(3, 2)
           * 65535).astype(np.uint16)
    before = img.copy()
    out = apply_tone(img, Tone(black=0.2, white=0.4))
    assert out.min() <= 1 and out.max() >= 254
    assert np.array_equal(img, before)
    black, white = auto_levels(img)
    assert 0.18 < black < 0.22 and 0.38 < white < 0.42
    assert histogram(img).sum() == img.shape[0] * img.shape[1]


def test_pyramid_set_tone_changes_levels_only():
    src = (np.random.default_rng(1).random((600, 800, 3)) * 20000).astype(np.uint16)
    pyr = ImagePyramid(src)
    first = pyr.levels[1].copy()
    pyr.set_tone(Tone(0.0, 0.3, 1.0, 0.0))
    assert pyr.levels[1].mean() > first.mean()
    assert pyr.region(0, 0, 50, 50, 1.0)[0].shape[:2] == (50, 50)


# ---------- Auto-Grid ----------
def test_autogrid_detects_snake_raster_and_incomplete():
    for rows, cols, order in ((3, 4, "snake"), (4, 3, "raster")):
        tiles, cells = _grid_tiles(GridSpec(rows, cols, 0.25, 0.25, order))
        res = detect_grid(tiles)
        assert (res.spec.rows, res.spec.cols, res.spec.order) == (rows, cols, order)
        assert abs(res.spec.overlap_cols - 0.25) < 0.06 and res.confidence > 0.5
    tiles, cells = _grid_tiles(GridSpec(3, 3, 0.25, 0.25, "raster"), skip=((0, 0), (2, 2)))
    res = detect_grid(tiles)
    assert not res.complete and res.spec.cells is not None and _same_layout(res.spec, cells)
    assert res.spec.count == 7


def test_autogrid_errors():
    _raises(AutoGridError, lambda: detect_grid([texture(60, 60)]))
    flat = [np.full((80, 80, 3), 0.5, np.float32)] * 3
    _raises(AutoGridError, lambda: detect_grid(flat))


def test_gridspec_cells_validation_and_stitch_incomplete():
    _raises(ValueError, lambda: GridSpec(2, 2, cells=((0, 0), (0, 0))))
    _raises(ValueError, lambda: GridSpec(2, 2, cells=((0, 0), (5, 0))))
    spec_full = GridSpec(3, 3, 0.25, 0.25, "raster")
    tiles, cells = _grid_tiles(spec_full, skip=((0, 0), (2, 2)))
    spec = GridSpec(3, 3, 0.25, 0.25, cells=tuple(cells))
    res = stitch_grid(tiles, spec, out_dtype="float32")
    assert res.mosaic.shape[0] > 220 and len(res.positions) == 7
    _raises(ValueError, lambda: stitch_grid(tiles[:5], spec))


def test_run_project_with_auto_grid_and_multiband():
    big = texture(520, 640, seed=12)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for i, (x, y) in enumerate([(0, 0), (260, 0)], 1):
            for k, f in enumerate(make_stack(big[y:y + 300, x:x + 380], n=5, depths=(1, 3))):
                save_image(root / f"Tile {i}" / f"{k}.tif", f, 16)
        groups = groups_from_folders(root)
        cfg = StackConfig(method="C", blend="multiband")
        res = run_project(groups, cfg, workers=1,
                          grid=GridSpec(1, 1, 0.2, 0.3, "raster", auto=True))
        assert not res.errors, res.errors
        assert res.grid is not None and (res.grid.rows, res.grid.cols) == (1, 2)
        assert res.mosaic.shape[1] > 380
        proj = project_from_run(groups, cfg, GridSpec(1, 1, auto=True), res)
        assert proj.grid["cols"] == 2 and not proj.grid["auto"]
    _raises(ValueError, lambda: StackConfig(blend="x"))


# ---------- multi-band ----------
def test_multiband_matches_scene_and_is_strip_independent():
    scene = texture(300, 500, seed=7)
    a, b = scene[:, :300].copy(), scene[:, 200:].copy()
    pos = np.array([[0.0, 0.0], [200.0, 0.0]])
    m1, _ = compose_grid([a, b], pos, 0.3, exposure=False, blend="multiband", strip=1000)
    m2, _ = compose_grid([a, b], pos, 0.3, exposure=False, blend="multiband", strip=64)
    assert np.isfinite(m1).all() and np.abs(m1 - m2).max() < 1e-3
    assert np.abs(m1 - scene).mean() < 1e-3
    _raises(ValueError, lambda: compose_grid([a, b], pos, blend="zzz"))


def test_multiband_blends_background_brightness_smoothly():
    base = np.full((200, 400, 3), 0.5, np.float32)
    a, b = base[:, :250].copy(), base[:, 150:].copy() * 0.8
    pos = np.array([[0.0, 0.0], [150.0, 0.0]])
    soft, _ = compose_grid([a, b], pos, 0.5, exposure=False, blend="softmax")
    multi, _ = compose_grid([a, b], pos, 0.5, exposure=False, blend="multiband")
    step_soft = np.abs(np.diff(soft[100, :, 0])).max()
    step_multi = np.abs(np.diff(multi[100, :, 0])).max()
    assert step_multi <= step_soft + 1e-6


# ---------- ruční posun ----------
def test_apply_offsets_and_manual_nudge_moves_tile():
    pos = np.array([[0.0, 0.0], [100.0, 0.0]])
    out = apply_offsets(pos, {1: (2.0, -1.0)})
    assert out[1].tolist() == [102.0, -1.0] and pos[1].tolist() == [100.0, 0.0]
    _raises(ValueError, lambda: apply_offsets(pos, {5: (1, 1)}))
    _raises(ValueError, lambda: apply_offsets(pos, {0: (float("nan"), 0)}))
    t = [texture(80, 120, seed=1), texture(80, 120, seed=2)]
    m0, _ = compose_grid(t, pos, exposure=False)
    m1, _ = compose_grid(t, out, exposure=False)
    assert m1.shape != m0.shape or not np.array_equal(m0, m1)


# ---------- profil a hillshade ----------
def test_line_profile_units_and_errors():
    yy, xx = np.mgrid[0:200, 0:300].astype(np.float32)
    cone = np.clip(1 - np.hypot(xx - 150, yy - 100) / 80, 0, 1)
    p = line_profile(cone, (10, 100), (290, 100), n_frames=11, z_step_um=2.0, um_per_px=0.5)
    assert p.unit_xy == "µm" and p.unit_z == "µm"
    assert abs(p.distance[-1] - 140.0) < 1e-6 and abs(p.relief - 20.0) < 0.1
    q = line_profile(cone, (10, 100), (290, 100))
    assert q.unit_xy == "px" and q.unit_z == "rel." and abs(q.relief - 1.0) < 0.01
    _raises(ValueError, lambda: line_profile(cone, (0, 0), (500, 0)))
    _raises(ValueError, lambda: line_profile(cone, (5, 5), (5.2, 5)))
    _raises(ValueError, lambda: line_profile(cone, (0, 0), (50, 0), n_frames=1, z_step_um=1.0))
    assert abs(float(height_map(cone, 11, 2.0).max()) - 20.0) < 0.01


def test_hillshade_lights_slopes_toward_the_light():
    yy, xx = np.mgrid[0:200, 0:300].astype(np.float32)
    cone = np.clip(1 - np.hypot(xx - 150, yy - 100) / 80, 0, 1) * 20
    hs = hillshade(cone, azimuth=270.0, altitude=45.0)     # světlo ze západu
    assert hs.dtype == np.uint8 and hs[100, 120] > hs[100, 180]
    _raises(ValueError, lambda: hillshade(cone, altitude=120))


# ---------- retuše: záznam, přehrání, projekt ----------
def _canvas_and_source():
    rng = np.random.default_rng(3)
    return rng.random((80, 100, 3)).astype(np.float32), rng.random((80, 100, 3)).astype(np.float32)


def test_stroke_recording_undo_redo_and_replay_is_exact():
    canvas, source = _canvas_and_source()
    original = canvas.copy()
    session = RetouchSession(canvas)
    brush = Brush(size=20, hardness=0.7)
    ref = SourceRef(image=source, output="jiný")
    for pts in ([(20, 20), (45.5, 25.123)], [(60, 50), (70, 40)]):
        session.begin_stroke()
        for x, y in pts:
            session.stroke_to(x, y, brush, ref)
        session.end_stroke()
    assert len(session.strokes) == 2 and session.strokes[0]["source"]["output"] == "jiný"
    session.undo()
    assert len(session.strokes) == 1
    session.redo()
    assert len(session.strokes) == 2
    done = canvas.copy()

    fresh = original.copy()
    replayed = RetouchSession(fresh)
    strokes = strokes_from_json(session.strokes)
    applied, skipped, rect = replay_strokes(replayed, strokes, lambda label: source)
    assert (applied, skipped) == (2, 0) and rect is not None
    assert np.array_equal(fresh, done)
    # chybějící zdroj = přeskočeno, plátno beze změny
    blank = original.copy()
    a, s, _ = replay_strokes(RetouchSession(blank), strokes, lambda label: None)
    assert (a, s) == (0, 2) and np.array_equal(blank, original)


def test_strokes_validation_rejects_garbage():
    good = {"brush": {"size": 10, "hardness": 0.5, "tolerance": 1, "brightness": 0},
            "source": {"tile": None, "frame": 0, "output": None}, "points": [[1, 2]]}
    assert strokes_from_json([good])
    for bad in ("x", [{"brush": {}, "points": [[1, 2]]}],
                [dict(good, points=[[1, float("nan")]])],
                [dict(good, points=[])],
                [dict(good, brush=dict(good["brush"], size=0))],
                [dict(good, source={"frame": -1})]):
        _raises(ValueError, lambda bad=bad: strokes_from_json(bad))


def test_project_roundtrip_keeps_strokes_and_offsets():
    canvas, source = _canvas_and_source()
    session = RetouchSession(canvas)
    session.begin_stroke()
    session.stroke_to(30, 30, Brush(size=16), SourceRef(image=source, output="B"))
    session.stroke_to(40, 35, Brush(size=16), SourceRef(image=source, output="B"))
    session.end_stroke()
    with tempfile.TemporaryDirectory() as tmp:
        img = Path(tmp) / "a.tif"
        save_image(img, texture(20, 20), 16)
        proj = project_from_state({"T": [img]}, {}, StackConfig(), None,
                                  retouches={"C 8 4": session.strokes},
                                  tile_offsets={1: (2.0, -3.0)})
        path = Path(tmp) / "p.mstack"
        save_project_file(proj, path)
        loaded, _ = load_project_file(path)
        assert loaded.retouches[0].output == "C 8 4"
        assert loaded.retouches[0].strokes == strokes_from_json(session.strokes)
        assert loaded.tile_offsets == {"1": [2.0, -3.0]}
        # starší projekt bez nových polí se načte
        proj.retouches, proj.tile_offsets = [], None
        save_project_file(proj, path)
        assert load_project_file(path)[0].retouches == []


def test_project_rejects_bad_strokes():
    import json
    import zipfile
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "bad.mstack"
        data = {"schema": 1, "tiles": [], "retouches": [{"output": "x", "strokes": [{"a": 1}]}]}
        with zipfile.ZipFile(path, "w") as zf:
            zf.writestr("project.json", json.dumps(data))
        _raises(ProjectError, lambda: load_project_file(path))


# ---------- sledování složky ----------
def test_folder_monitor_waits_until_file_is_complete():
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        (folder / "old.png").write_bytes(b"x" * 10)
        mon = FolderMonitor(folder)                       # existující snímky se ignorují
        assert mon.poll() == []
        f = folder / "img_2.png"
        f.write_bytes(b"a" * 5)
        assert mon.poll() == []                           # poprvé jen zaznamenána velikost
        f.write_bytes(b"a" * 9)                           # kamera ještě zapisuje
        assert mon.poll() == []
        assert mon.poll() == [f]                          # velikost se ustálila
        assert mon.poll() == []
        (folder / "notes.txt").write_text("ne")
        assert mon.poll() == []
    _raises(ValueError, lambda: FolderMonitor("/neexistuje/vubec"))


def test_live_capture_tiles_and_idle_preview():
    now = [0.0]
    live = LiveCapture(idle_seconds=4.0, min_new_frames=3, clock=lambda: now[0])
    assert not live.preview_due()
    live.add([Path(f"{i}.tif") for i in range(4)])
    assert live.current == "Tile_1" and not live.preview_due()     # kamera ještě snímá
    now[0] = 5.0
    assert live.preview_due()
    live.mark_previewed()
    assert not live.preview_due()
    assert live.new_tile() == "Tile_2" and list(live.current_group()) == ["Tile_2"]
    live.add([Path("a.tif")])
    now[0] = 20.0
    assert not live.preview_due()                                  # málo nových snímků
    _raises(ValueError, lambda: LiveCapture(idle_seconds=0))


# ---------- CLI ----------
def test_cli_grid_auto_and_blend():
    ap = build_parser()
    a = ap.parse_args(["x", "--grid", "auto", "--blend", "multiband"])
    assert a.grid == (0, 0) and a.blend == "multiband"
    assert ap.parse_args(["x", "--grid", "3x4"]).grid == (3, 4)
