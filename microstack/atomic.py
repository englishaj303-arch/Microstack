"""Atomický zápis souborů: zapisuje se do unikátního dočasného souboru ve stejné složce
a po úspěchu se přejmenuje; při chybě se dočasný soubor smaže."""
from __future__ import annotations

import os
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def atomic_target(path: str | Path) -> Iterator[Path]:
    """Vrací cestu k dočasnému souboru; po opuštění bloku bez chyby nahradí cílový soubor.

    Název dočasného souboru je unikátní (mkstemp), takže souběžné zápisy do stejného cíle
    si navzájem nepřepisují rozpracovaná data.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=path.name + ".", suffix=".part", dir=path.parent)
    os.close(fd)
    tmp = Path(name)
    os.chmod(tmp, 0o644)                  # mkstemp vytváří 0600; výsledek má mít běžná práva
    try:
        yield tmp
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
