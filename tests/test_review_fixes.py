"""Testy oprav z revize: načítání souborů, projekt, předvolby, dávka, CLI, mřížka."""
import contextlib
import importlib.util
import json
import re
import struct
import tempfile
import types
import zipfile
import zlib
from concurrent.futures import Future
from concurrent.futures.process import BrokenProcessPool
from pathlib import Path

import cv2
import numpy as np
from helpers import make_stack, texture

import microstack
from microstack import batch as batch_module
from microstack import cli as cli_module
from microstack import files as files_module
from microstack import pipeline as pipeline_module
from microstack import strips as strips_module
from microstack.align import align_stream
from microstack.atomic import atomic_target
from microstack.batch import BatchJob, run_batch
from microstack.calibration import CalibrationStore, Profile, draw_scale_bar
from microstack.cli import main as cli_main
from microstack.files import load_image, save_image
from microstack.flatfield import FlatField, estimate_background
from microstack.grid import GridSpec, compose_grid, stitch_grid
from microstack.ordering import _corr
from microstack.pipeline import StackConfig, groups_from_folders, run_project
from microstack.project import ProjectError, load_project_file
from microstack.retouch import RetouchContext, context_from_result
from microstack.settings import Settings, SettingsError, expand_template, sanitize_filename
from microstack.stacking import focus_stack, method_b, method_c, validate_source
from microstack.stitching import stitch_tiles
from microstack.stream import FrameStore, ListSource
from microstack.strips import focus_stack_strips


@contextlib.contextmanager
def raises(exc):
    try:
        yield
    except exc:
        return
    raise AssertionError(f"očekáno {exc.__name__}")


def _chunk(tag: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))


def _png(width: int, height: int, color_type: int, row: bytes) -> bytes:
    ihdr = struct.pack(">IIBBBBB", width, height, 8, color_type, 0, 0, 0)
    raw = b"".join(b"\x00" + row for _ in range(min(height, 8)))
    return (b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", zlib.compress(raw))
            + _chunk(b"IEND", b""))


def test_version_matches_pyproject():
    text = Path(__file__).resolve().parents[1].joinpath("pyproject.toml").read_text("utf-8")
    declared = re.search(r'^version = "([^"]+)"', text, re.M).group(1)
    assert microstack.__version__ == declared


def test_load_image_handles_corrupt_and_odd_files():
    with tempfile.TemporaryDirectory() as tmp:
        bad = Path(tmp) / "bad.tif"
        bad.write_bytes(b"II*\x00\x08\x00\x00\x00garbage-garbage")
        with raises(OSError):                       # dřív: tifffile.TiffFileError (neošetřená)
            load_image(bad)
        gray_alpha = Path(tmp) / "ga.png"
        gray_alpha.write_bytes(_png(4, 3, 4, bytes([100, 255] * 4)))
        img, bits = load_image(gray_alpha)
        assert img.shape == (3, 4, 3) and bits == 8
        huge = Path(tmp) / "huge.png"               # hlavička slibuje 50000 × 50000 px
        huge.write_bytes(_png(50000, 50000, 2, bytes(3 * 4)))
        with raises(ValueError):
            load_image(huge)


def test_corrupt_tile_is_isolated_in_pipeline():
    frames = make_stack(texture(200, 260, seed=2), n=5, depths=(1, 3))
    with tempfile.TemporaryDirectory() as tmp:
        for t in range(2):
            for k, f in enumerate(frames):
                save_image(Path(tmp) / f"T{t}" / f"{k}.tif", f, 16)
        (Path(tmp) / "T1" / "2.tif").write_bytes(b"II*\x00\x08\x00\x00\x00nic")
        res = run_project(groups_from_folders(tmp), StackConfig(method="A"), workers=1,
                          stitch=False)
        assert "T1" in res.errors and "T0" in res.tiles


def test_project_rejects_unc_extension_and_bad_positions():
    def archive(payload: dict) -> Path:
        path = Path(tmp) / f"p{len(list(Path(tmp).iterdir()))}.mstack"
        with zipfile.ZipFile(path, "w") as zf:
            zf.writestr("project.json", json.dumps(payload))
        return path

    def project(path: str, positions=None) -> dict:
        return {"schema": 1, "tiles": [{"name": "T", "frames": [{"path": path}]}],
                "positions": positions}

    with tempfile.TemporaryDirectory() as tmp:
        for bad in ("\\\\server\\share\\a.tif", "//server/share/a.tif", "../../etc/passwd",
                    "data.exe"):
            with raises(ProjectError):
                load_project_file(archive(project(bad)))
        with raises(ProjectError):
            load_project_file(archive(project("a.tif", [[0, 0], [1, 1]])))     # špatný počet
        with raises(ProjectError):
            load_project_file(archive(project("a.tif", [[0, "x"]])))
        loaded, _ = load_project_file(archive(project("sub/a.tif", [[0, 0]])))
        assert loaded.positions == [[0.0, 0.0]] and loaded.tiles[0].frames[0].path.endswith("a.tif")


def test_settings_and_calibration_save_cleanup_and_validation():
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / "cfg.json"
        target.mkdir()                              # os.replace do složky selže
        for save in (Settings().save, CalibrationStore([Profile("x", 1.0)]).save):
            with raises(OSError):
                save(target)
            assert not list(Path(tmp).glob("*.part"))
    for kwargs in ({"motion": "spin"}, {"cache_dir": ["a"]}, {"last_profile": 5}):
        with raises(SettingsError):
            Settings(**kwargs)


def test_filenames_cannot_escape_or_hit_reserved_names():
    name = expand_template("[NAME]", {"name": "../../Windows/evil:x*y?"})
    assert "/" not in name and "\\" not in name and ":" not in name and not name.startswith(".")
    assert sanitize_filename("CON") == "_CON" and sanitize_filename("nul.tif") == "_nul.tif"
    assert sanitize_filename("COM1") == "_COM1" and sanitize_filename("console") == "console"
    assert sanitize_filename("..") == "output"


def test_batch_isolates_unexpected_exceptions():
    original = batch_module.run_project

    def boom(*args, **kwargs):
        raise cv2.error("simulovaná chyba OpenCV")

    batch_module.run_project = boom
    try:
        with tempfile.TemporaryDirectory() as tmp:
            save_image(Path(tmp) / "in" / "T" / "a.tif", np.zeros((40, 40, 3), np.float32), 16)
            jobs = [BatchJob("a", str(Path(tmp) / "in"), str(Path(tmp) / "o1")),
                    BatchJob("b", str(Path(tmp) / "in"), str(Path(tmp) / "o2"))]
            results = run_batch(jobs, workers=1)
    finally:
        batch_module.run_project = original
    assert [r.status for r in results] == ["failed", "failed"]
    assert "error" in results[0].errors["job"].lower()


def test_cli_reports_save_errors_with_exit_code_1():
    frames = make_stack(texture(200, 260, seed=9), n=5, depths=(1, 3))
    with tempfile.TemporaryDirectory() as tmp:
        for k, f in enumerate(frames):
            save_image(Path(tmp) / "in" / "T1" / f"{k}.tif", f, 16)
        blocked = Path(tmp) / "projekt.mstack"
        blocked.mkdir()                             # zápis projektu selže
        code = cli_main([str(Path(tmp) / "in"), "--method", "A", "--out", str(Path(tmp) / "o"),
                         "--save-project", str(blocked), "--workers", "1"])
        assert code == 1


def test_grid_and_stack_guards():
    tiles = [np.zeros((50, 60, 3), np.float32)] * 2
    with raises(ValueError):
        compose_grid(tiles, np.array([[0.0, 0.0], [np.nan, 0.0]]))
    with raises(ValueError):
        compose_grid(tiles, np.array([[0.0, 0.0], [1e6, 1e6]]))
    with raises(ValueError):
        stitch_tiles([np.zeros((10, 10), np.float32), np.zeros((10, 10), np.float32)])

    with raises(ValueError):
        validate_source(types.SimpleNamespace(n=70000, shape=(100, 100)), "A")


def test_atomic_target_unique_names_and_cleanup():
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / "a.json"
        with atomic_target(target) as t1, atomic_target(target) as t2:
            assert t1 != t2 and t1.parent == target.parent       # souběh se nekříží
            t1.write_text("1")
            t2.write_text("2")
        assert target.read_text() == "1"                      # vnější kontext končí poslední
        assert not list(Path(tmp).glob("*.part"))
        with raises(RuntimeError), atomic_target(target) as t3:
            t3.write_text("rozpracované")
            raise RuntimeError("selhání při zápisu")
        assert target.read_text() == "1" and not list(Path(tmp).glob("*.part"))


def test_file_size_limit_before_reading():
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "a.png"
        path.write_bytes(_png(4, 3, 2, bytes(12)))
        original = files_module.MAX_FILE_BYTES
        files_module.MAX_FILE_BYTES = 10
        try:
            with raises(ValueError):
                load_image(path)
        finally:
            files_module.MAX_FILE_BYTES = original
        assert load_image(path)[0].shape == (3, 4, 3)


def test_project_rejects_non_object_config_and_grid():
    with tempfile.TemporaryDirectory() as tmp:
        for k, extra in enumerate(({"grid": 5}, {"config": [1, 2]}, {"calibration_profile": 3},
                                   {"grid": "x"})):
            path = Path(tmp) / f"p{k}.mstack"
            payload = {"schema": 1, "tiles": [{"name": "T", "frames": [{"path": "a.tif"}]}]}
            payload.update(extra)
            with zipfile.ZipFile(path, "w") as zf:
                zf.writestr("project.json", json.dumps(payload))
            with raises(ProjectError):
                load_project_file(path)


def test_stream_get_rows_and_empty_list_source():
    with raises(ValueError):
        ListSource([])
    img = texture(90, 70, seed=1)
    with FrameStore(1, in_memory=False) as store:
        store.put(0, img)
        full = store.get(0)
        for ya, yb in ((0, 90), (10, 40), (80, 200), (-5, 3), (50, 50)):
            lo, hi = max(0, ya), min(90, yb)
            rows = store.get_rows(0, ya, yb)
            assert rows.shape == (max(0, hi - lo), 70, 3)
            assert np.array_equal(rows, full[lo:hi])


def test_flatfield_validates_input():
    rgb = texture(60, 80)
    with raises(ValueError):
        estimate_background(rgb, "Bright")
    with raises(ValueError):
        FlatField.from_frames([rgb], "nonsense")
    with raises(ValueError):
        FlatField.from_reference(rgb[..., 0])
    with raises(ValueError):
        estimate_background(rgb[..., 0])


def test_corr_is_nan_safe():
    assert _corr(np.array([1.0, np.nan, 3.0]), np.array([1.0, 2.0, 3.0])) == 0.0
    assert _corr(np.array([1.0, 1.0 + 1e-15, 1.0]), np.array([1.0, 2.0, 3.0])) == 0.0
    assert abs(_corr(np.arange(5.0), np.arange(5.0)) - 1.0) < 1e-9


def test_stack_parameter_validation_and_large_stack():
    frames = [texture(48, 48, seed=3)] * 300                         # více než 256 snímků
    result = method_b(ListSource(frames))
    assert result.image.shape == (48, 48, 3) and result.source_map.max() <= 299
    src = ListSource(frames[:3])
    for bad in (0, -1, 20):
        with raises(ValueError):
            method_c(src, levels=bad)
    with raises(ValueError):
        align_stream(lambda i: frames[0], 3, FrameStore(3), gains_out=[1.0])


def test_strips_subsampled_threshold_matches_closely():
    frames = make_stack(texture(700, 300, seed=4), n=5, depths=(1, 3))
    src = ListSource(frames)
    full = focus_stack(frames, None, "B")
    original = strips_module.SUBSAMPLE_ABOVE_PIXELS
    strips_module.SUBSAMPLE_ABOVE_PIXELS = 1000                      # vynutit podvzorkování
    try:
        sub = focus_stack_strips(src, "B", 200)
    finally:
        strips_module.SUBSAMPLE_ABOVE_PIXELS = original
    assert float(np.abs(full.image - sub.image).mean()) < 5e-3


def test_grid_manual_offsets_validation():
    tiles = [texture(80, 100, seed=i) for i in range(2)]
    spec = GridSpec(1, 2, 0.2, 0.2, "raster")
    with raises(ValueError):
        stitch_grid(tiles, spec, refine=False, manual_offsets={5: (1, 1)})
    with raises(ValueError):
        stitch_grid(tiles, spec, refine=False, manual_offsets={1: (float("nan"), 0)})
    base = stitch_grid(tiles, spec, refine=False)
    moved = stitch_grid(tiles, spec, refine=False, manual_offsets={1: (7, 0)})
    assert moved.mosaic.shape[1] == base.mosaic.shape[1] + 7


def test_pipeline_survives_broken_process_pool_and_vanished_files():
    class FakePool:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def submit(self, fn, *args):
            future = Future()
            future.set_exception(BrokenProcessPool("simulace OOM"))
            return future

        def shutdown(self, **kwargs):
            pass

    original = pipeline_module.ProcessPoolExecutor
    pipeline_module.ProcessPoolExecutor = FakePool
    try:
        groups = {"A": [Path("a.tif")], "B": [Path("b.tif")]}
        res = run_project(groups, StackConfig(), workers=2, stitch=False)
    finally:
        pipeline_module.ProcessPoolExecutor = original
    assert set(res.errors) == {"A", "B"}
    original_list = pipeline_module.list_images
    pipeline_module.list_images = lambda folder: [Path("/neexistuje/zmizelo.tif")]
    try:
        assert pipeline_module.groups_by_time_gap("x") == {}
    finally:
        pipeline_module.list_images = original_list


def test_retouch_validation_and_scale_bar_on_low_image():
    with raises(ValueError):
        RetouchContext({}, lambda p: None, cache_size=0)
    names = {"a": np.zeros((10, 10, 3)), "b": np.zeros((10, 10, 3))}
    bad = types.SimpleNamespace(tiles=names, positions=np.zeros((1, 2)), frame_warps={},
                                flatfield=None)
    assert context_from_result(bad, {}, StackConfig()) is None
    out, length = draw_scale_bar(np.zeros((40, 2000, 3), np.float32), 1.0)
    rows = np.where(out.max(axis=(1, 2)) > 0)[0]
    assert length > 0 and rows.size > 0 and rows.min() >= 0 and rows.max() < 40


def test_cli_reports_unexpected_compute_error():
    original = cli_module.run_project

    def boom(*args, **kwargs):
        raise ValueError("simulovaná chyba výpočtu")

    cli_module.run_project = boom
    try:
        with tempfile.TemporaryDirectory() as tmp:
            save_image(Path(tmp) / "in" / "T" / "a.tif", np.zeros((40, 40, 3), np.float32), 16)
            assert cli_module.main([str(Path(tmp) / "in"), "--out", str(Path(tmp) / "o")]) == 1
    finally:
        cli_module.run_project = original


def test_offline_lint_detects_syntax_and_shell_variable():
    spec = importlib.util.spec_from_file_location(
        "tools_lint", Path(__file__).resolve().parents[1] / "tools_lint.py")
    lint = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lint)
    with tempfile.TemporaryDirectory() as tmp:
        broken = Path(tmp) / "broken.py"
        broken.write_text("def f(:\n", encoding="utf-8")
        assert "E999" in lint.check(broken)[0]
        risky = Path(tmp) / "risky.py"
        risky.write_text("import os, subprocess\nflag = 1\nos.system('x')\n"
                         "subprocess.run(['a'], shell=flag)\n", encoding="utf-8")
        text = "\n".join(lint.check(risky))
        assert "B605" in text and "B602" in text and "B603" in text
        safe = Path(tmp) / "safe.py"
        safe.write_text("import subprocess\nsubprocess.run(['a'], shell=False)\n",
                        encoding="utf-8")
        assert "B602" not in "\n".join(lint.check(safe))


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print("OK ", name)
