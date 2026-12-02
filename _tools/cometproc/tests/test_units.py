"""Unit tests: comet detection, star matching guided by the comet, the path fit, the ephemeris."""
import datetime as dt
import math
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cometproc import comet, ephem  # noqa: E402
from cometproc import register as reg  # noqa: E402
from tests.synthetic_check import SAMPLE_HORIZONS  # noqa: E402


def _field(rng, h=400, w=600, comet_at=(300.0, 200.0), comet_amp=400.0, star_amp=0.0, star_at=(120.0, 100.0)):
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    img = rng.normal(200.0, 4.0, (h, w))
    if comet_amp:
        r = np.hypot(xx - comet_at[0], yy - comet_at[1])
        img += comet_amp * 3.0 / (r + 3.0)                      # coma: ~1/r
    if star_amp:
        r = np.hypot(xx - star_at[0], yy - star_at[1])
        img += star_amp * np.exp(-0.5 * (r / 1.2) ** 2) + 0.05 * star_amp * (2.0 / (r + 2.0)) ** 3  # star + glare
    return img.astype(np.float32)


def test_detect_finds_coma_not_star():
    rng = np.random.default_rng(3)
    img = _field(rng, star_amp=30000.0)
    d = comet.detect(img)
    assert d["found"] and not d["star_like"]
    assert math.hypot(d["x"] - 300, d["y"] - 200) < 2.0
    assert d["slope"] > comet.STAR_SLOPE


def test_detect_flags_lone_bright_star():
    rng = np.random.default_rng(4)
    img = _field(rng, comet_amp=0.0, star_amp=40000.0, star_at=(300.0, 200.0))
    d = comet.detect(img)
    assert (not d["found"]) or d["star_like"]


def _trailed(img, length, angle_deg):
    """Smear an image along a line (a trailed exposure)."""
    from scipy import ndimage
    k = np.zeros((int(length) * 2 + 3,) * 2)
    c = k.shape[0] // 2
    for t in np.linspace(-length / 2, length / 2, int(length * 3)):
        k[int(round(c + t * math.sin(math.radians(angle_deg)))), int(round(c + t * math.cos(math.radians(angle_deg))))] += 1
    return ndimage.convolve(img, k / k.sum())


def _source(seed, kind, amp, length, angle_deg=75.0, tail=0.0):
    from scipy import ndimage
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:400, 0:400].astype(np.float64)
    r = np.hypot(xx - 200, yy - 200)
    if kind == "star":
        img = amp * np.exp(-0.5 * (r / 1.2) ** 2) + 0.1 * amp * (2 / (r + 2)) ** 2.5
    else:
        a = math.radians(30)
        along = (xx - 200) * math.cos(a) + (yy - 200) * math.sin(a)
        perp = -(xx - 200) * math.sin(a) + (yy - 200) * math.cos(a)
        img = amp * 10 / (r + 1.5) * np.exp(-r / 12.0) + tail * amp * 2 * (along > 0) * \
            np.exp(-perp ** 2 / (2 * (2 + 0.08 * np.clip(along, 0, None)) ** 2)) * np.exp(-np.clip(along, 0, None) / 100)
        img = ndimage.gaussian_filter(img, 1.2)
    img = _trailed(img, length, angle_deg) if length else img
    return (img + 100 + rng.normal(0, 5, img.shape)).astype(np.float32)


def test_trailed_star_is_star_like():
    """A trailed star whose small halo fades like a coma: narrow across its trail."""
    img = _source(67, "star", 600.0, 26)
    d = comet.detect(img)
    assert d["found"] and d["star_like"] and d["cross"] < comet.CROSS_MIN
    old = comet.CROSS_MIN
    try:                                       # without the check it passed for a coma
        comet.CROSS_MIN = -1.0
        assert not comet.detect(img)["star_like"]
    finally:
        comet.CROSS_MIN = old


@pytest.mark.parametrize("amp,length,angle", [(8.0, 0, 0.0), (8.0, 12, 30.0), (12.0, 0, 0.0)])
def test_small_faint_comet_stays_comet_like(amp, length, angle):
    """A small, faint coma elongated by its tail (and trailing) is checked across its long axis,
    and passes: a coma is extended every way."""
    d = comet.detect(_source(3, "comet", amp, length, angle, tail=1.0))
    assert d["found"] and not d["star_like"]
    assert math.isfinite(d["cross"]) and d["cross"] >= comet.CROSS_MIN
def test_guided_shift_cache_not_stale():
    """Star lists made and freed one after another (as when nights follow each other in one run)
    can get the same id: the cached FFT of an earlier list must not be used for a later one."""
    wrong = 0
    for i in range(40):
        rng = np.random.default_rng(i)
        x, y = rng.uniform(20, 580, 60), rng.uniform(20, 380, 60)
        src = reg._st({"x": x.tolist(), "y": y.tolist(), "peak": [100.0] * 60, "count": 60})
        dst = reg._st({"x": (x + 7).tolist(), "y": (y - 4).tolist(), "peak": [100.0] * 60, "count": 60})
        m, n, rms = reg.guided_shift(src, dst, (400, 600), np.array([7.0, -4.0]), 30, 3.0, 3)
        wrong += not (m is not None and abs(m[0, 2] - 7) < 0.5 and abs(m[1, 2] + 4) < 0.5)
        del src, dst
    assert wrong == 0


def _stars(rng, n=40, shape=(800, 1200)):
    xy = np.column_stack([rng.uniform(20, shape[1] - 20, n), rng.uniform(20, shape[0] - 20, n)])
    return xy, rng.uniform(20, 300, n)


def _st(xy, peak):
    return {"x": xy[:, 0].copy(), "y": xy[:, 1].copy(), "peak": peak.copy(), "count": len(xy)}


@pytest.mark.parametrize("rot", [0.0, 3.0])
def test_guided_shift_recovers_motion(rot):
    rng = np.random.default_rng(5)
    shape = (800, 1200)
    xy, pk = _stars(rng, shape=shape)
    c = np.array([600.0, 400.0])
    th = math.radians(rot)
    A = np.array([[math.cos(th), -math.sin(th)], [math.sin(th), math.cos(th)]])
    d = np.array([37.3, -21.6])
    xy2 = (xy - c) @ A.T + c + d + rng.normal(0, 0.1, xy.shape)
    inside = (xy2[:, 0] > 5) & (xy2[:, 0] < shape[1] - 5) & (xy2[:, 1] > 5) & (xy2[:, 1] < shape[0] - 5)
    src, dst = _st(xy, pk), _st(xy2[inside], pk[inside])
    reg._FFT_CACHE.clear()
    rots = (0.0,) if rot == 0 else tuple(np.arange(-6, 6.01, 1.5))
    m, pairs, rms = reg.guided_shift(src, dst, shape, d + np.array([5.0, -4.0]), 25.0, 3.0, 4, centre=c,
                                     rotations=rots)
    assert m is not None and pairs >= 0.8 * inside.sum()
    test = np.array([[100.0, 100.0], [1100.0, 700.0]])
    want = (test - c) @ A.T + c + d
    got = test @ m[:, :2].T + m[:, 2]
    assert np.max(np.hypot(*(got - want).T)) < 0.5
    assert rms < 0.5


def test_phase_shift_translation():
    rng = np.random.default_rng(6)
    shape = (600, 900)
    xy, pk = _stars(rng, 30, shape)
    d = np.array([-14.2, 9.7])
    src, dst = _st(xy, pk), _st(xy + d, pk)
    m, pairs, _ = reg.phase_shift(src, dst, shape, 3.0, 4)
    assert m is not None and pairs >= 25
    assert np.allclose(m[:, 2], d, atol=0.2)


def test_fit_track_rejects_outliers():
    rng = np.random.default_rng(7)
    t = np.linspace(0, 60, 40)
    xy = np.column_stack([100 + 0.8 * t + 0.002 * t ** 2, 50 - 0.3 * t]) + rng.normal(0, 0.2, (40, 2))
    xy[[5, 22]] += [[15, -9], [-20, 12]]                          # two frames on wrong stars
    cx, cy, use, deg = reg.fit_track(t, xy, 2, 3.0)
    assert not use[5] and not use[22] and use.sum() == 38
    assert abs(np.polyval(np.polyder(cx), 30) - (0.8 + 0.004 * 30)) < 0.02
    assert deg == 2


def test_drop_sensor_artifacts():
    rng = np.random.default_rng(8)
    st, paths = {}, []
    for i in range(12):
        xy, pk = _stars(rng, 20)
        xy = np.vstack([xy, [[333.0, 444.0]]])                    # a warm pixel in every frame
        st[f"f{i}"] = _st(xy, np.append(pk, 50))
        paths.append(f"f{i}")
    assert reg.drop_sensor_artifacts(st, paths) >= 12
    assert all(not np.any(np.hypot(st[p]["x"] - 333, st[p]["y"] - 444) < 0.5) for p in paths)


def test_ephemeris_table_and_interpolation():
    rows = ephem.parse(SAMPLE_HORIZONS)
    assert len(rows) == 2 and rows[0]["time"].tzinfo is not None
    mid = rows[0]["time"] + (rows[1]["time"] - rows[0]["time"]) / 2
    r = ephem.at(rows, mid)
    assert r["ra"] == pytest.approx((rows[0]["ra"] + rows[1]["ra"]) / 2, abs=1e-6)
    mo = ephem.motion({"ra_rate": 60.0, "dec_rate": 0.0})
    assert mo["speed_arcsec_min"] == pytest.approx(1.0) and mo["pa_deg"] == pytest.approx(90.0)
    assert ephem.designation_from_name("C-2023 A3 Tsuchinshan-ATLAS") == "C/2023 A3"
    assert ephem.designation_from_name("Orion Nebula") is None
    u = ephem.to_utc(dt.datetime(2023, 1, 20, 21, 0), "America/New_York")
    assert u.hour == 2 and u.day == 21
