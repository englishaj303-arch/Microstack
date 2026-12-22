"""Úložiště zarovnaných snímků (RAM nebo disk) a zdroje snímků pro streamované stackování."""
from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

import numpy as np

from .i18n import tr


class FrameStore:
    """Drží zarovnané snímky v RAM, nebo je odkládá na disk jako uint16 (.npy)."""

    def __init__(self, n: int, in_memory: bool = True, cache_dir: str | Path | None = None):
        self.n = n
        self._mem: list | None = [None] * n if in_memory else None
        self._dir: Path | None = None
        if not in_memory:
            if cache_dir is not None:
                Path(cache_dir).mkdir(parents=True, exist_ok=True)
            self._dir = Path(tempfile.mkdtemp(prefix="microstack_", dir=cache_dir))

    def put(self, i: int, img: np.ndarray) -> None:
        if self._mem is not None:
            self._mem[i] = img.astype(np.float32, copy=False)
        else:
            q = (np.clip(img, 0, 1) * 65535 + 0.5).astype(np.uint16)
            np.save(self._dir / f"{i}.npy", q)

    def get(self, i: int) -> np.ndarray:
        if self._mem is not None:
            return self._mem[i]
        return np.load(self._dir / f"{i}.npy").astype(np.float32) / 65535.0

    def get_rows(self, i: int, ya: int, yb: int) -> np.ndarray:
        """Řádky <ya, yb) snímku i; z disku se čtou jen potřebné řádky (bez memmapu, takže
        se soubor vždy zavře a na Windows nic nebrání smazání cache)."""
        if self._mem is not None:
            return self._mem[i][ya:yb]
        with open(self._dir / f"{i}.npy", "rb") as fh:
            major, _ = np.lib.format.read_magic(fh)
            read_header = (np.lib.format.read_array_header_1_0 if major == 1
                           else np.lib.format.read_array_header_2_0)
            shape, fortran, dtype = read_header(fh)
            if fortran or len(shape) != 3:
                raise OSError(tr("Neočekávaný formát souboru cache."))
            h, w, c = shape
            ya, yb = max(0, ya), min(h, yb)
            fh.seek(fh.tell() + ya * w * c * dtype.itemsize)
            count = max(0, yb - ya) * w * c
            data = np.fromfile(fh, dtype=dtype, count=count)
        if data.size != count:
            raise OSError(tr("Soubor cache je zkrácený."))
        return data.reshape(max(0, yb - ya), w, c).astype(np.float32) / 65535.0

    def close(self) -> None:
        if self._dir is not None:
            shutil.rmtree(self._dir, ignore_errors=True)
        self._mem = None

    def __enter__(self) -> FrameStore:
        return self

    def __exit__(self, *exc) -> None:
        self.close()


class ListSource:
    """Zdroj snímků nad seznamem v paměti: get(i) -> (snímek, maska)."""

    def __init__(self, frames: list[np.ndarray], masks: list[np.ndarray] | None = None):
        if not frames:
            raise ValueError(tr("Prázdný stack – žádné snímky ke zpracování."))
        self.frames = frames
        self.n = len(frames)
        self.shape = frames[0].shape[:2]
        ones = np.ones(self.shape, np.float32)
        self.masks = masks if masks is not None else [ones] * self.n

    def get(self, i: int) -> tuple[np.ndarray, np.ndarray]:
        return self.frames[i], self.masks[i]

    def get_rows(self, i: int, ya: int, yb: int) -> tuple[np.ndarray, np.ndarray]:
        return self.frames[i][ya:yb], self.masks[i][ya:yb]
