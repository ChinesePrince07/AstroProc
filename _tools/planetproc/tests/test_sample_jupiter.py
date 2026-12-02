"""planetproc on the sample library's Jupiter (sample_data/library): the finished picture shows the
belts as horizontal bands, and no bright rim with a dark ring inside it at the limb (the
old sample had almost no fine detail, so the fit sharpened it hard and the limb rang into circles).

`python -m pytest tests/test_sample_jupiter.py`. About 2 s.
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np
import pytest
from scipy.signal import find_peaks

HERE = Path(__file__).resolve().parent
TOOL = HERE.parent
SAMPLES = TOOL.parent / "sample_data"
SER = SAMPLES / "library" / "Jupiter" / "2026-01-10" / "2026-01-10-0300_0_.ser"


def _finish(out: Path) -> np.ndarray:
    """Run planetproc on the sample capture with the sample's gear and site; the finished picture's
    luminance, 0-1."""
    env = dict(os.environ, ASTRO_GEAR=str(SAMPLES / "sample_gear.json"),
               ASTRO_SITE=str(SAMPLES / "sample_site.json"), PYTHONUTF8="1")
    subprocess.run([sys.executable, str(TOOL / "planetproc_main.py"), "file", str(SER), "--out", str(out),
                    "--overwrite"], check=True, capture_output=True, env=env, cwd=str(TOOL))
    img = cv2.imread(str(out / "final.tif"), cv2.IMREAD_UNCHANGED).astype(np.float64)
    lum = img.mean(axis=2) if img.ndim == 3 else img
    return lum / lum.max()


def _measure(lum: np.ndarray) -> dict:
    """{"belts": dark belts across the middle of the disc, "horizontal": how much more the brightness
    changes down the disc than across it, "rim": the brightest ring in the outer 25 % of the radius
    against the disc's middle (limb darkening keeps a clean limb below 1)}."""
    ys, xs = np.nonzero(lum > 0.15)
    cy, cx = ys.mean(), xs.mean()
    r = 0.5 * max(np.ptp(xs), np.ptp(ys))
    h = int(0.45 * r)
    box = lum[int(cy - h):int(cy + h), int(cx - h):int(cx + h)]
    rows = box.mean(axis=1)
    belts, _ = find_peaks(-rows / rows.mean(), prominence=0.15)
    yy, xx = np.mgrid[0:lum.shape[0], 0:lum.shape[1]]
    rr = np.hypot(yy - cy, xx - cx) / r
    prof = [lum[(rr >= a) & (rr < a + 0.05)].mean() for a in np.arange(0, 1.0, 0.05)]
    return {"belts": len(belts), "horizontal": rows.std() / box.mean(axis=0).std(),
            "rim": max(prof[15:]) / float(np.median(prof[4:12]))}


def test_sample_jupiter_has_horizontal_belts_and_no_limb_rings():
    if not SER.is_file():                     # a tools folder without the sample library
        pytest.skip("no sample library")
    with tempfile.TemporaryDirectory() as tmp:
        m = _measure(_finish(Path(tmp) / "out"))
    assert m["belts"] >= 2, m                 # the two equatorial belts at least
    assert m["horizontal"] > 5, m
    assert m["rim"] < 1.15, m                 # the old sample: 1.54


