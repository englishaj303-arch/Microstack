"""Dávkové zpracování: fronta složek (vzorků) zpracovaná jedna po druhé."""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path

from .atomic import atomic_target
from .files import safe_name
from .grid import GridSpec
from .i18n import tr
from .pipeline import StackConfig, build_groups, run_project, save_project
from .project import project_from_run, save_project_file
from .tasks import CancelToken, report


@dataclass
class BatchJob:
    name: str
    input_dir: str
    out_dir: str
    mode: str = "folders"                 # folders / count / gap
    per_group: int = 10
    gap: float = 3.0
    config: StackConfig = field(default_factory=StackConfig)
    grid: GridSpec | None = None


@dataclass
class BatchResult:
    name: str
    status: str                            # ok / failed / cancelled
    tiles: int = 0
    seconds: float = 0.0
    errors: dict = field(default_factory=dict)


def run_batch(jobs: list[BatchJob], progress=None, cancel: CancelToken | None = None,
              workers: int | None = None) -> list[BatchResult]:
    """Úlohy běží po jedné (stack je paměťově náročný). Chyba jedné nezastaví ostatní."""
    results: list[BatchResult] = []
    total = len(jobs)
    for k, job in enumerate(jobs):
        if cancel is not None and cancel.is_set:
            results.append(BatchResult(job.name, "cancelled"))
            continue
        t0 = time.monotonic()
        try:
            groups = build_groups(job.mode, job.input_dir, job.per_group, job.gap)
            if not groups:
                raise ValueError(tr("Ve vstupní složce nebyly nalezeny žádné snímky."))

            def inner(frac, _t, text="", k=k, name=job.name):
                report(progress, (k + frac) / total, 1.0, f"{name}: {text}")

            res = run_project(groups, job.config, workers, True, inner, cancel, job.grid)
            if res.tiles:
                save_project(res, job.out_dir)
                # projekt .mstack umožní vzorek po dávce otevřít v GUI (retuš, měřítko)
                project = project_from_run(groups, job.config, job.grid, res)
                save_project_file(project, Path(job.out_dir) / f"{safe_name(job.name)}.mstack")
            status = "cancelled" if res.cancelled else ("failed" if res.errors else "ok")
            results.append(BatchResult(job.name, status, len(res.tiles),
                                       time.monotonic() - t0, res.errors))
        except Exception as exc:  # noqa: BLE001 – hranice izolace jedné dávkové úlohy
            results.append(BatchResult(job.name, "failed", 0, time.monotonic() - t0,
                                       {"job": f"{type(exc).__name__}: {exc}"}))
    report(progress, 1.0, 1.0, tr("dávka dokončena"))
    return results


def write_report(results: list[BatchResult], path: str | Path) -> None:
    data = [{"name": r.name, "status": r.status, "tiles": r.tiles,
             "seconds": round(r.seconds, 1), "errors": r.errors} for r in results]
    with atomic_target(path) as tmp:
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
