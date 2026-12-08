"""deepskyproc runs end to end on synthetic nights (an astronomy camera's FITS and a DSLR's raws), and
what it stacks is the sky the generator says it drew: the stars where the reference frame's known offset
and rotation put them, and the same picture once the noise is smoothed away. No internet (made-up stars)."""
import json
import math
import os
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

DEV = Path(__file__).resolve().parents[1]
TOOLS = DEV.parent
sys.path.insert(0, str(DEV))
import synthetic_night as S  # noqa: E402

NIGHTS = {
    "fits": dict(camera="ZWO ASI2600MC Pro", optic="Sky-Watcher Esprit 100ED", clouds=1, trails=1, rotation=1.5),
    "dslr": dict(camera="Canon EOS 4000D", optic="Sky-Watcher Evostar 72ED", trails=1),
}


def run_deepskyproc(out: Path) -> str:
    """deepskyproc in auto: it matches the night's gear setup itself."""
    env = dict(os.environ, ASTRO_GEAR=str(out / "synthetic_gear.json"))
    cmd = [sys.executable, "-m", "deepskyproc", "run", "--root", str(out / "library"), "--workers", "1"]
    r = subprocess.run(cmd, cwd=TOOLS / "deepskyproc", env=env, capture_output=True, text=True, timeout=600)
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-3000:]
    return r.stdout + r.stderr


@pytest.mark.parametrize("kind", sorted(NIGHTS))
def test_deepskyproc_stacks_the_sky_the_generator_drew(tmp_path, kind):
    from astrocore import readers as R
    from scipy import ndimage
    n = S.Night(**NIGHTS[kind], random_stars=True, frames=6, darks=3, flats=3, bias=3, seed=11)
    t = S.make_night(n, tmp_path)
    assert t["first_light_measured"]["stars"] >= 20
    log = run_deepskyproc(tmp_path)
    assert "Done." in log
    # the gear: FITS frames carry the telescope's focal length (FOCALLEN) and match the setup by it (#55);
    # DNG raws from a camera on a telescope carry none and match the camera's locked setup
    gear = json.loads(next((tmp_path / "library" / "_processed").rglob("gear.json")).read_text())
    (group,) = gear["groups"].values()
    assert group["setup"] == t["setup"]["name"] and group["mismatches"] == [] and gear["mismatches"] == []
    assert group["how"] == ("telescope focal length" if kind == "fits" else "camera locked")
    ref = re.search(r"(\d+) frames aligned to (Light_\d+\.\w+)", log)
    assert ref and int(ref.group(1)) >= 5, log[-2000:]
    stack = next((tmp_path / "library" / "_processed").rglob("stacks/*/stack.fits"))
    assert list((tmp_path / "library" / "_processed").rglob("finished/*.fits"))
    img, _ = R.read_fits_data(stack)
    green = np.asarray(img[1], float)

    fr = next(f for f in t["frames"] if f["file"] == ref.group(2))
    p = t["pointing"]
    pt = S.Pointing(p["ra"], p["dec"], p["scale_arcsec_px"], p["angle_deg"], p["width"], p["height"])
    move = {"dx": fr["dx"], "dy": fr["dy"], "rot": fr["rot_deg"]}

    # the stars: centroids within a third of a pixel of where the truth puts them
    stars = sorted(t["stars"], key=lambda s: -s["e_s"][1])[:40]
    xs, ys = S.transform(np.array([s["x"] for s in stars]), np.array([s["y"] for s in stars]), move, pt)
    errs = []
    for x, y in zip(xs, ys, strict=True):
        if not (10 < x < pt.w - 10 and 10 < y < pt.h - 10):
            continue
        x0, y0 = int(round(x)), int(round(y))
        cut = green[y0 - 4:y0 + 5, x0 - 4:x0 + 5]
        cut = np.clip(cut - np.median(green[y0 - 9:y0 + 10, x0 - 9:x0 + 10]), 0, None)
        if cut.sum() <= 0:
            continue
        yy, xx = np.mgrid[-4:5, -4:5]
        errs.append(math.hypot((cut * xx).sum() / cut.sum() + x0 - x, (cut * yy).sum() / cut.sum() + y0 - y))
    assert len(errs) >= 10 and float(np.median(errs)) < 0.3, errs

    # the picture: the truth sky, seen from the reference frame, matches the smoothed stack (gain, sky
    # level and any leftover gradient fitted away)
    sky, _ = R.read_fits_data(next((tmp_path / "truth").rglob("sky.fits")))
    want = S.warp_object(np.asarray(sky, np.float32), move, pt)[1]
    m = 12
    g = ndimage.gaussian_filter(green, 2)[m:-m, m:-m]
    w = ndimage.gaussian_filter(want, 2)[m:-m, m:-m]
    yy, xx = np.mgrid[0:g.shape[0], 0:g.shape[1]]
    a = np.column_stack([w.ravel(), np.ones(w.size), xx.ravel(), yy.ravel()])
    coef, *_ = np.linalg.lstsq(a, g.ravel(), rcond=None)
    corr = np.corrcoef(w.ravel(), g.ravel() - a[:, 1:] @ coef[1:])[0, 1]
    assert coef[0] > 0 and corr > 0.5, corr

