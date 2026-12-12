"""Testy rozšíření: flat-field, kalibrace, řazení, mřížka, projekt, dávka, pyramida, zrušení."""
import contextlib
import json
import tempfile
import zipfile
from pathlib import Path

import cv2
import numpy as np
from helpers import make_stack, texture

from microstack.batch import BatchJob, run_batch
from microstack.calibration import (
    CalibrationError,
    CalibrationStore,
    Profile,
    draw_scale_bar,
    effective_um_per_px,
    nice_length_um,
    um_per_px_from_points,
)
from microstack.files import save_image
from microstack.flatfield import FlatField
from microstack.grid import GridSpec, stitch_grid
from microstack.gui.tile_pyramid import ImagePyramid, tone_map_to_8bit
from microstack.ordering import check_order
from microstack.pipeline import StackConfig, groups_from_folders, process_group, run_project
from microstack.project import (
    ProjectError,
    load_project_file,
    missing_files,
    project_from_run,
    save_project_file,
)
from microstack.stacking import focus_stack
from microstack.tasks import Cancelled, CancelToken


@contextlib.contextmanager
def raises(exc):
    try:
        yield
    except exc:
        return
    raise AssertionError(f"očekáno {exc.__name__}")


def vignette(h, w, strength=0.35):
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    r2 = ((x - w / 2) / (w / 2)) ** 2 + ((y - h / 2) / (h / 2)) ** 2
    return (1 - strength * r2 / 2)[..., None]


def test_flatfield_reference_and_auto():
    h, w = 300, 400
    v = vignette(h, w)
    ref = np.clip(0.9 * v * np.ones((h, w, 3), np.float32), 0, 1)
    img = ref.copy()
    ff = FlatField.from_reference(ref)
    fixed = ff.apply(img)
    assert abs(float(fixed[:20, :20].mean()) / float(fixed[140:160, 190:210].mean()) - 1) < 0.03
    assert float(img[:20, :20].mean()) / float(img[140:160, 190:210].mean()) < 0.8
    # automaticky z více dlaždic s tmavým objektem mimo střed
    frames = []
    for k in range(4):
        f = 0.9 * np.ones((h, w, 3), np.float32)
        cx, cy = 80 + 60 * k, 70 + 50 * ((k * 3) % 4)
        cv2.circle(f, (cx, cy), 22, (0.15, 0.15, 0.15), -1)
        frames.append(np.clip(f * v, 0, 1).astype(np.float32))
    auto = FlatField.from_frames(frames)
    out = auto.apply(frames[0])
    bg_corner = float(out[:25, -25:].mean())
    bg_center = float(out[130:150, 190:210].mean())
    assert abs(bg_corner / bg_center - 1) < 0.06


def test_calibration_scale_and_store():
    assert abs(um_per_px_from_points((0, 0), (300, 400), 250.0) - 0.5) < 1e-9
    assert effective_um_per_px(0.5, 0.5) == 1.0
    assert nice_length_um(4000, 0.5) == 200.0          # 2000 µm * 20 % = 400 -> 200
    assert nice_length_um(12000, 0.5) == 1000.0
    with raises(CalibrationError):
        um_per_px_from_points((1, 1), (1, 1), 100)
    with raises(CalibrationError):
        Profile("x", -1.0)
    img = np.zeros((600, 1000, 3), np.float32)
    out, length = draw_scale_bar(img, 0.5)
    assert out.shape == img.shape and img.max() == 0 and out.max() == 1.0 and length == 100.0
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "cal.json"
        store = CalibrationStore([Profile("Objektiv 10x", 0.52)])
        store.save(path)
        assert CalibrationStore.load(path).get("Objektiv 10x").um_per_px == 0.52
        path.write_text("{ rozbité", encoding="utf-8")
        with raises(CalibrationError):
            CalibrationStore.load(path)


def make_ramp_stack(scene, n=9):
    """Šikmý povrch: hloubka roste zleva doprava, každý sloupec je ostrý v jiném snímku."""
    w = scene.shape[1]
    blurs = [cv2.GaussianBlur(scene, (0, 0), sg) for sg in (0.01, 1, 2, 3, 4.5, 6, 8)]
    out = []
    for k in range(n):
        f = np.empty_like(scene)
        for x0 in range(0, w, 8):
            depth = (x0 / w) * (n - 1)
            b = min(len(blurs) - 1, round(abs(k - depth) * 1.2))
            f[:, x0:x0 + 8] = blurs[b][:, x0:x0 + 8]
        out.append(f)
    return out


def test_check_order_recovers_sequence():
    perm = [4, 0, 7, 2, 8, 1, 5, 3, 6]
    for seed, maker in ((7, lambda s: make_stack(s, n=9, depths=(2, 6))),
                        (3, make_ramp_stack), (5, make_ramp_stack)):
        frames = maker(texture(240, 320, seed=seed))
        order, conf = check_order([frames[i] for i in perm])
        seq = [perm[i] for i in order]
        assert seq in (list(range(9)), list(range(8, -1, -1))), (seed, seq)
        assert conf > 0.5
    assert check_order(frames[:2]) == ([0, 1], 0.0)


def test_grid_refines_and_keeps_16bit():
    big = texture(720, 920, seed=11)
    true = [(0, 0), (383, 4), (5, 297), (389, 301)]
    tiles = [big[y:y + 400, x:x + 520].copy() for x, y in true]
    spec = GridSpec(2, 2, 0.25, 0.25, "raster")
    res = stitch_grid(tiles, spec)
    est = res.layout.positions - res.layout.positions[0]
    assert float(np.abs(est - (np.array(true) - np.array(true[0]))).max()) < 0.8
    assert all(p.refined for p in res.layout.pairs) and res.mosaic.shape == (701, 909, 3)
    q = [(np.floor(t * 65535) / 65535).astype(np.float32) for t in tiles]
    r16 = stitch_grid(q, spec, out_dtype="uint16")
    ref = np.floor(q[0][:100, :100] * 65535 + 0.5).astype(np.int32)
    assert r16.mosaic.dtype == np.uint16
    assert int(np.abs(r16.mosaic[:100, :100].astype(np.int32) - ref).max()) <= 1


def test_grid_white_background_falls_back_to_nominal():
    tiles = []
    for _ in range(4):
        t = np.ones((400, 520, 3), np.float32)
        t[200:203, 250:253] = 0.2
        tiles.append(t)
    res = stitch_grid(tiles, GridSpec(2, 2, 0.25, 0.25, "raster"))
    assert not any(p.refined for p in res.layout.pairs)
    assert res.mosaic.shape == (700, 910, 3) and float(res.mosaic.min()) > 0.19
    with raises(ValueError):
        stitch_grid(tiles[:3], GridSpec(2, 2))
    assert [GridSpec(2, 3, order="snake").cell(i) for i in range(6)] == \
        [(0, 0), (0, 1), (0, 2), (1, 2), (1, 1), (1, 0)]


def test_source_map_and_streaming_disk_cache_equivalence():
    scene = texture(240, 320, seed=2)
    frames = make_stack(scene, n=7, depths=(1, 5))
    res = focus_stack(frames, None, "B")
    left = res.source_map[:, :100]
    right = res.source_map[:, -100:]
    assert abs(float(left.mean()) - 1) < 1.0 and abs(float(right.mean()) - 5) < 1.0
    with tempfile.TemporaryDirectory() as tmp:
        files = []
        for k, f in enumerate(frames):
            p = Path(tmp) / "s" / f"f{k}.tif"
            save_image(p, f, 16)
            files.append(p)
        ram = process_group(("t", files, StackConfig(method="C"), None))
        disk = process_group(("t", files, StackConfig(method="C", memory_limit_mb=1,
                                                      cache_dir=str(Path(tmp) / "cache")), None))
        assert float(np.abs(ram.image - disk.image).max()) < 2e-4
        assert ram.warps.shape == (7, 2, 3) and ram.source_map.shape == ram.image.shape[:2]
        assert not list((Path(tmp) / "cache").glob("microstack_*"))   # úklid cache


def test_cancel_and_progress():
    scene = texture(200, 260, seed=3)
    frames = make_stack(scene, n=5, depths=(1, 3))
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for t in range(2):
            for k, f in enumerate(frames):
                save_image(root / f"T{t}" / f"{k}.tif", f, 16)
        groups = groups_from_folders(root)
        seen = []
        res = run_project(groups, StackConfig(method="A"), workers=1, stitch=False,
                          progress=lambda d, t, text="": seen.append(d))
        assert not res.errors and seen[-1] == 1.0 and seen == sorted(seen)
        token = CancelToken()
        token.cancel()
        res = run_project(groups, StackConfig(method="A"), workers=1, cancel=token)
        assert res.cancelled and not res.tiles
        with raises(Cancelled):
            token.check()


def test_pipeline_grid_flatfield_and_project_roundtrip():
    big = texture(560, 700, seed=21)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "data"
        pos = [(0, 0), (240, 0), (0, 200), (240, 200)]
        for i, (x, y) in enumerate(pos, 1):
            for k, f in enumerate(make_stack(big[y:y + 340, x:x + 460], n=5, depths=(1, 3))):
                save_image(root / f"Tile {i}" / f"i{k}.tif", f, 16)
        groups = groups_from_folders(root)
        grid = GridSpec(2, 2, 0.3, 0.35, "raster")
        cfg = StackConfig(method="C", flatfield="auto")
        res = run_project(groups, cfg, workers=1, grid=grid)
        assert not res.errors and res.mosaic.dtype == np.uint16 and res.mosaic_bits == 16
        assert res.positions.shape == (4, 2) and len(res.frame_warps) == 4
        project = project_from_run(groups, cfg, grid, res, um_per_px=0.5, profile="Objektiv 10x")
        mpath = Path(tmp) / "proj" / "vzorek.mstack"
        mask = np.zeros((20, 30), np.uint8)
        mask[5:9, 5:9] = 255
        save_project_file(project, mpath, {"Tile_1": mask})
        loaded, masks = load_project_file(mpath)
        assert loaded.um_per_px == 0.5 and len(loaded.tiles) == 4
        assert loaded.tiles[0].frames[0].warp is not None and not missing_files(loaded)
        assert np.array_equal(masks["Tile_1"], mask)
        assert loaded.config["flatfield"] == "auto" and loaded.grid["rows"] == 2


def test_project_file_rejects_malicious_or_broken():
    with tempfile.TemporaryDirectory() as tmp:
        bad = Path(tmp) / "evil.mstack"
        with zipfile.ZipFile(bad, "w") as zf:
            zf.writestr("project.json", json.dumps({"schema": 1, "tiles": []}))
            zf.writestr("../evil.txt", "x")
        with raises(ProjectError):
            load_project_file(bad)
        for name, payload in (("ver.mstack", {"schema": 99, "tiles": []}),
                              ("chyb.mstack", {"schema": 1})):
            p = Path(tmp) / name
            with zipfile.ZipFile(p, "w") as zf:
                zf.writestr("project.json", json.dumps(payload))
            with raises(ProjectError):
                load_project_file(p)
        notzip = Path(tmp) / "x.mstack"
        notzip.write_bytes(b"nic")
        with raises(ProjectError):
            load_project_file(notzip)


def test_batch_isolates_failures():
    scene = texture(200, 260, seed=5)
    frames = make_stack(scene, n=5, depths=(1, 3))
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for k, f in enumerate(frames):
            save_image(root / "ok" / "T1" / f"{k}.tif", f, 16)
        jobs = [BatchJob("dobry", str(root / "ok"), str(root / "out_ok"),
                         config=StackConfig(method="A")),
                BatchJob("chybny", str(root / "neexistuje"), str(root / "out_bad"))]
        results = run_batch(jobs, workers=1)
        assert [r.status for r in results] == ["ok", "failed"]
        assert (root / "out_ok" / "tiles").is_dir()


def test_tile_pyramid_tone_mapping():
    img = np.zeros((1000, 1500, 3), np.uint16)
    img[..., 0] = 65535
    img[..., 1] = 32768
    px = tone_map_to_8bit(img[:1, :1])[0, 0]
    assert px.tolist() == [255, 128, 0]
    pyr = ImagePyramid(img, min_side=250)
    assert len(pyr.levels) == 3 and pyr.levels[2].shape[:2] == (250, 375)
    assert pyr.level_for_scale(1.0) == 0 and pyr.level_for_scale(0.26) == 1
    assert pyr.level_for_scale(0.01) == 2
    tile, lvl = pyr.region(0, 0, 400, 400, 0.25)
    assert lvl == 2 and tile.dtype == np.uint8 and tile.shape[0] == 100
    full, lvl0 = pyr.region(10, 10, 60, 60, 1.0)
    assert lvl0 == 0 and full.shape == (50, 50, 3)
    with raises(ValueError):
        pyr.region(2000, 0, 2100, 10, 1.0)


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print("OK ", name)
