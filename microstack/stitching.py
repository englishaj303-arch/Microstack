"""Sešití proostřených dlaždic do mozaiky (OpenCV Stitcher, režim SCANS)."""
from __future__ import annotations

import cv2
import numpy as np

from .i18n import tr


class StitchError(RuntimeError):
    pass


_STATUS = {
    cv2.Stitcher_ERR_NEED_MORE_IMGS:
        "Málo snímků nebo nenalezen dostatek shodných bodů mezi dlaždicemi.",
    cv2.Stitcher_ERR_HOMOGRAPHY_EST_FAIL:
        "Selhal odhad transformace (dlaždice se nepřekrývají nebo mají málo textury).",
    cv2.Stitcher_ERR_CAMERA_PARAMS_ADJUST_FAIL: "Selhalo doladění parametrů.",
}


def stitch_tiles(tiles: list[np.ndarray], mode: str = "scans",
                 confidence: float = 0.3) -> np.ndarray:
    """Vstup float32 RGB 0..1, výstup float32 RGB 0..1.

    POZOR: registrace i skládání probíhá v 8 bitech (omezení cv2.Stitcher).
    """
    if not tiles:
        raise ValueError(tr("Žádné dlaždice k sešití."))
    for i, t in enumerate(tiles):
        if t.ndim != 3 or t.shape[2] != 3:
            raise ValueError(tr("Dlaždice #{0} musí být RGB pole (h, w, 3), je {1}.",
                                i,
                                t.shape))
    if len(tiles) == 1:
        return tiles[0]
    if mode not in ("scans", "panorama"):
        raise ValueError(tr("mode musí být 'scans' nebo 'panorama'."))
    imgs = [cv2.cvtColor((np.clip(t, 0, 1) * 255 + 0.5).astype(np.uint8), cv2.COLOR_RGB2BGR)
            for t in tiles]
    st = cv2.Stitcher_create(cv2.Stitcher_SCANS if mode == "scans" else cv2.Stitcher_PANORAMA)
    st.setPanoConfidenceThresh(confidence)
    st.setWaveCorrection(False)
    try:
        status, pano = st.stitch(imgs)
    except cv2.error as exc:
        raise StitchError(tr("OpenCV Stitcher selhal: {0}", exc)) from exc
    if status != cv2.Stitcher_OK:
        known = _STATUS.get(status)
        raise StitchError(tr(known) if known else tr("Stitcher status {0}", status))
    return cv2.cvtColor(pano, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
