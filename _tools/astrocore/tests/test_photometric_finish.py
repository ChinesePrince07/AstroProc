"""Photometric colour calibration and the annotated chart, through the whole finish step.

A synthetic star field around M42 (2"/px), its stars coloured as Gaia says (BP-RP), then seen
through a camera that makes red 0.7x and blue 1.3x too strong/weak. ASTAP and VizieR are
stood in for (the plate solve returns the true WCS; the catalogue is the true star list). The
finish must find gains that undo the cast, draw a chart with M 42 on it, and write the WCS
into the FITS file."""
import copy
import json
import math
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from astrocore import defaults, finish, gaia, photocolour, platesolve, render, skycat  # noqa: E402
from astrocore.events import Reporter  # noqa: E402
from astrocore.platesolve import WCS  # noqa: E402

H, W, S = 700, 1050, 2.0 / 3600            # pixels, degrees per pixel
CAST = np.array([0.7, 1.0, 1.3])           # camera's error: red too weak, blue too strong


def make_field(seed=3, n=320):
    rng = np.random.default_rng(seed)
    m42 = skycat.find("M42")
    wcs = WCS(m42.ra, m42.dec, W / 2 + 0.5, H / 2 + 0.5, [[-S, 0.0], [0.0, -S]])
    xs, ys = rng.uniform(15, W - 15, n), rng.uniform(15, H - 15, n)
    g = rng.uniform(8.5, 13.5, n)
    bprp = rng.uniform(0.1, 2.2, n)
    rd = wcs.pix2world(np.column_stack([xs, ys]))
    cat = [{"ra": float(r), "dec": float(d), "g": float(gg), "bprp": float(c), "v": float("nan")}
           for (r, d), gg, c in zip(rd, g, bprp, strict=True)]
    true = photocolour.expected_ratios(bprp, 5800.0)            # R/G, B/G as they should look
    img = np.full((H, W, 3), 0.02, np.float32)
    yy, xx = np.mgrid[0:H, 0:W]
    sig = 1.6
    for x, y, gg, (rg, bg) in zip(xs, ys, g, true, strict=True):
        amp = 0.6 * 10 ** (-0.4 * (gg - 8.5))
        x0, x1, y0, y1 = int(x) - 8, int(x) + 9, int(y) - 8, int(y) + 9
        psf = np.exp(-((xx[y0:y1, x0:x1] - x) ** 2 + (yy[y0:y1, x0:x1] - y) ** 2) / (2 * sig * sig))
        for k, c in enumerate((rg, 1.0, bg)):
            img[y0:y1, x0:x1, k] += amp * c * CAST[k] * psf
    img += rng.normal(0, 0.0008, img.shape).astype(np.float32)
    return img, wcs, cat


@pytest.fixture(scope="module")
def finished(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("finish")
    img, wcs, cat = make_field()
    src = tmp / "combined_float32.tif"
    render.write_float(src, img)
    settings = copy.deepcopy(defaults.DEFAULTS)
    settings["finish"]["looks"] = ["natural"]
    settings["finish"]["denoise"] = 0.5
    settings["finish"]["crop"] = "none"          # the stand-in solve knows the uncropped picture
    calls = {}

    def fake_solve(lum, settings_, library, workdir, scale, ra, dec, reporter=None, name=""):
        calls["hint"] = (scale, ra, dec)
        return wcs, "solved"

    def fake_fetch(ra, dec, radius, mag_limit, cache_dir, timeout_s=60):
        calls["fetch"] = (ra, dec, radius, mag_limit)
        return {"ok": True, "stars": cat, "source": "synthetic"}
    old = platesolve.solve_picture, gaia.fetch_catalog
    platesolve.solve_picture, gaia.fetch_catalog = fake_solve, fake_fetch
    try:
        out = tmp / "finished"
        res = finish.finish_one(src, out, settings, Reporter("test"), None, object_name="M42 - Great Orion Nebula",
                                scale_hint=2.0)
    finally:
        platesolve.solve_picture, gaia.fetch_catalog = old
    return out, res, calls


def test_gains_undo_the_cast(finished):
    out, res, calls = finished
    rep = json.loads((out / "report.json").read_text())
    bal = rep["colour"]["balance"]
    assert bal["source"] == "photometric"
    g = rep["colour"]["star_gains"]
    assert g[0] == pytest.approx(1 / CAST[0], rel=0.04)
    assert g[2] == pytest.approx(1 / CAST[2], rel=0.04)
    assert bal["stars"] >= 50
    assert bal["colour_slope"] == pytest.approx(1.0, abs=0.15)
    assert (out / "colour_calibration.jpg").exists()


def test_solve_hints_from_folder_name_and_stacks(finished):
    _, _, calls = finished
    scale, ra, dec = calls["hint"]
    assert scale == 2.0
    assert ra == pytest.approx(83.82, abs=0.05) and dec == pytest.approx(-5.39, abs=0.05)
    assert calls["fetch"][3] == 16.0                 # a 0.23 deg^2 field: Gaia stars to G 16
    assert calls["fetch"][2] == pytest.approx(math.hypot(W, H) / 2 * S, rel=0.05)


def test_chart_and_wcs(finished):
    out, res, _ = finished
    rep = json.loads((out / "report.json").read_text())
    assert (out / "chart.jpg").exists()
    names = [o["name"] for o in rep["chart"]["objects"]]
    assert "M 42" in names
    assert rep["plate_solve"]["scale_arcsec_px"] == pytest.approx(2.0, rel=1e-3)
    assert rep["plate_solve"]["mirrored"] is False
    from astrocore.readers import read_fits_header
    hdr, _ = read_fits_header(out / "linear_calibrated.fits")
    assert hdr["CTYPE1"] == "RA---TAN" and hdr["CD1_1"] == pytest.approx(-S)


def test_falls_back_without_a_solve(tmp_path):
    img, wcs, cat = make_field(seed=4, n=200)
    src = tmp_path / "combined_float32.tif"
    render.write_float(src, img)
    settings = copy.deepcopy(defaults.DEFAULTS)
    settings["finish"]["looks"] = ["natural"]
    settings["platesolve"]["enabled"] = False
    finish.finish_one(src, tmp_path / "f", settings, Reporter("test"), None, object_name="M42")
    rep = json.loads((tmp_path / "f" / "report.json").read_text())
    assert rep["colour"]["balance"]["source"] in ("image", "equipment")
    assert rep["plate_solve"]["status"] == "not solved"
    assert not (tmp_path / "f" / "chart.jpg").exists()


def test_teff_and_expected_colours():
    assert gaia.teff_from_bprp(0.82) == pytest.approx(5690, abs=60)
    assert gaia.teff_from_bprp(0.0) == pytest.approx(10220, abs=150)
    e = photocolour.expected_ratios(np.array([0.0, 0.82, 2.0]), 5800.0)
    assert e[0, 1] > 1 > e[2, 1]                      # hot star bluer than white, cool star redder
    assert e[1] == pytest.approx([1.0, 1.0], abs=0.05)  # a Sun-like star is about white
