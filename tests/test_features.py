"""Testy: pruhové zpracování, retuš, předvolby, stav projektu, aktualizace pyramidy."""
import contextlib
import tempfile
from datetime import datetime
from pathlib import Path

import numpy as np
import tifffile
from helpers import make_stack, texture

from microstack.align import StoreSource, align_stream
from microstack.files import save_image
from microstack.grid import GridSpec
from microstack.gui.tile_pyramid import ImagePyramid
from microstack.pipeline import StackConfig, groups_from_folders, run_project
from microstack.project import (
    config_from_project,
    load_project_file,
    project_from_state,
    save_project_file,
)
from microstack.retouch import (
    Brush,
    RetouchContext,
    RetouchSession,
    SourceRef,
    TileGeometry,
    brush_alpha,
    context_from_result,
    depth_to_rgb,
    source_map_to_rgb,
)
from microstack.settings import Settings, SettingsError, expand_template, sanitize_filename
from microstack.stacking import focus_stack_source
from microstack.stream import FrameStore
from microstack.strips import auto_strip_rows, focus_stack_strips, halo_for


@contextlib.contextmanager
def raises(exc):
    try:
        yield
    except exc:
        return
    raise AssertionError(f"očekáno {exc.__name__}")


def test_strips_match_full_processing():
    frames = make_stack(texture(1100, 320, seed=4), n=5, depths=(1, 3))
    for in_memory in (True, False):
        with FrameStore(5, in_memory=in_memory) as store:
            warps = align_stream(lambda i: frames[i], 5, store)
            src = StoreSource(store, warps, frames[0].shape[:2])
            f, m = src.get(0)
            fr, mr = src.get_rows(0, 200, 500)
            assert np.array_equal(f[200:500], fr) and np.array_equal(m[200:500], mr)
            for method in "ABC":
                full = focus_stack_source(src, method)
                strips = focus_stack_strips(src, method, 300)
                assert float(np.abs(full.image - strips.image).max()) < 1e-3, method
                assert float((full.source_map == strips.source_map).mean()) > 0.999
                if method == "B":
                    assert float(np.abs(full.depth - strips.depth).max()) < 1e-3
    assert auto_strip_rows((1000, 1000), 4000) is None
    assert auto_strip_rows((10000, 10000), 2000) == 1666
    assert halo_for("A", {}, 0) > 30 and halo_for("C", {}, 5) == 328


def test_pipeline_with_strips_and_gains():
    frames = make_stack(texture(700, 300, seed=8), n=5, depths=(1, 3))
    with tempfile.TemporaryDirectory() as tmp:
        for k, f in enumerate(frames):
            save_image(Path(tmp) / "T" / f"{k}.tif", f, 16)
        groups = groups_from_folders(tmp)
        plain = run_project(groups, StackConfig(method="A", strip_rows=0), workers=1)
        cut = run_project(groups, StackConfig(method="A", strip_rows=64), workers=1)
        assert not plain.errors and not cut.errors
        assert float(np.abs(plain.tiles["T"] - cut.tiles["T"]).max()) < 1e-3
        gains = plain.frame_gains["T"]
        assert gains.shape == (5,) and abs(float(gains[2]) - 1) < 1e-6
        with raises(ValueError):
            StackConfig(strip_rows=10)


def test_settings_roundtrip_validation_and_template():
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "cfg" / "settings.json"
        assert Settings.load(path).dpi == 300                      # chybějící soubor = výchozí
        Settings(dpi=600, max_shift_pct=3.0, strip_rows=128).save(path)
        loaded = Settings.load(path)
        assert loaded.dpi == 600 and loaded.strip_rows == 128
        cfg = loaded.apply_to(StackConfig())
        assert abs(cfg.max_shift - 0.03) < 1e-9 and cfg.strip_rows == 128
        path.write_text('{"dpi": 5}', encoding="utf-8")
        with raises(SettingsError):
            Settings.load(path)
        path.write_text("{ rozbité", encoding="utf-8")
        with raises(SettingsError):
            Settings.load(path)
        path.write_text('{"dpi": 150, "neznamy": 1}', encoding="utf-8")
        assert Settings.load(path).dpi == 150
    now = datetime(2026, 12, 5, 14, 30, 7)
    assert expand_template("[DATE] [TIME] ([PARAMS])", {"params": "C 8 4"}, now) == \
        "2026-12-05 14-30-07 (C 8 4)"
    assert expand_template("x[NEZNAMA]y ()", {}, now) == "xy"
    assert sanitize_filename('a<b>:c/d\\e|f?g*') == "abcdefg"
    assert sanitize_filename("..") == "output"


def test_tiff_dpi_written():
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "a.tif"
        save_image(path, np.zeros((8, 8, 3), np.float32), 16, dpi=600)
        with tifffile.TiffFile(path) as tf:
            assert tf.pages[0].tags["XResolution"].value == (600, 1)


def test_project_from_state_and_restore():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        frames = make_stack(texture(200, 260, seed=3), n=5, depths=(1, 3))
        for t in range(2):
            for k, f in enumerate(frames):
                save_image(root / "d" / f"T{t}" / f"{k}.tif", f, 16)
        groups = groups_from_folders(root / "d")
        first = str(groups["T0"][0])
        enabled = {first: False}
        used = {n: [p for p in fs if str(p) != first] for n, fs in groups.items()}
        cfg = StackConfig(method="B", radius=5, smoothing=7)
        res = run_project(used, cfg, workers=1, stitch=False)
        grid = GridSpec(1, 2, 0.2, 0.2, "raster")
        proj = project_from_state(groups, enabled, cfg, grid, used, res, 0.5, "10x")
        path = root / "p.mstack"
        save_project_file(proj, path, {"mask1": np.zeros((4, 4), np.uint8)})
        loaded, masks = load_project_file(path)
        frames0 = loaded.tiles[0].frames
        assert len(frames0) == 5 and not frames0[0].enabled and frames0[0].warp is None
        assert frames0[1].enabled and frames0[1].warp is not None
        cfg2, grid2 = config_from_project(loaded)
        assert cfg2.method == "B" and cfg2.radius == 5 and grid2.cols == 2 and "mask1" in masks


def test_pyramid_update_region():
    img = np.zeros((600, 800, 3), np.uint16)
    pyr = ImagePyramid(img, min_side=150)
    img[100:260, 200:420] = 65535
    pyr.update_region(200, 100, 420, 260)
    for k in range(1, len(pyr.levels)):
        f = 2 ** k
        cx, cy = 300 // f, 180 // f
        assert pyr.levels[k][cy, cx, 0] == 255
        assert pyr.levels[k][5 // f, 5 // f, 0] == 0


def test_brush_alpha_and_color_maps():
    a = brush_alpha(Brush(size=20, hardness=0.5), (30, 30), (15, 15))
    assert a[15, 15] == 1.0 and a[15, 12] == 1.0 and a[0, 0] == 0.0
    assert abs(float(a[15, 22]) - 0.6) < 1e-6 and a[15, 5] == 0.0   # r=7 -> 0,6; r=10 -> okraj
    hard = brush_alpha(Brush(size=20, hardness=1.0), (30, 30), (15, 15))
    assert set(np.unique(hard)) <= {0.0, 1.0}
    for bad in ({"size": 0}, {"hardness": 2}, {"tolerance": 0}, {"brightness": 3}):
        with raises(ValueError):
            Brush(**bad)
    sm = np.arange(12, dtype=np.uint16).reshape(3, 4) % 5
    assert source_map_to_rgb(sm, 5).shape == (3, 4, 3)
    assert depth_to_rgb(np.linspace(0, 1, 12, dtype=np.float32).reshape(3, 4)).max() == 255


def test_retouch_patch_matches_aligned_frame():
    frames = make_stack(texture(260, 340, seed=6), n=5, depths=(1, 3))
    gains = [1.0] * 5
    with FrameStore(5) as store:
        warps = align_stream(lambda i: frames[i], 5, store, gains_out=gains)
        aligned = [store.get(i) for i in range(5)]
    geo = TileGeometry("T", 0, 0, 260, 340, [Path(str(i)) for i in range(5)],
                       np.stack(warps), np.asarray(gains, np.float32))
    ctx = RetouchContext({"T": geo}, lambda p: frames[int(p.name)])
    assert ctx.frame_names("T") == ["0", "1", "2", "3", "4"] and ctx.tile_at(10, 10) == "T"
    assert ctx.tile_at(500, 10) is None
    for k in (0, 4):
        patch, valid = ctx.patch("T", k, 60, 70, 200, 190)
        ref = aligned[k][70:190, 60:200]
        inside = valid > 0
        assert inside.mean() > 0.9
        assert float(np.abs(patch - ref)[inside].max()) < 0.02, k


def test_retouch_session_stamp_undo_redo_mosaic():
    rng = np.random.default_rng(0)
    a = rng.random((100, 120, 3)).astype(np.float32)
    b = rng.random((100, 120, 3)).astype(np.float32)
    ident = np.stack([np.eye(2, 3)]).astype(np.float32)
    ones = np.ones(1, np.float32)
    ctx = RetouchContext({
        "A": TileGeometry("A", 0, 0, 100, 120, [Path("a")], ident, ones),
        "B": TileGeometry("B", 80, 0, 100, 120, [Path("b")], ident, ones)},
        lambda p: {"a": a, "b": b}[p.name])
    assert ctx.tile_at(10, 50) == "A" and ctx.tile_at(190, 50) == "B"
    assert ctx.tile_at(85, 50) == "A" and ctx.tile_at(115, 50) == "B"       # překryv: dál od okraje
    for dtype in (np.float32, np.uint16):
        canvas = rng.random((100, 200, 3)).astype(np.float32)             # jiný obsah než zdroje
        canvas = canvas if dtype == np.float32 else (canvas * 65535 + 0.5).astype(np.uint16)
        session = RetouchSession(canvas, ctx)
        before = canvas.copy()
        brush = Brush(size=30, hardness=1.0)
        session.begin_stroke()
        rect = session.stroke_to(150, 50, brush, SourceRef())          # dlaždice B pod štětcem
        rect2 = session.stroke_to(170, 50, brush, SourceRef())
        session.end_stroke()
        assert rect is not None and rect2 is not None
        changed = np.any(canvas != before, axis=2)
        assert changed[50, 150] and changed[50, 160] and not changed[50, 20]
        got = canvas[50, 160].astype(np.float32) / (65535 if dtype == np.uint16 else 1)
        assert float(np.abs(got - b[50, 160 - 80]).max()) < 1e-3          # přesně zdroj B
        after = canvas.copy()
        mask_after = session.mask.copy()
        assert mask_after.max() == 255
        session.undo()
        assert np.array_equal(canvas, before) and session.mask.max() == 0
        session.redo()
        assert np.array_equal(canvas, after) and np.array_equal(session.mask, mask_after)
        assert session.can_undo and not session.can_redo
    # tolerance barvy a jas
    canvas = np.full((60, 60, 3), 0.5, np.float32)
    other = np.full((60, 60, 3), 0.9, np.float32)
    session = RetouchSession(canvas)
    session.stamp(30, 30, Brush(size=20, hardness=1.0, tolerance=0.2), SourceRef(image=other))
    assert float(canvas[30, 30, 0]) == 0.5                              # rozdíl 0,4 > tolerance
    session.stamp(30, 30, Brush(size=20, hardness=1.0, tolerance=1.0, brightness=-0.5),
                  SourceRef(image=other))
    assert abs(float(canvas[30, 30, 0]) - 0.45) < 1e-6
    with raises(ValueError):
        session.stamp(5, 5, Brush(), SourceRef(image=np.zeros((10, 10, 3), np.float32)))
    with raises(ValueError):
        session.stamp(5, 5, Brush(), SourceRef())                      # bez kontextu
    with raises(ValueError):
        RetouchSession(np.zeros((4, 4), np.float32))


def test_context_from_result_for_tile_and_grid():
    big = texture(520, 640, seed=12)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for i, (x, y) in enumerate([(0, 0), (260, 0)], 1):
            for k, f in enumerate(make_stack(big[y:y + 300, x:x + 380], n=5, depths=(1, 3))):
                save_image(root / f"Tile {i}" / f"{k}.tif", f, 16)
        groups = groups_from_folders(root)
        cfg = StackConfig(method="C")
        res = run_project(groups, cfg, workers=1, grid=GridSpec(1, 2, 0.2, 0.3, "raster"))
        assert not res.errors and res.positions is not None
        ctx = context_from_result(res, groups, cfg)
        assert set(ctx.tiles) == {"Tile 1", "Tile 2"}
        last_x = res.mosaic.shape[1] - 10
        assert ctx.tile_at(10, 10) == "Tile 1" and ctx.tile_at(last_x, 10) == "Tile 2"
        # retuš mozaiky zdrojovým snímkem: poškozená oblast se obnoví téměř na výsledek
        canvas = res.mosaic.copy()
        original = canvas.copy()
        y, x = 150, 200
        sm = res.source_maps["Tile 1"]
        frame = int(sm[y, x])
        canvas[y - 15:y + 15, x - 15:x + 15] = 0
        RetouchSession(canvas, ctx).stamp(x, y, Brush(size=36, hardness=1.0),
                                          SourceRef("Tile 1", frame))
        diff = np.abs(canvas[y - 12:y + 12, x - 12:x + 12].astype(np.float32)
                      - original[y - 12:y + 12, x - 12:x + 12].astype(np.float32))
        scale = 65535.0 if canvas.dtype == np.uint16 else 1.0
        assert float(diff.mean()) / scale < 0.05
        one = context_from_result(res, groups, cfg, only="Tile 2")
        assert list(one.tiles) == ["Tile 2"] and one.tiles["Tile 2"].x == 0
        res.positions = None
        assert context_from_result(res, groups, cfg) is None             # mozaika bez pozic


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print("OK ", name)
