"""Testy oprav verze 0.1.0: načítání 2kanálových TIFFů, mřížka, flatfield, CLI, dávka."""
import tempfile
from pathlib import Path

import numpy as np
import tifffile
from helpers import make_stack, texture

from microstack import pipeline as pipeline_module
from microstack.batch import BatchJob, run_batch
from microstack.cli import build_parser
from microstack.files import load_image, save_image
from microstack.grid import GridSpec, compose_grid, stitch_grid
from microstack.pipeline import StackConfig
from microstack.project import load_project_file


def _raises(exc, fn):
    try:
        fn()
    except exc:
        return
    raise AssertionError(f"očekáno {exc.__name__}")


def test_tiff_gray_alpha_is_loaded_as_gray():
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "ga.tif"
        data = np.zeros((20, 30, 2), np.uint16)
        data[..., 0] = 40000
        data[..., 1] = 65535
        tifffile.imwrite(path, data, photometric="minisblack", extrasamples=["unassalpha"])
        img, bits = load_image(path)
        assert img.shape == (20, 30, 3) and bits == 16
        assert abs(float(img[0, 0, 0]) - 40000 / 65535) < 1e-4


def test_compose_grid_accepts_integer_tiles_without_overexposure():
    base = texture(60, 80, seed=3) * 0.5
    f32 = [base, base]
    u16 = [(t * 65535 + 0.5).astype(np.uint16) for t in f32]
    u8 = [(t * 255 + 0.5).astype(np.uint8) for t in f32]
    pos = np.array([[0.0, 0.0], [50.0, 0.0]])
    ref, _ = compose_grid(f32, pos, exposure=False, out_dtype="uint16")
    for tiles in (u16, u8):
        out, _ = compose_grid(tiles, pos, exposure=False, out_dtype="uint16")
        assert out.dtype == np.uint16 and out.max() < 40000        # ne přepáleno na 65535
        assert np.abs(out.astype(np.int32) - ref.astype(np.int32)).max() < 400


def test_stitch_grid_progress_is_monotonic():
    scene = texture(120, 200, seed=5)
    tiles = [scene[:, :120], scene[:, 80:200]]
    seen = []
    stitch_grid(tiles, GridSpec(1, 2, 0.2, 0.3, "raster"),
                progress=lambda done, total, text="": seen.append(done / total))
    assert seen and all(b >= a - 1e-9 for a, b in zip(seen, seen[1:], strict=False)), seen
    assert seen[-1] > 0.99 and max(seen) <= 1.0 + 1e-9


def test_flatfield_bg_validated_and_passed_to_flatfield():
    _raises(ValueError, lambda: StackConfig(flatfield_bg="gray"))
    assert StackConfig().flatfield_bg == "bright"
    seen = {}
    original = pipeline_module.FlatField.from_frames

    def spy(frames, mode="bright"):
        seen["mode"] = mode
        return original(frames, mode)

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "T" / "a.tif"
        save_image(path, texture(40, 50, seed=1), 16)
        pipeline_module.FlatField.from_frames = staticmethod(spy)
        try:
            pipeline_module.build_flatfield({"T": [path]},
                                            StackConfig(flatfield="auto", flatfield_bg="dark"))
        finally:
            pipeline_module.FlatField.from_frames = original
    assert seen["mode"] == "dark"


def test_cli_bits_and_flatfield_bg_options():
    ap = build_parser()
    a = ap.parse_args(["x"])
    assert a.bits == 16 and a.flatfield_bg == "bright"
    a = ap.parse_args(["x", "--bits", "8", "--flatfield-bg", "dark"])
    assert a.bits == 8 and a.flatfield_bg == "dark"
    _raises(SystemExit, lambda: ap.parse_args(["x", "--bits", "12"]))


def test_batch_saves_project_file():
    frames = make_stack(texture(120, 150, seed=2), n=4, depths=(1, 2))
    with tempfile.TemporaryDirectory() as tmp:
        for k, f in enumerate(frames):
            save_image(Path(tmp) / "in" / "T1" / f"f{k}.tif", f, 16)
        out = Path(tmp) / "out"
        res = run_batch([BatchJob("vzorek 1", str(Path(tmp) / "in"), str(out),
                                  config=StackConfig(align=False))], workers=1)
        assert res[0].status == "ok", res[0].errors
        project = out / "vzorek_1.mstack"
        assert project.is_file()
        assert load_project_file(project) is not None


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print("OK ", name)
