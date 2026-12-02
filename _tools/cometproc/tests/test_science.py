"""Science outputs: orbit propagation, the dust-tail model, Gaia-based photometry, Afρ, parsers."""
import datetime as dt
import math
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cometproc import ephem, science  # noqa: E402
from astrocore.platesolve import WCS  # noqa: E402

MU = science.K ** 2
UTC = dt.timezone.utc


def test_kepler_circular_and_hyperbolic():
    r0, v0 = np.array([1.0, 0, 0]), np.array([0, science.K, 0])
    year = 2 * math.pi / science.K
    r, v = science.kepler(r0, v0, year / 4, MU)
    assert np.allclose(r, [0, 1, 0], atol=1e-9)
    r, v = science.kepler(r0, v0, year, MU)
    assert np.allclose(r, r0, atol=1e-9) and np.allclose(v, v0, atol=1e-11)
    # hyperbolic: energy is kept, and going back undoes going forward
    v1 = np.array([0, 2.0 * science.K, 0.3 * science.K])
    r2, v2 = science.kepler(r0, v1, 40.0, MU)
    e0 = v1 @ v1 / 2 - MU / 1.0
    e2 = v2 @ v2 / 2 - MU / np.linalg.norm(r2)
    assert e2 == pytest.approx(e0, rel=1e-9)
    r3, _ = science.kepler(r2, v2, -40.0, MU)
    assert np.allclose(r3, r0, atol=1e-9)
    # no gravity: a straight line
    r4, _ = science.kepler(r0, v1, 10.0, 0.0)
    assert np.allclose(r4, r0 + 10 * v1)


def _orbit_rows(t_obs, days=60):
    """A comet on an inclined, eccentric orbit, sampled every 6 h before t_obs."""
    r0, v0 = np.array([0.8, 0.6, 0.3]), np.array([-0.012, 0.010, 0.006])
    rows = []
    for k in range(int(days * 4) + 2):
        t = t_obs - dt.timedelta(hours=6 * k)
        r, v = science.kepler(r0, v0, -0.25 * k, MU)
        rows.append({"time": t, "r": tuple(r), "v": tuple(v)})
    earth = {"time": t_obs, "r": (-0.5, 0.75, 0.32), "v": (-0.015, -0.009, -0.004)}
    return rows, earth


def test_tail_model_geometry():
    t_obs = dt.datetime(2023, 2, 1, 3, 0, tzinfo=UTC)
    rows, earth = _orbit_rows(t_obs)
    tm = science.tail_model(rows, earth, t_obs, [0.0, 0.1, 1.0], [1, 5, 10], 60)
    # beta 0: the grains stay with the comet
    assert max(math.hypot(*o) for o in tm["syndynes"][0.0]) < 1.0
    # a young, strongly pushed grain lies straight away from the Sun on the sky
    rc = np.array(rows[0]["r"])
    re = np.array(earth["r"])
    ra0, de0 = science.radec(rc - re)
    anti = science._offset(*science.radec(rc * 1.001 - re), ra0, de0)
    pa_anti = math.degrees(math.atan2(anti[0], anti[1])) % 360
    o = tm["syndynes"][1.0][4]                            # released 1 day before
    pa = math.degrees(math.atan2(o[0], o[1])) % 360
    assert abs((pa - pa_anti + 180) % 360 - 180) < 10
    # older and lighter grains are further away
    d = [math.hypot(*p) for p in tm["syndynes"][1.0][1:]]
    assert d[-1] > d[3] > 0
    assert set(tm["synchrones"]) == {1.0, 5.0, 10.0}
    assert tm["delta_au"] == pytest.approx(np.linalg.norm(rc - re), rel=1e-6)


def _sky(seed=3):
    rng = np.random.default_rng(seed)
    h, w = 800, 1200
    s = 2.0 / 3600
    wcs = WCS(150.0, 30.0, 601, 401, [[-s, 0], [0, -s]])
    xs, ys = rng.uniform(30, w - 30, 80), rng.uniform(30, h - 30, 80)
    vmag = rng.uniform(9, 14, 80)
    zp = 25.0
    yy, xx = np.mgrid[0:h, 0:w]
    img = rng.normal(100.0, 2.0, (h, w))
    for x, y, v in zip(xs, ys, vmag, strict=True):
        f = 10 ** (0.4 * (zp - v))
        x0, x1, y0, y1 = int(x) - 12, int(x) + 13, int(y) - 12, int(y) + 13
        g = np.exp(-((xx[y0:y1, x0:x1] - x) ** 2 + (yy[y0:y1, x0:x1] - y) ** 2) / (2 * 1.5 ** 2)) / (2 * math.pi * 1.5 ** 2)
        img[y0:y1, x0:x1] += f * g
    cat = []
    for x, y, v in zip(xs, ys, vmag, strict=True):
        ra, dec = wcs.pix2world([x, y])[0]
        bprp = 0.8
        g = v + (-0.02704 + 0.01424 * bprp - 0.2156 * bprp ** 2 + 0.01426 * bprp ** 3)
        cat.append({"ra": ra, "dec": dec, "g": g, "bprp": bprp, "v": science.gaia_v(g, bprp)})
    return img, wcs, cat, zp


def test_zero_point_from_catalog():
    img, wcs, cat, zp = _sky()
    valid = np.ones(img.shape, bool)
    r = science.zero_point(img, valid, None, wcs, cat)
    assert r["ok"] and r["n"] >= 30
    # an aperture of 2 FWHM holds ~99.9% of a Gaussian star
    assert r["zp"] == pytest.approx(zp, abs=0.02)


def test_comet_fluxes_with_holes():
    h, w = 600, 600
    yy, xx = np.mgrid[0:h, 0:w]
    x, y = 300.3, 299.6
    rr = np.hypot(xx - x, yy - y)
    coma = 500.0 / (rr + 1.0) * (rr < 60)
    img = coma + 50.0
    use = np.ones((h, w), bool)
    use[310:318, 280:300] = False                          # a star left out
    img[~use] = 0.0
    res = science.comet_fluxes(img, use, x, y, [20.0, 40.0])
    want = [float(coma[rr <= 20].sum()), float(coma[rr <= 40].sum())]
    assert res["ok"] and res["sky"] == pytest.approx(50.0, abs=1e-6)
    for a, wv in zip(res["apertures"], want, strict=True):
        assert a["flux"] == pytest.approx(wv, rel=0.01)


def test_afrho():
    v = science.afrho(10.0, 1.0, 1.0, 10000)
    assert v == pytest.approx(4 * (science.AU_CM) ** 2 * 10 ** (0.4 * (-36.76)) / 1e9, rel=1e-9)
    assert 1500 < v < 2000
    assert science.afrho(10.0, 1.0, 1.0, 20000) == pytest.approx(v / 2)
    assert science.afrho(9.0, 1.0, 1.0, 10000) == pytest.approx(v * 10 ** 0.4)


def test_gaia_v_and_vizier_parse():
    assert science.gaia_v(10.0, 0.82) == pytest.approx(10.0 + 0.1526, abs=0.002)
    text = "\n".join([
        "#", "# VizieR Astronomical Server", "#Title: Gaia DR3",
        "RA_ICRS\tDE_ICRS\tGmag\tBP-RP", "deg\tdeg\tmag\tmag", "-----------\t-----------\t-------\t-------",
        "150.00123\t+30.00456\t12.345\t0.812", "150.10000\t+29.90000\t14.000\t", ""])
    rows = science.parse_vizier(text)
    assert len(rows) == 2 and rows[0]["g"] == 12.345 and math.isnan(rows[1]["v"])


def test_parse_vectors():
    text = """header
$$SOE
2459976.625000000, A.D. 2023-Feb-01 03:00:00.0000,  1.10000E+00, -2.0E-01,  9.0E-01,  1.0E-02, 2.0E-03, -3.0E-03,
$$EOE
"""
    rows = ephem.parse_vectors(text)
    assert len(rows) == 1 and rows[0]["r"] == (1.1, -0.2, 0.9)
    assert rows[0]["time"].replace(microsecond=0) == dt.datetime(2023, 2, 1, 3, 0, tzinfo=UTC)
