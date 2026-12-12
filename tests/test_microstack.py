"""Testy jádra. Spuštění: `pytest` (nebo `PYTHONPATH=. python tests/test_microstack.py`)."""
import tempfile
import warnings
from pathlib import Path

import cv2
import numpy as np
from helpers import make_stack, mse, texture  # noqa: F401

from microstack.align import align_stack
from microstack.files import check_frames, load_image, safe_name, save_image
from microstack.pipeline import (
    StackConfig,
    groups_from_folders,
    process_group,
    run_project,
    save_project,
)
from microstack.stacking import focus_stack
from microstack.stitching import stitch_tiles


def test_methods_beat_single_frame():
    scene = texture(360, 480)
    frames = make_stack(scene)
    best_single = min(mse(f, scene) for f in frames)
    aligned, masks = align_stack(frames)
    for method in "ABC":
        res = focus_stack(aligned, masks, method)
        assert mse(res.image, scene) < best_single / 5, method
    assert focus_stack(aligned, masks, "B").depth is not None


def test_flat_background_not_darkened():
    rng = np.random.default_rng(1)
    frames = []
    for _ in range(5):
        f = np.ones((200, 200, 3), np.float32)
        f[60:140, 60:140] = rng.random((80, 80, 3))
        frames.append(f)
    for method in "ABC":
        res = focus_stack(frames, None, method).image
        assert abs(float(res[:40, :40].mean()) - 1.0) < 0.01, method


def test_align_recovers_translation():
    scene = texture(240, 320, seed=3)
    frames = []
    for k in range(5):
        m = np.float32([[1, 0, 1.5 * (k - 2)], [0, 1, -1.0 * (k - 2)]])
        frames.append(cv2.warpAffine(scene, m, (320, 240), borderMode=cv2.BORDER_REFLECT))
    aligned, _ = align_stack(frames, "translation")
    assert mse(aligned[0], aligned[2], 20) < mse(frames[0], frames[2], 20) / 10


def test_align_rejects_implausible_transform():
    scene = texture(200, 200, seed=4)
    shifted = cv2.warpAffine(scene, np.float32([[1, 0, 12], [0, 1, 0]]), (200, 200),
                             borderMode=cv2.BORDER_REFLECT)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        align_stack([shifted, scene, scene], "translation", max_shift=0.01)
    assert any("identita" in str(w.message) for w in caught)


def test_mismatched_sizes_raise():
    try:
        check_frames([np.zeros((50, 50, 3)), np.zeros((40, 50, 3))], ["a.tif", "b.tif"])
    except ValueError as exc:
        assert "b.tif" in str(exc)
    else:
        raise AssertionError("měl vyvolat ValueError")


def test_roundtrip_unicode_path_16bit():
    img = texture(64, 64)
    with tempfile.TemporaryDirectory() as tmp:
        for name in ("Složka š/snímek.tif", "Složka š/snímek.png"):
            path = Path(tmp) / name
            save_image(path, img, 16)
            back, bits = load_image(path)
            assert bits == 16 and float(np.abs(back - img).max()) < 2 / 65535
            assert not list(path.parent.glob("*.part"))


def test_unsupported_inputs():
    with tempfile.TemporaryDirectory() as tmp:
        bad = Path(tmp) / "x.png"
        bad.write_bytes(b"not an image")
        try:
            load_image(bad)
        except OSError:
            pass
        else:
            raise AssertionError("poškozený soubor měl vyvolat OSError")
        try:
            save_image(Path(tmp) / "x.exe", np.zeros((8, 8, 3), np.float32))
        except ValueError:
            pass
        else:
            raise AssertionError("neplatná přípona měla vyvolat ValueError")


def test_config_validation_and_safe_name():
    for kwargs in ({"method": "Z"}, {"scale": 0}, {"out_bits": 12}, {"motion": "x"}):
        try:
            StackConfig(**kwargs)
        except ValueError:
            continue
        raise AssertionError(kwargs)
    assert "/" not in safe_name("../../etc/passwd") and not safe_name("..").startswith(".")
    assert safe_name("Dlaždice č. 1") == "Dlaždice_č._1"


def test_stitch_two_by_two():
    big = texture(700, 900, seed=5)
    tiles = [big[y:y + 400, x:x + 520] for y in (0, 300) for x in (0, 380)]
    mosaic = stitch_tiles(tiles)
    assert abs(mosaic.shape[0] - 700) < 40 and abs(mosaic.shape[1] - 900) < 40


def test_pipeline_end_to_end_and_error_isolation():
    big = texture(700, 900, seed=6)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "data"
        i = 0
        for y in (0, 300):
            for x in (0, 380):
                i += 1
                for k, f in enumerate(make_stack(big[y:y + 400, x:x + 520], n=5,
                                                 depths=(1, 3))):
                    save_image(root / f"Dlaždice {i}" / f"img_{k + 1:02d}.tif", f, 16)
        groups = groups_from_folders(root)
        assert list(groups) == [f"Dlaždice {n}" for n in range(1, 5)]
        res = run_project(groups, StackConfig(method="C"), workers=2)
        assert not res.errors and res.mosaic is not None
        save_project(res, Path(tmp) / "out")
        assert (Path(tmp) / "out" / "mosaic.tif").is_file()
        assert len(list((Path(tmp) / "out" / "tiles").glob("*.tif"))) == 4
        # jedna vadná dlaždice nezastaví ostatní
        groups["Dlaždice 2"] = [Path(tmp) / "neexistuje.tif"]
        res = run_project(groups, StackConfig(method="C"), workers=2)
        assert "Dlaždice 2" in res.errors and len(res.tiles) == 3 and res.mosaic is None
        # prázdná skupina
        try:
            process_group(("x", [], StackConfig(), None))
        except ValueError:
            pass
        else:
            raise AssertionError("prázdná skupina měla vyvolat ValueError")


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print("OK ", t.__name__)
