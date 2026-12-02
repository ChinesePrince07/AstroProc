"""astrocore.mosaic: mosaics. Synthetic throughout: a cratered Moon-like disc, a close-up of
surface texture with no limb, and a sparse star field, each cut into overlapping panels with small
rotations, sub-pixel shifts, their own gain, offset and gradient, and noise."""
from __future__ import annotations

import datetime as dt
import math
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from astrocore import mosaic  # noqa: E402


def _moon(size=520, r=220, seed=3):
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    t = cv2.GaussianBlur(rng.normal(0, 1, (size, size)).astype(np.float32), (0, 0), 2.0)
    t /= t.std()
    for _ in range(60):                                       # craters: a floor and a rim
        cx, cy, rr = rng.uniform(0, size), rng.uniform(0, size), rng.uniform(4, 20)
        d = np.hypot(xx - cx, yy - cy)
        t -= 1.5 * np.exp(-(d / rr) ** 2) - np.exp(-((d - rr) / 2.5) ** 2)
    disc = np.hypot(xx - size / 2, yy - size / 2) < r
    img = np.where(disc, 0.55 + 0.05 * t, 0.02).astype(np.float32)
    return cv2.GaussianBlur(img, (0, 0), 1.0), r


def _surface(size=520, seed=5):
    rng = np.random.default_rng(seed)
    t = cv2.GaussianBlur(rng.normal(0, 1, (size, size)).astype(np.float32), (0, 0), 1.6)
    t += 0.6 * cv2.GaussianBlur(rng.normal(0, 1, (size, size)).astype(np.float32), (0, 0), 8.0) * 4
    return (0.5 + 0.04 * t / t.std()).astype(np.float32)


def _stars(size=520, n=260, seed=9):
    rng = np.random.default_rng(seed)
    img = np.full((size, size), 0.05, np.float32)
    ys, xs = rng.uniform(0, size, n), rng.uniform(0, size, n)
    fl = rng.pareto(1.5, n) * 0.05 + 0.03
    for x, y, f in zip(xs, ys, fl, strict=True):
        ix, iy = int(x), int(y)
        if 0 <= ix < size and 0 <= iy < size:
            img[iy, ix] += f
    return cv2.GaussianBlur(img, (0, 0), 1.3) * 9


def _cut(truth, grid=(3, 3), ps=200, step=150, rot_deg=0.6, jitter=5.0, brightness=True, noise=0.003,
         seed=7, colour=False):
    """Panels of truth with their true poses (x_truth = R(theta) x_panel + t)."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:ps, 0:ps].astype(np.float32)
    panels, poses = [], []
    for gy in range(grid[0]):
        for gx in range(grid[1]):
            th = math.radians(rng.uniform(-rot_deg, rot_deg))
            tx = 10 + gx * step + rng.uniform(-jitter, jitter)
            ty = 10 + gy * step + rng.uniform(-jitter, jitter)
            c, s = math.cos(th), math.sin(th)
            X = (c * xx - s * yy + tx).astype(np.float32)
            Y = (s * xx + c * yy + ty).astype(np.float32)
            p = cv2.remap(truth, X, Y, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT)
            if brightness:
                g, o = rng.uniform(0.85, 1.15), rng.uniform(-0.02, 0.03)
                gu, gv = rng.uniform(-0.02, 0.02, 2)
                p = p * g + o + gu * (xx / ps - 0.5) + gv * (yy / ps - 0.5)
            p = p + rng.normal(0, noise, p.shape)
            if colour:
                p = np.stack([p * 0.8, p, p * 1.1 + 0.01], axis=2)
            panels.append(p.astype(np.float32))
            poses.append((th, tx, ty))
    return panels, poses


def _rel_errors(rec, true, pt=(100.0, 100.0)):
    """Each panel's centre in panel 0's frame, recovered against true (px)."""
    xc = np.array(pt)

    def to0(P, k):
        return mosaic._rot(-P[0][0]) @ (mosaic._rot(P[k][0]) @ xc + np.array(P[k][1:]) - np.array(P[0][1:]))

    return [None if rec[k] is None else float(np.hypot(*(to0(rec, k) - to0(true, k)))) for k in range(len(true))]


def _against_truth(res, truth, true0):
    """The mosaic against the truth sampled on its grid (through panel 0), after the best linear
    brightness fit (the reference panel keeps its own gain, offset and gradient): rms."""
    th_r, xr, yr = res.poses[0]
    th_t, xt, yt = true0
    H, W = res.mask.shape
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float64)
    c, s = math.cos(-th_r), math.sin(-th_r)
    px, py = c * (xx - xr) - s * (yy - yr), s * (xx - xr) + c * (yy - yr)       # panel 0's pixels
    c, s = math.cos(th_t), math.sin(th_t)
    X, Y = c * px - s * py + xt, s * px + c * py + yt
    ref = cv2.remap(truth, X.astype(np.float32), Y.astype(np.float32), cv2.INTER_CUBIC)
    inside = (X > 3) & (Y > 3) & (X < truth.shape[1] - 4) & (Y < truth.shape[0] - 4)
    m = cv2.erode(res.mask.astype(np.uint8), np.ones((9, 9), np.uint8)).astype(bool) & inside
    img = res.image if res.image.ndim == 2 else res.image[..., 1]
    A = np.c_[ref[m], np.ones(m.sum()), xx[m] / W, yy[m] / H]
    coef, *_ = np.linalg.lstsq(A, img[m], rcond=None)
    return float(np.sqrt(np.mean((img[m] - A @ coef) ** 2)))


@pytest.fixture(scope="module")
def moon_case():
    truth, r = _moon()
    panels, poses = _cut(truth)
    return truth, r, panels, poses


def test_moon_poses_seams_and_disc(moon_case):
    truth, r, panels, poses = moon_case
    res = mosaic.assemble(panels, brightness="gradient", expected_r_px=r)
    rep = res.report
    assert rep["left_out"] == [] and all(p["used"] for p in rep["panels"])
    err = _rel_errors(res.poses, poses)
    assert max(err) < 0.3, err
    assert rep["rms_px"] < 0.2
    # every panel's angle, against panel 0's
    for k, (q, t) in enumerate(zip(res.poses, poses, strict=True)):
        assert abs(math.degrees((q[0] - res.poses[0][0]) - (t[0] - poses[0][0]))) < 0.1, k
    # the seams: there before, gone after
    before = max(s["step_before"] for s in rep["seams"])
    after = max(s["step"] for s in rep["seams"])
    assert before > 0.03 and after < 0.01, (before, after)
    assert rep["seams_flagged"] == []
    d = rep["disc"]
    assert d["ok"] and d["within"] and abs(d["ratio"] - 1) < 0.005 and d["disc_covered"] > 0.999


def test_moon_against_truth(moon_case):
    truth, _r, panels, poses = moon_case
    good = mosaic.assemble(panels, brightness="gradient")
    raw = mosaic.assemble(panels, brightness="none", blend_method="feather")
    e_good, e_raw = _against_truth(good, truth, poses[0]), _against_truth(raw, truth, poses[0])
    assert e_good < 0.006 and e_good < 0.5 * e_raw, (e_good, e_raw)


def test_feather_and_multiband_agree(moon_case):
    _truth, _r, panels, _poses = moon_case
    a = mosaic.assemble(panels, blend_method="feather")
    b = mosaic.assemble(panels, blend_method="multiband")
    assert a.image.shape == b.image.shape
    m = cv2.erode((a.mask & b.mask).astype(np.uint8), np.ones((9, 9), np.uint8)).astype(bool)
    assert float(np.median(np.abs(a.image[m] - b.image[m]))) < 0.004


def test_disc_check_flags_a_wrong_scale(moon_case):
    _truth, r, panels, _poses = moon_case
    res = mosaic.assemble(panels, expected_r_px=r * 1.05)
    assert res.report["disc"]["ok"] and not res.report["disc"]["within"]
    assert "ephemeris" in res.report["disc"]["reason"]


def test_expected_radius_px():
    t = dt.datetime(2024, 4, 8, 18, 0, tzinfo=dt.timezone.utc)
    r, how = mosaic.expected_radius_px("moon", t, 1.0)
    assert 880 < r < 1010 and "geocentric" in how            # the Moon's radius, ~15-17 arcmin
    r2, _ = mosaic.expected_radius_px("sun", t, 2.0)
    assert 470 < r2 < 490                                      # the Sun's, ~16 arcmin at 2"/px


def test_closeup_surface_with_no_limb():
    truth = _surface()
    panels, poses = _cut(truth, grid=(2, 3), seed=12)
    res = mosaic.assemble(panels, brightness="gradient")
    assert res.report["left_out"] == []
    assert max(_rel_errors(res.poses, poses)) < 0.3
    assert max(s["step"] for s in res.report["seams"]) < 0.01


def test_star_field():
    truth = _stars()
    panels, poses = _cut(truth, grid=(2, 2), step=140, rot_deg=0.3, noise=0.004, seed=21)
    res = mosaic.assemble(panels, brightness="gain_offset")
    assert res.report["left_out"] == []
    assert max(_rel_errors(res.poses, poses)) < 0.3


def test_translation_only():
    truth, _r = _moon()
    panels, poses = _cut(truth, grid=(2, 2), rot_deg=0.0, seed=4)
    res = mosaic.assemble(panels, rotate=False)
    assert all(q[0] == 0.0 for q in res.poses)
    assert max(_rel_errors(res.poses, poses)) < 0.2


def test_a_panel_that_overlaps_nothing(moon_case):
    _truth, _r, panels, _poses = moon_case
    rng = np.random.default_rng(1)
    stray = cv2.GaussianBlur(rng.normal(0.4, 0.05, (200, 200)).astype(np.float32), (0, 0), 1.5)
    res = mosaic.assemble(list(panels[:4]) + [stray])
    assert [L["panel"] for L in res.report["left_out"]] == [4]
    assert res.poses[4] is None and not res.report["panels"][4]["used"]
    assert "overlaps no other panel" in res.report["left_out"][0]["reason"]


def test_hints_for_repetitive_texture():
    """A grating (period 24 px) with faint texture on it fools the search (each pair lands a few
    periods off); the hints, 8 px off, keep each pair in its own place."""
    size = 520
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    rng = np.random.default_rng(2)
    faint = cv2.GaussianBlur(rng.normal(0, 1, (size, size)).astype(np.float32), (0, 0), 2.0)
    truth = (0.5 + 0.1 * np.sin(2 * np.pi * xx / 24) * np.sin(2 * np.pi * yy / 24)
             + 0.004 * faint / faint.std()).astype(np.float32)
    panels, poses = _cut(truth, grid=(2, 2), rot_deg=0.0, brightness=False, seed=3)
    hints = [(t[1] + rng.uniform(-8, 8), t[2] + rng.uniform(-8, 8)) for t in poses]
    res = mosaic.assemble(panels, hints=hints, hint_tol=10, rotate=False)
    assert res.report["left_out"] == []
    assert max(_rel_errors(res.poses, poses)) < 0.5


def test_colour_panels_and_weights(moon_case):
    truth, _r, _panels, _poses = moon_case
    panels, poses = _cut(truth, grid=(2, 2), colour=True, seed=8)
    weights = [np.ones(p.shape[:2], np.float32) for p in panels]
    weights[1][:, :] = 0.5
    res = mosaic.assemble(panels, weights=weights, brightness="gain_offset")
    assert res.image.shape[2] == 3 and res.image.dtype == np.float32
    assert max(_rel_errors(res.poses, poses)) < 0.3
    gains = res.report["panels"][1]["brightness"]["gain"]
    assert len(gains) == 3
    assert max(s["step"] for s in res.report["seams"]) < 0.01


def test_masks_and_coverage(moon_case):
    _truth, _r, panels, _poses = moon_case
    four = [panels[k] for k in (0, 1, 3, 4)]                   # a 2x2 block of the 3x3
    masks = [np.ones(p.shape, bool) for p in four]
    masks[0][:, :20] = False                                    # a ragged edge on panel 0
    res = mosaic.assemble(four, masks=masks)
    assert res.coverage.max() == 4 and res.coverage.dtype == np.uint16
    assert (res.mask == (res.coverage > 0)).all()
    assert (res.image[~res.mask] == 0).all()


def test_a_bad_pair_is_dropped():
    pairs = [{"i": 0, "j": 1, "theta": 0.0, "tx": 100.0, "ty": 0.0, "ncc": 0.9, "overlap_px": 5000},
             {"i": 1, "j": 2, "theta": 0.0, "tx": 0.0, "ty": 100.0, "ncc": 0.9, "overlap_px": 5000},
             {"i": 0, "j": 2, "theta": 0.0, "tx": 100.0, "ty": 100.0, "ncc": 0.9, "overlap_px": 5000},
             {"i": 0, "j": 3, "theta": 0.0, "tx": 0.0, "ty": 100.0, "ncc": 0.9, "overlap_px": 5000},
             {"i": 2, "j": 3, "theta": 0.0, "tx": -100.0, "ty": 0.0, "ncc": 0.9, "overlap_px": 5000},
             {"i": 1, "j": 3, "theta": 0.0, "tx": -60.0, "ty": 100.0, "ncc": 0.4, "overlap_px": 3000}]
    sol = mosaic.solve_poses(4, pairs)
    assert [(p["i"], p["j"]) for p in sol["dropped"]] == [(1, 3)]
    assert sol["rms_px"] < 1e-6
    assert np.allclose(sol["poses"][3][1:], (0.0, 100.0))


def test_one_panel_and_bad_input():
    p = np.random.default_rng(0).random((50, 60)).astype(np.float32)
    res = mosaic.assemble([p], brightness="gain_offset")
    assert res.image.shape == (50, 60) and np.allclose(res.image[res.mask], p[res.mask], atol=1e-5)
    with pytest.raises(ValueError):
        mosaic.assemble([p, np.zeros((50, 60, 3), np.float32)])
    with pytest.raises(ValueError):
        mosaic.assemble([p], masks=[np.ones((10, 10), bool)])
    with pytest.raises(ValueError):
        mosaic.assemble([])
