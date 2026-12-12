"""Načítání a ukládání snímků (8/16 bit). Uvnitř vždy float32 RGB v rozsahu 0..1."""
from __future__ import annotations

import re
from pathlib import Path

import cv2
import numpy as np
import tifffile

from .atomic import atomic_target

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
IMG_EXT = {".tif", ".tiff", ".png", ".jpg", ".jpeg", ".bmp"}
SAVE_EXT = {".tif", ".tiff", ".png", ".jpg", ".jpeg"}
MAX_PIXELS = 1_000_000_000  # ochrana proti poškozeným / záměrně obřím souborům
MAX_FILE_BYTES = 8 * 1024**3  # delší soubory se vůbec nečtou (8 GiB)


def natural_key(p) -> list:
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", str(p))]


def safe_name(name: str) -> str:
    """Název vhodný pro soubor (žádné lomítka, '..', řídicí znaky); diakritika zůstává."""
    cleaned = re.sub(r"[^\w.\-]+", "_", name).strip("._")
    return cleaned or "unnamed"


def list_images(folder: str | Path) -> list[Path]:
    files = [p for p in Path(folder).iterdir()
             if p.is_file() and p.suffix.lower() in IMG_EXT]
    return sorted(files, key=natural_key)


def check_frames(frames: list[np.ndarray], names: list | None = None) -> None:
    """Ověří, že stack není prázdný a všechny snímky mají stejný rozměr."""
    if not frames:
        raise ValueError("Prázdný stack – žádné snímky ke zpracování.")
    shape = frames[0].shape
    for i, f in enumerate(frames):
        if f.shape != shape:
            label = names[i] if names else f"#{i}"
            raise ValueError(
                f"Snímek {label} má rozměr {f.shape[:2]}, očekáváno {shape[:2]}.")


def _as_rgb(arr: np.ndarray, path: Path) -> np.ndarray:
    arr = np.squeeze(arr)
    if arr.ndim == 3 and arr.shape[0] in (3, 4) and arr.shape[-1] not in (3, 4):
        arr = np.moveaxis(arr, 0, -1)
    if arr.ndim == 3 and arr.shape[2] == 2:        # šedá + alfa (stejně jako _read_raster)
        arr = arr[..., 0]
    if arr.ndim == 2:
        arr = np.repeat(arr[..., None], 3, axis=2)
    if arr.ndim != 3 or arr.shape[2] not in (3, 4):
        raise ValueError(f"{path.name}: nepodporovaný tvar {arr.shape} "
                         "(vícestránkové a multikanálové TIFFy zatím nejsou podporovány).")
    if arr.shape[0] * arr.shape[1] > MAX_PIXELS:
        raise ValueError(f"{path.name}: obraz je větší než {MAX_PIXELS} pixelů.")
    return arr[..., :3]


def _to_float(arr: np.ndarray, path: Path) -> tuple[np.ndarray, int]:
    if arr.dtype == np.uint16:
        return arr.astype(np.float32) / 65535.0, 16
    if arr.dtype == np.uint8:
        return arr.astype(np.float32) / 255.0, 8
    if arr.dtype.kind == "f":
        out = np.nan_to_num(arr.astype(np.float32), nan=0.0)
        return np.clip(out, 0.0, 1.0), 16
    raise ValueError(f"{path.name}: nepodporovaný datový typ {arr.dtype}.")


def _read_tiff(path: Path) -> np.ndarray:
    """Přečte TIFF; velikost se ověří z hlavičky dřív, než se alokuje paměť."""
    try:
        with tifffile.TiffFile(str(path)) as tf:
            if not tf.series:
                raise OSError(f"{path.name}: TIFF neobsahuje žádný obraz.")
            if float(np.prod(tf.series[0].shape, dtype=np.float64)) > 3 * MAX_PIXELS:
                raise ValueError(f"{path.name}: obraz je větší než povolený limit.")
            if tf.pages[0].photometric == tifffile.PHOTOMETRIC.SEPARATED:
                raise ValueError(f"{path.name}: TIFF v barevném prostoru CMYK není podporován "
                                 "(převeďte ho na RGB).")
            return tf.asarray()
    except tifffile.TiffFileError as exc:       # dědí z ValueError nebo Exception podle verze
        raise OSError(f"{path.name}: poškozený nebo nepodporovaný TIFF ({exc}).") from exc
    except (ValueError, MemoryError, OSError):
        raise
    except Exception as exc:  # noqa: BLE001 – tifffile vyhazuje řadu typů výjimek
        raise OSError(f"{path.name}: poškozený nebo nepodporovaný TIFF ({exc}).") from exc


def _read_raster(path: Path) -> np.ndarray:
    # imdecode místo imread: imread na Windows neumí cesty s diakritikou
    data = np.fromfile(str(path), dtype=np.uint8)
    if bytes(data[:8]) == PNG_SIGNATURE and data.size >= 24:
        width = int.from_bytes(bytes(data[16:20]), "big")
        height = int.from_bytes(bytes(data[20:24]), "big")
        if width * height > MAX_PIXELS:
            raise ValueError(f"{path.name}: obraz je větší než {MAX_PIXELS} pixelů.")
    arr = cv2.imdecode(data, cv2.IMREAD_UNCHANGED)
    if arr is None:
        raise OSError(f"Nelze dekódovat {path.name} (poškozený nebo nepodporovaný soubor).")
    if arr.ndim == 3:
        channels = arr.shape[2]
        if channels == 2:                      # šedá + alfa
            arr = arr[..., 0]
        elif channels in (3, 4):
            arr = cv2.cvtColor(np.ascontiguousarray(arr[..., :3]), cv2.COLOR_BGR2RGB)
        else:
            raise ValueError(f"{path.name}: nepodporovaný počet kanálů ({channels}).")
    return arr


def load_image(path: str | Path, scale: float = 1.0) -> tuple[np.ndarray, int]:
    """Vrátí (float32 RGB 0..1, původní bitová hloubka)."""
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(path)
    if path.stat().st_size > MAX_FILE_BYTES:
        raise ValueError(f"{path.name}: soubor přesahuje limit {MAX_FILE_BYTES} B.")
    if not 0 < scale <= 1:
        raise ValueError("scale musí být v intervalu (0, 1].")
    arr = _read_tiff(path) if path.suffix.lower() in (".tif", ".tiff") else _read_raster(path)
    img, bits = _to_float(_as_rgb(arr, path), path)
    if scale != 1.0:
        img = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    return np.ascontiguousarray(img), bits


def save_image(path: str | Path, img: np.ndarray, bits: int = 16,
               jpeg_quality: int = 95, dpi: int | None = None) -> None:
    """Uloží atomicky (zápis do .part a přejmenování) – přerušení nezanechá poškozený soubor.

    dpi se zapisuje jen do TIFF (PNG a JPG ho v této verzi nenesou).
    """
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix not in SAVE_EXT:
        raise ValueError(f"Nepodporovaná přípona {suffix!r} (povoleno: {sorted(SAVE_EXT)}).")
    if bits not in (8, 16):
        raise ValueError("bits musí být 8 nebo 16.")
    if suffix in (".jpg", ".jpeg"):
        bits = 8
    if img.ndim == 3 and img.shape[2] == 1:
        img = img[..., 0]
    if img.dtype == np.uint16:
        out = (img if bits == 16
               else ((img.astype(np.uint32) * 255 + 32767) // 65535).astype(np.uint8))
    elif img.dtype == np.uint8:
        out = img if bits == 8 else img.astype(np.uint16) * 257
    else:
        img = np.clip(img, 0, 1)
        if bits == 16:
            out = (img * 65535 + 0.5).astype(np.uint16)
        else:
            out = (img * 255 + 0.5).astype(np.uint8)
    with atomic_target(path) as tmp:
        if suffix in (".tif", ".tiff"):
            extra = {"resolution": (dpi, dpi), "resolutionunit": "INCH"} if dpi else {}
            tifffile.imwrite(str(tmp), out, compression="zlib",
                             photometric="rgb" if out.ndim == 3 else "minisblack",
                             bigtiff=out.nbytes > 2**32 - 2**20, **extra)
        else:
            if out.ndim == 3:
                out = cv2.cvtColor(out, cv2.COLOR_RGB2BGR)
            params = [cv2.IMWRITE_JPEG_QUALITY, jpeg_quality] if suffix != ".png" else []
            ok, buf = cv2.imencode(suffix, out, params)
            if not ok:
                raise OSError(f"Kódování {suffix} selhalo.")
            buf.tofile(str(tmp))
