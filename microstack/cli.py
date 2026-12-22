"""Příklad:  python -m microstack.cli ./data --mode folders --method C --out ./vysledek"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from .grid import GridSpec
from .i18n import LANGUAGES, set_language, tr
from .pipeline import StackConfig, build_groups, run_project, save_project
from .project import project_from_run, save_project_file
from .settings import saved_language
from .userdir import user_dir


def _positive_int(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError(tr("musí být alespoň 1"))
    return value


def _non_negative(text: str) -> float:
    value = float(text)
    if not 0 <= value < float("inf"):
        raise argparse.ArgumentTypeError(tr("musí být nezáporné konečné číslo"))
    return value


def _scale(text: str) -> float:
    value = float(text)
    if not 0 < value <= 1:
        raise argparse.ArgumentTypeError(tr("musí být v intervalu (0, 1]"))
    return value


def _grid(text: str) -> tuple[int, int]:
    if text.lower() == "auto":
        return 0, 0
    m = re.fullmatch(r"(\d{1,3})x(\d{1,3})", text.lower())
    if not m or int(m[1]) < 1 or int(m[2]) < 1:
        raise argparse.ArgumentTypeError(tr("očekáván tvar ŘÁDKYxSLOUPCE, např. 3x3"))
    return int(m[1]), int(m[2])


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="Focus stacking + stitching")
    ap.add_argument("input")
    ap.add_argument("--mode", choices=["folders", "count", "gap"], default="folders")
    ap.add_argument("--per-group", type=_positive_int, default=10,
                    help=tr("mode=count: snímků na dlaždici"))
    ap.add_argument("--gap", type=_non_negative, default=3.0,
                    help=tr("mode=gap: mezera v sekundách"))
    ap.add_argument("--method", choices=list("ABC"), default="C")
    ap.add_argument("--radius", type=float, default=8)
    ap.add_argument("--smoothing", type=float, default=4)
    ap.add_argument("--motion", default="affine", choices=["translation", "euclidean", "affine"])
    ap.add_argument("--scale", type=_scale, default=1.0)
    ap.add_argument("--workers", type=_positive_int, default=None)
    ap.add_argument("--no-stitch", action="store_true")
    ap.add_argument("--grid", type=_grid, default=None, metavar="RxC|auto",
                    help=tr("mřížkové skládání (16 bitů), např. 3x3, nebo auto = rozměry a "
                            "pořadí se odhadnou ze snímků; bez volby cv2.Stitcher (8 bitů)"))
    ap.add_argument("--blend", choices=["softmax", "multiband"], default="softmax",
                    help=tr("prolnutí švů mozaiky (multiband = Laplaceova pyramida)"))
    ap.add_argument("--overlap-rows", type=float, default=20, help=tr("překryv řádků v %%"))
    ap.add_argument("--overlap-cols", type=float, default=20, help=tr("překryv sloupců v %%"))
    ap.add_argument("--order", choices=["raster", "snake"], default="snake")
    ap.add_argument("--flatfield", choices=["off", "reference", "auto"], default="off")
    ap.add_argument("--flatfield-path", default=None, help=tr("snímek prázdného pozadí"))
    ap.add_argument("--flatfield-bg", choices=["bright", "dark"], default="bright",
                    help=tr("pozadí pro flatfield=auto: bright = světlé, dark = tmavé "
                            "(odražené světlo)"))
    ap.add_argument("--bits", type=int, choices=[8, 16], default=16,
                    help=tr("bitová hloubka výstupu (8 nebo 16)"))
    ap.add_argument("--sort-frames", action="store_true", help=tr("automaticky seřadit snímky"))
    ap.add_argument("--memory-limit-mb", type=_positive_int, default=2000)
    ap.add_argument("--cache-dir", default=None)
    ap.add_argument("--save-project", default=None, metavar=tr("SOUBOR.mstack"))
    ap.add_argument("--out", default="out")
    ap.add_argument("--overwrite", action="store_true",
                    help=tr("povolit zápis do neprázdné složky"))
    ap.add_argument("--lang", choices=list(LANGUAGES), default=None,
                    help=tr("jazyk rozhraní a hlášení (výchozí: z předvoleb programu)"))
    return ap


def _choose_language(argv: list[str]) -> None:
    """Jazyk musí být známý ještě před sestavením parseru (kvůli --help)."""
    pre = argparse.ArgumentParser(add_help=False)
    pre.add_argument("--lang", default=None)
    chosen = pre.parse_known_args(argv)[0].lang
    set_language(chosen or saved_language(user_dir() / "settings.json"))


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    _choose_language(argv)
    ap = build_parser()
    a = ap.parse_args(argv)
    src, out = Path(a.input), Path(a.out)
    if not src.is_dir():
        ap.error(tr("Vstupní složka neexistuje: {0}", src))
    if out.exists() and any(out.iterdir()) and not a.overwrite:
        ap.error(tr("Výstupní složka {0} není prázdná (použij --overwrite).",
                    out))
    try:
        groups = build_groups(a.mode, src, a.per_group, a.gap)
        cfg = StackConfig(method=a.method, radius=a.radius, smoothing=a.smoothing,
                          motion=a.motion, scale=a.scale, flatfield=a.flatfield,
                          flatfield_path=a.flatfield_path, flatfield_bg=a.flatfield_bg,
                          out_bits=a.bits, blend=a.blend, sort_frames=a.sort_frames,
                          memory_limit_mb=a.memory_limit_mb, cache_dir=a.cache_dir)
        grid = None
        if a.grid == (0, 0):
            grid = GridSpec(1, 1, a.overlap_rows / 100, a.overlap_cols / 100, a.order, auto=True)
        elif a.grid:
            grid = GridSpec(a.grid[0], a.grid[1], a.overlap_rows / 100, a.overlap_cols / 100,
                            a.order)
    except (ValueError, OSError) as exc:
        ap.error(str(exc))
    if not groups:
        ap.error(tr("Ve vstupní složce nebyly nalezeny žádné snímky."))
    summary = ", ".join(f"{k}({len(v)})" for k, v in groups.items())
    print(tr("Nalezeno {0} skupin: {1}", len(groups), summary))
    last = [-1]

    def show(frac, _total, text=""):
        pct = int(frac * 100)
        if pct != last[0]:
            last[0] = pct
            print(f"  {pct:3d} %  {text}")

    try:
        res = run_project(groups, cfg, a.workers, not a.no_stitch, show, grid=grid)
    except (OSError, ValueError) as exc:
        print(tr("CHYBA při výpočtu: {0}", exc), file=sys.stderr)
        return 1
    if grid is not None and grid.auto and res.grid is not None:
        g_ = res.grid
        order = g_.order if g_.cells is None else tr("vlastní pořadí")
        print(tr("Auto-Grid: {0}×{1}, {2}, překryv {3:.0%}/{4:.0%}, spolehlivost {5:.0%}",
                 g_.rows,
                 g_.cols,
                 order,
                 g_.overlap_rows,
                 g_.overlap_cols,
                 res.grid_confidence or 0.0))
        if res.grid_low_confidence:
            print(tr("VAROVÁNÍ: Auto-Grid si není jistý, zkontrolujte mozaiku."), file=sys.stderr)
    for name, msg in res.errors.items():
        print(tr("CHYBA [{0}]: {1}", name, msg), file=sys.stderr)
    try:
        save_project(res, out)
        if a.save_project:
            save_project_file(project_from_run(groups, cfg, grid, res), a.save_project)
    except (OSError, ValueError) as exc:
        print(tr("CHYBA při ukládání: {0}", exc), file=sys.stderr)
        return 1
    print(tr("Uloženo do"), out)
    return 1 if res.errors else 0


if __name__ == "__main__":
    sys.exit(main())
