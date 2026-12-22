"""Přetažení souborů a složek do okna: co se z nich stane (bez závislosti na Qt).

Pravidla:
  * soubor `.mstack`            -> otevře se jako projekt,
  * složka s obrázky            -> jedna dlaždice (název složky),
  * složka s podsložkami        -> každá podsložka s obrázky je dlaždice,
  * jednotlivé obrázky          -> přidají se do aktuální dlaždice,
  * cokoli jiného               -> přeskočí se a ohlásí.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from .files import IMG_EXT, list_images, natural_key

PROJECT_EXT = ".mstack"


@dataclass
class DropPlan:
    groups: dict[str, list[Path]] = field(default_factory=dict)   # nové dlaždice
    to_current: list[Path] = field(default_factory=list)          # obrázky do aktuální dlaždice
    project: Path | None = None
    ignored: list[str] = field(default_factory=list)

    @property
    def frame_count(self) -> int:
        return sum(len(v) for v in self.groups.values()) + len(self.to_current)

    @property
    def empty(self) -> bool:
        return self.project is None and not self.groups and not self.to_current


def plan_drop(paths: list[str | Path]) -> DropPlan:
    plan = DropPlan()
    seen: set[str] = set()

    def claim(files: list[Path]) -> list[Path]:
        return _fresh(files, seen)

    loose: list[Path] = []
    for raw in paths:
        path = Path(raw)
        try:
            if path.is_dir():
                _plan_folder(path, plan, claim)
            elif path.suffix.lower() == PROJECT_EXT and plan.project is None:
                plan.project = path
            elif path.suffix.lower() in IMG_EXT and path.is_file():
                loose.append(path)
            else:
                plan.ignored.append(path.name)
        except OSError:
            plan.ignored.append(path.name)
    plan.to_current = claim(sorted(loose, key=natural_key))
    return plan


def _key(path: Path) -> str:
    """Klíč duplicity: stejný soubor zadaný relativně/absolutně (na Windows i jinou velikostí
    písmen). Bez resolve(), aby se nesahalo na síťové cesty."""
    return os.path.normcase(os.path.abspath(path))


def _fresh(files: list[Path], seen: set[str]) -> list[Path]:
    """Soubory, které v `seen` ještě nejsou; rovnou je tam zapíše."""
    out = []
    for f in files:
        key = _key(f)
        if key not in seen:
            seen.add(key)
            out.append(f)
    return out


def _plan_folder(folder: Path, plan: DropPlan, claim) -> None:
    direct = claim(list_images(folder))
    if direct:
        plan.groups[_unique(plan.groups, folder.name)] = direct
    subfolders = sorted((p for p in folder.iterdir() if p.is_dir()), key=natural_key)
    found = False
    for sub in subfolders:
        files = claim(list_images(sub))
        if files:
            plan.groups[_unique(plan.groups, sub.name)] = files
            found = True
    if not direct and not found:
        plan.ignored.append(folder.name)


def _unique(existing, name: str) -> str:
    """Název dlaždice, který ještě není obsazený: Tile, Tile (2), Tile (3)…"""
    if name not in existing:
        return name
    n = 2
    while f"{name} ({n})" in existing:
        n += 1
    return f"{name} ({n})"


def merge_into(groups: dict[str, list[Path]], plan: DropPlan, current: str | None
               ) -> tuple[int, int]:
    """Přidá obsah `plan` do `groups`; vrací (přidané snímky, přidané dlaždice).

    Snímky, které už v některé dlaždici jsou, se nepřidají podruhé.
    """
    have = {_key(f) for files in groups.values() for f in files}
    added = new_tiles = 0
    for name, files in plan.groups.items():
        fresh = _fresh(files, have)
        if not fresh:
            continue
        groups[_unique(groups, name)] = fresh
        added += len(fresh)
        new_tiles += 1
    fresh = _fresh(plan.to_current, have)
    if fresh:
        target = current if current in groups else (next(reversed(groups)) if groups else None)
        if target is None:
            target = "Tile_1"
            new_tiles += 1
        groups.setdefault(target, []).extend(fresh)
        added += len(fresh)
    return added, new_tiles
