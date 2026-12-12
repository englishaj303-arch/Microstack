"""Testy plánu přetažení souborů a složek (bez Qt)."""
import tempfile
from pathlib import Path

from microstack.dropping import merge_into, plan_drop


def _tree():
    root = Path(tempfile.mkdtemp())
    for sub, names in (("A", ["2.tif", "10.tif", "1.tif"]), ("B", ["1.png"]), ("prazdna", [])):
        (root / sub).mkdir()
        for n in names:
            (root / sub / n).write_bytes(b"x")
    (root / "volny.tif").write_bytes(b"x")
    (root / "poznamky.txt").write_text("a")
    (root / "p.mstack").write_bytes(b"x")
    return root


def test_folder_with_subfolders_becomes_tiles_in_natural_order():
    root = _tree()
    plan = plan_drop([root])
    assert list(plan.groups) == [root.name, "A", "B"]
    assert [f.name for f in plan.groups["A"]] == ["1.tif", "2.tif", "10.tif"]
    assert [f.name for f in plan.groups[root.name]] == ["volny.tif"]
    assert plan.project is None and plan.frame_count == 5


def test_loose_files_go_to_current_tile_and_unsupported_are_reported():
    root = _tree()
    plan = plan_drop([root / "volny.tif", root / "poznamky.txt", root / "A" / "2.tif",
                      root / "neexistuje.tif"])
    assert [f.name for f in plan.to_current] == ["2.tif", "volny.tif"]
    assert sorted(plan.ignored) == ["neexistuje.tif", "poznamky.txt"]
    assert not plan.groups and not plan.empty


def test_project_file_and_empty_folder():
    root = _tree()
    plan = plan_drop([root / "p.mstack", root / "volny.tif"])
    assert plan.project == root / "p.mstack"
    empty = plan_drop([root / "prazdna"])
    assert empty.empty and empty.ignored == ["prazdna"]


def test_same_file_is_not_planned_twice():
    root = _tree()
    plan = plan_drop([root / "A", root / "A" / "1.tif"])
    assert [f.name for f in plan.groups["A"]] == ["1.tif", "2.tif", "10.tif"]
    assert plan.to_current == []


def test_merge_into_existing_groups():
    root = _tree()
    groups = {"Tile_1": [root / "volny.tif"]}
    plan = plan_drop([root / "volny.tif", root / "A" / "1.tif", root / "B"])
    added, tiles = merge_into(groups, plan, "Tile_1")
    assert (added, tiles) == (2, 1)                      # volny.tif už v seznamu byl
    assert [f.name for f in groups["Tile_1"]] == ["volny.tif", "1.tif"]
    assert [f.name for f in groups["B"]] == ["1.png"]
    assert merge_into(groups, plan_drop([root / "B"]), None) == (0, 0)   # nic nového


def test_merge_creates_tile_and_uniquifies_names():
    root = _tree()
    groups: dict = {}
    assert merge_into(groups, plan_drop([root / "volny.tif"]), None) == (1, 1)
    assert list(groups) == ["Tile_1"]
    groups = {"A": [root / "volny.tif"]}
    merge_into(groups, plan_drop([root / "A"]), "A")
    assert list(groups) == ["A", "A (2)"]
    assert [f.name for f in groups["A (2)"]] == ["1.tif", "2.tif", "10.tif"]
