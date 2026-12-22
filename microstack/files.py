"""Načítání a ukládání snímků (8/16 bit). Uvnitř vždy float32 RGB v rozsahu 0..1."""
from __future__ import annotations

import re
from pathlib import Path

import cv2
import numpy as np
import tifffile

from .atomic import atomic_target
from .i18n import tr
from .memory import require

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
IMG_EXT = {".tif", ".tiff", ".png", ".jpg", ".jpeg", ".bmp"}
SAVE_EXT = {".tif", ".tiff", ".png", ".jpg", ".jpeg"}
# Největší povolený snímek (400 Mpx). Program počítá s float32 RGB (12 B na pixel), takže dřívější
# limit 1 Gpx by dovolil až 12 GB na jediný snímek.
MAX_PIXELS = 400_000_000
THUMB_MAX_PIXELS = 150_000_000   # větší snímky se pro miniaturu nenačítají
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
        raise ValueError(tr("Prázdný stack – žádné snímky ke zpracování."))
    shape = frames[0].shape
    for i, f in enumerate(frames):
        if f.shape != shape:
            label = names[i] if names else f"#{i}"
            raise ValueError(
                tr("Snímek {0} má rozměr {1}, očekáváno {2}.",
                   label,
                   f.shape[:2],
                   shape[:2]))


def _as_rgb(arr: np.ndarray, path: Path) -> np.ndarray:
    arr = np.squeeze(arr)
    if arr.ndim == 3 and arr.shape[0] in (3, 4) and arr.shape[-1] not in (3, 4):
        arr = np.moveaxis(arr, 0, -1)
    if arr.ndim == 3 and arr.shape[2] == 2:        # šedá + alfa (stejně jako _read_raster)
        arr = arr[..., 0]
    if arr.ndim == 2:
        arr = np.repeat(arr[..., None], 3, axis=2)
    if arr.ndim != 3 or arr.shape[2] not in (3, 4):
        raise ValueError(tr("{0}: nepodporovaný tvar {1} (vícestránkové a multikanálové "
                            "TIFFy zatím nejsou podporovány).",
                            path.name,
                            arr.shape))
    if arr.shape[0] * arr.shape[1] > MAX_PIXELS:
        raise ValueError(tr("{0}: obraz je větší než {1} Mpx.",
                            path.name,
                            MAX_PIXELS // 1_000_000))
    return arr[..., :3]


def _to_float(arr: np.ndarray, path: Path) -> tuple[np.ndarray, int]:
    if arr.dtype == np.uint16:
        return arr.astype(np.float32) / 65535.0, 16
    if arr.dtype == np.uint8:
        return arr.astype(np.float32) / 255.0, 8
    if arr.dtype.kind == "f":
        out = np.nan_to_num(arr.astype(np.float32), nan=0.0)
        return np.clip(out, 0.0, 1.0), 16
    raise ValueError(tr("{0}: nepodporovaný datový typ {1}.",
                        path.name,
                        arr.dtype))


def _estimate_bytes(elements: int, channels: int, itemsize: int, floating: bool) -> int:
    """Odhad paměti při načtení: surová data + (u plného načtení) float32 RGB."""
    pixels = elements // max(channels, 1)
    raw = elements * itemsize
    return raw + 4 * 3 * pixels if floating else raw * 2


def _read_tiff(path: Path, floating: bool = True, max_pixels: int = MAX_PIXELS) -> np.ndarray:
    """Přečte TIFF; velikost se ověří z hlavičky dřív, než se alokuje paměť."""
    try:
        with tifffile.TiffFile(str(path)) as tf:
            if not tf.series:
                raise OSError(tr("{0}: TIFF neobsahuje žádný obraz.",
                                 path.name))
            series = tf.series[0]
            elements = int(np.prod(series.shape, dtype=np.float64))
            channels = next((c for c in (series.shape[-1], series.shape[0])
                             if len(series.shape) == 3 and c in (3, 4)), 1)
            if elements // channels > max_pixels:
                raise ValueError(tr("{0}: obraz je větší než povolený limit ({1} Mpx).",
                                    path.name,
                                    max_pixels // 1_000_000))
            require(_estimate_bytes(elements, channels, series.dtype.itemsize, floating),
                    tr("načtení snímku {0}", path.name))
            if series.keyframe.photometric == tifffile.PHOTOMETRIC.SEPARATED:
                raise ValueError(tr("{0}: TIFF v barevném prostoru CMYK není podporován "
                                    "(převeďte ho na RGB).",
                                    path.name))
            return tf.asarray()
    except tifffile.TiffFileError as exc:       # dědí z ValueError nebo Exception podle verze
        raise OSError(tr("{0}: poškozený nebo nepodporovaný TIFF ({1}).",
                         path.name,
                         exc)) from exc
    except (ValueError, MemoryError, OSError):
        raise
    except Exception as exc:  # noqa: BLE001 – tifffile vyhazuje řadu typů výjimek
        raise OSError(tr("{0}: poškozený nebo nepodporovaný TIFF ({1}).",
                         path.name,
                         exc)) from exc


_PNG_CHANNELS = {0: 1, 2: 3, 3: 3, 4: 2, 6: 4}      # barevný typ PNG -> počet kanálů


_JPEG_SOF = frozenset(range(0xC0, 0xD0)) - {0xC4, 0xC8, 0xCC}


def _jpeg_size(data: np.ndarray) -> tuple[int, int] | None:
    """(šířka, výška) ze značky SOF bez dekódování obrazu."""
    i, n = 2, data.size
    while i + 9 <= n:
        if data[i] != 0xFF:
            return None
        marker = int(data[i + 1])
        if marker == 0xFF:                              # výplňový bajt
            i += 1
        elif marker == 0x01 or 0xD0 <= marker <= 0xD8:  # značky bez délky
            i += 2
        elif marker in _JPEG_SOF:
            return (int.from_bytes(bytes(data[i + 7:i + 9]), "big"),
                    int.from_bytes(bytes(data[i + 5:i + 7]), "big"))
        else:
            i += 2 + int.from_bytes(bytes(data[i + 2:i + 4]), "big")
    return None


def _header_size(data: np.ndarray) -> tuple[int, int, int, int] | None:
    """(šířka, výška, kanály, bajtů na kanál) z hlavičky PNG, BMP nebo JPEG; jinak None."""
    if bytes(data[:8]) == PNG_SIGNATURE and data.size >= 24:
        width = int.from_bytes(bytes(data[16:20]), "big")
        height = int.from_bytes(bytes(data[20:24]), "big")
        depth = int(data[24]) if data.size > 24 else 8
        channels = _PNG_CHANNELS.get(int(data[25]) if data.size > 25 else 2, 3)
        return width, height, channels, max(depth // 8, 1)
    if bytes(data[:2]) == b"BM" and data.size >= 26:
        if int.from_bytes(bytes(data[14:18]), "little") == 12:       # starý formát OS/2
            return (int.from_bytes(bytes(data[18:20]), "little"),
                    int.from_bytes(bytes(data[20:22]), "little"), 3, 1)
        return (abs(int.from_bytes(bytes(data[18:22]), "little", signed=True)),
                abs(int.from_bytes(bytes(data[22:26]), "little", signed=True)), 3, 1)
    if bytes(data[:2]) == b"\xff\xd8":
        size = _jpeg_size(data)
        return (*size, 3, 1) if size else None
    return None


def _read_raster(path: Path, floating: bool = True, max_pixels: int = MAX_PIXELS) -> np.ndarray:
    # imdecode místo imread: imread na Windows neumí cesty s diakritikou
    data = np.fromfile(str(path), dtype=np.uint8)
    header = _header_size(data)
    if header is not None:          # rozměr se ověří dřív, než dekodér alokuje paměť
        width, height, channels, itemsize = header
        if width * height > max_pixels:
            raise ValueError(tr("{0}: obraz je větší než povolený limit ({1} Mpx).",
                                path.name,
                                max_pixels // 1_000_000))
        require(_estimate_bytes(width * height * channels, channels, itemsize, floating),
                tr("načtení snímku {0}", path.name))
    arr = cv2.imdecode(data, cv2.IMREAD_UNCHANGED)
    if arr is None:
        raise OSError(tr("Nelze dekódovat {0} (poškozený nebo nepodporovaný soubor).",
                         path.name))
    if arr.ndim == 3:
        channels = arr.shape[2]
        if channels == 2:                      # šedá + alfa
            arr = arr[..., 0]
        elif channels in (3, 4):
            arr = cv2.cvtColor(np.ascontiguousarray(arr[..., :3]), cv2.COLOR_BGR2RGB)
        else:
            raise ValueError(tr("{0}: nepodporovaný počet kanálů ({1}).",
                                path.name,
                                channels))
    return arr


def load_image(path: str | Path, scale: float = 1.0, *, max_side: int | None = None,
               max_pixels: int | None = None) -> tuple[np.ndarray, int]:
    """Vrátí (float32 RGB 0..1, původní bitová hloubka).

    `max_side` = náhled: obraz se zmenší už v původním datovém typu (bez obří float32 kopie)
    a nad THUMB_MAX_PIXELS se nenačítá vůbec."""
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(path)
    if path.stat().st_size > MAX_FILE_BYTES:
        raise ValueError(tr("{0}: soubor přesahuje limit {1} B.",
                            path.name,
                            MAX_FILE_BYTES))
    if not 0 < scale <= 1:
        raise ValueError(tr("scale musí být v intervalu (0, 1]."))
    preview = max_side is not None
    limit = max_pixels or (THUMB_MAX_PIXELS if preview else MAX_PIXELS)
    if path.suffix.lower() in (".tif", ".tiff"):
        arr = _read_tiff(path, floating=not preview, max_pixels=limit)
    else:
        arr = _read_raster(path, floating=not preview, max_pixels=limit)
    rgb = _as_rgb(arr, path)
    if preview and max(rgb.shape[:2]) > max_side:
        k = max_side / max(rgb.shape[:2])
        rgb = cv2.resize(rgb, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
    img, bits = _to_float(rgb, path)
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
        raise ValueError(tr("Nepodporovaná přípona {0!r} (povoleno: {1}).",
                            suffix,
                            sorted(SAVE_EXT)))
    if bits not in (8, 16):
        raise ValueError(tr("bits musí být 8 nebo 16."))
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
                raise OSError(tr("Kódování {0} selhalo.",
                                 suffix))
            buf.tofile(str(tmp))
