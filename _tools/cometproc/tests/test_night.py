"""locate's alignment steps on their own (night.py), from made-up measurements: no images.

A night of 14 comet frames over 65 minutes, on a mount that drifts and turns the field slightly,
with a re-centring after frame 7; the comet moves 0.6 half-res px per minute against the stars.
One frame has no stars at all (cloud). The choice of the comet's star system is tested on its own
(made-up systems), and so is a known weakness: frames of an unrelated field (a bright star used
for focusing) can be joined to the comet's by a chance match of a few stars.
"""
import copy
import datetime as dt
import math
import os
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cometproc.config import DEFAULTS  # noqa: E402  (first: cometproc finds astrocore)
from cometproc.night import Night  # noqa: E402
from cometproc.register import chance_limit, guided_trials  # noqa: E402
from astrocore import stars as _stars  # noqa: E402

SHAPE = (1600, 2400)                        # full-res sensor; measurements are half-res (800 x 1200)
T0 = dt.datetime(2023, 2, 15, 2, 0, 0)
V = np.array([0.6, -0.25])                  # comet against the stars, half-res px per minute
C0 = np.array([600.0, 400.0])               # comet on the reference (first) frame's stars at t = 0


class _Rep:
    def __init__(self):
        self.messages = []

    def progress(self, *a, **k):
        pass

    def info(self, m):
        self.messages.append(m)

    def warning(self, m):
        self.messages.append(m)


def _frame_transform(i: int, zoom: float = 0.0) -> np.ndarray:
    """Sky (the first frame's stars) -> frame i, half-res px: drift, a slow turn, a re-centring;
    zoom: the focal length grows by this fraction per frame (e.g. spacing that slips)."""
    th = math.radians(0.02 * i)
    a = (1 + zoom * i) * np.array([[math.cos(th), -math.sin(th)], [math.sin(th), math.cos(th)]])
    t = np.array([1.5 * i, -0.8 * i]) + (np.array([-60.0, 35.0]) if i >= 8 else 0.0)
    return np.hstack([a, t[:, None]])


def _measurement(path, xy_sky, flux, m, comet_xy, count=None):
    xy = _stars.apply(m, xy_sky)
    keep = (xy[:, 0] > 10) & (xy[:, 0] < 1190) & (xy[:, 1] > 10) & (xy[:, 1] < 790)
    xy, fl = xy[keep], flux[keep]
    if count == 0:
        xy, fl = xy[:0], fl[:0]
    n = len(xy)
    stars = {"x": xy[:, 0].tolist(), "y": xy[:, 1].tolist(), "flux": fl.tolist(), "peak": (fl / 10).tolist(),
             "fwhm": [2.2] * n, "elong": [1.05] * n, "sat": [False] * n, "count": n}
    return {"path": path, "ok": True, "group": "g", "shape": list(SHAPE),
            "comet": {"x": float(comet_xy[0]), "y": float(comet_xy[1]), "r_half": 4.0, "r_coma": 30.0,
                      "r_bright": 8.0, "fwhm": 5.0, "elong": 1.1, "peak": 1.0, "peak_snr": 50.0, "r_sat": 0.0},
            "profile": [float(100 / (r + 3)) for r in range(60)], "stars": stars,
            "bg": [0.01] * 3, "noise": [0.001] * 3, "noise8": [0.0005] * 3, "dark_k": 1.0}


def make_night(seed=7, focus_frames=False, zoom=0.0):
    rng = np.random.default_rng(seed)
    sky = np.column_stack([rng.uniform(-100, 1300, 160), rng.uniform(-100, 900, 160)])
    flux = rng.uniform(50, 2000, 160)
    other = np.column_stack([rng.uniform(0, 1200, 120), rng.uniform(0, 800, 120)])   # the focus star's field
    oflux = rng.uniform(50, 2000, 120)
    res, meta, truth = {}, {}, {}

    def add(path, t_min, m_res, exp=60.0):
        res[path] = m_res
        ts = (T0 + dt.timedelta(minutes=t_min) - dt.timedelta(seconds=exp / 2)).isoformat()
        meta[path] = {"path": path, "group": "g", "timestamp": ts, "exposure_s": str(exp)}
    for j in range(4 if focus_frames else 0):                  # focusing on a bright star, before the comet
        t = -30.0 + 3 * j
        m = np.hstack([np.eye(2), np.array([[2.0 * j], [1.0 * j]])])
        add(f"focus_{j}.cr2", t, _measurement(f"focus_{j}.cr2", other, oflux, m, _stars.apply(m, [[700.0, 300.0]])[0]))
    for i in range(14):
        t = 5.0 * i
        m = _frame_transform(i, zoom)
        comet_frame = _stars.apply(m, (C0 + V * t)[None])[0]
        p = f"comet_{i:02d}.cr2"
        add(p, t, _measurement(p, sky, flux, m, comet_frame, count=0 if i == 10 else None))
        truth[p] = m
    return res, meta, truth


def run_steps(res, meta):
    settings = copy.deepcopy(DEFAULTS)
    good = [p for p in res if res[p]["ok"]]
    n = Night(res, meta, good, {}, settings, _Rep())
    batches, link = n.batches()
    systems = n.star_systems(n.batch_info(batches, link))
    main_s = n.comet_system(systems)
    al = n.alignment(main_s)
    track, resid, rot_fit, have = n.comet_path(al)
    return n, systems, main_s, al, track, resid, have


@pytest.fixture(scope="module")
def night():
    res, meta, truth = make_night()
    return (*run_steps(res, meta), truth)


def test_one_star_system_across_the_recentring(night):
    n, systems, main_s, al, track, resid, have, truth = night
    assert len(main_s["frames"]) == 13                         # all but the starless frame
    assert not n.failed


def test_comet_system_leaves_out_a_slow_object():
    """The fastest system against its stars is the comet's; a clearly slower one (a planet or a
    star used for aiming) is left out with a note, a too-short one is kept."""
    res, meta, _ = make_night()
    n = Night(res, meta, list(res), {}, copy.deepcopy(DEFAULTS), _Rep())
    fr = sorted(res)
    comet = {"frames": fr[:10], "speed": 1.3, "span": 45.0, "rms": 0.2, "batches": [0]}
    planet = {"frames": fr[10:13], "speed": 0.05, "span": 10.0, "rms": 0.2, "batches": [1]}
    short = {"frames": fr[13:], "speed": 0.0, "span": 0.0, "rms": None, "batches": [2]}
    main_s = n.comet_system([planet, comet, short])
    assert main_s is comet
    assert planet.get("not_comet") and not short.get("not_comet")
    assert set(n.failed) == set(fr[10:13]) and all(w.startswith("not the comet") for w in n.failed.values())
    assert set(n.good) == set(fr) - set(fr[10:13])


# Each field takes about 5 s. The quick suite (run_all_tests.py --quick, which sets
# ASTRO_TESTS_QUICK, as on every push) tries two of them, seeds 2 and 7, each with three chance
# joins to turn down; the full suite and a plain pytest run try all eight.
UNRELATED_SEEDS = (2, 7) if os.environ.get("ASTRO_TESTS_QUICK") else range(1, 9)


@pytest.mark.parametrize("seed", UNRELATED_SEEDS)
def test_unrelated_field_not_joined(seed):
    """Frames of a focus star's field, half an hour before the comet's, share a few stars with the
    comet's field by chance somewhere in the wide search between them: not enough to join."""
    res, meta, _ = make_night(seed=seed, focus_frames=True)
    n = Night(res, meta, list(res), {}, copy.deepcopy(DEFAULTS), _Rep())
    batches, link = n.batches()
    assert not any(p.startswith("comet_") != q.startswith("comet_") for p, (q, m, k) in link.items())
    systems = n.star_systems(n.batch_info(batches, link))
    assert not any({f[:5] for f in sd["frames"]} == {"comet", "focus"} for sd in systems)
    assert max(len(sd["frames"]) for sd in systems) == 13      # the comet's frames still one system
    assert all({p[:5], q[:5]} == {"comet", "focus"} for p, q in map(sorted, n.chance_rejected))


def test_chance_limit_scales_with_density_and_search():
    """A sparse field needs only a few stars; a dense one searched far needs many; a real
    match of the same dense field has far more than its limit."""
    rng = np.random.default_rng(3)
    shape, r, eye = (800, 1200), 3.0, np.hstack([np.eye(2), np.zeros((2, 1))])
    sparse = np.column_stack([rng.uniform(0, 1200, 8), rng.uniform(0, 800, 8)])
    dense = np.column_stack([rng.uniform(0, 1200, 150), rng.uniform(0, 800, 150)])
    other = np.column_stack([rng.uniform(0, 1200, 150), rng.uniform(0, 800, 150)])
    n, need_sparse = chance_limit(sparse, sparse, eye, shape, r, guided_trials(400, r))
    assert n == 8 and need_sparse <= 3
    _, need_near = chance_limit(dense, dense, eye, shape, r, guided_trials(20, r))
    n, need_far = chance_limit(dense, dense, eye, shape, r, guided_trials(400, r))
    assert need_near < need_far <= 15 and n == 150
    n_other, _ = chance_limit(other, dense, eye, shape, r, guided_trials(400, r))
    assert n_other < need_far


def test_star_alignment_matches_truth(night):
    """Each frame's star transform maps its stars onto the reference frame's within 0.05 px."""
    n, systems, main_s, al, track, resid, have, truth = night
    ref_m = truth[al.ref]
    probe = np.array([[100.0, 100.0], [1100.0, 120.0], [600.0, 700.0], [300.0, 450.0]])   # reference px
    sky = _stars.apply(np.linalg.inv(np.vstack([ref_m, [0, 0, 1]]))[:2], probe)
    for p, m_true in truth.items():
        if p == "comet_10.cr2":
            continue
        in_frame = _stars.apply(m_true, sky)
        back = _stars.apply(np.asarray(al.star_m[p]), in_frame)
        assert np.abs(back - probe).max() < 0.05, (p, np.abs(back - probe).max())


def test_starless_frame_aligned_from_the_path(night):
    n, systems, main_s, al, track, resid, have, truth = night
    assert al.method["comet_10.cr2"] == "path"
    assert al.nmatch["comet_10.cr2"] == 0


def test_comet_path_and_motion(night):
    """The comet's path against the stars and its speed on the reference frame (full-res px/min)."""
    n, systems, main_s, al, track, resid, have, truth = night
    assert track is not None
    assert max(v for p, v in resid.items()) < 0.1
    mo = n.motion(al, track, have)
    a_ref = truth[al.ref][:, :2]
    v_ref = 2 * (a_ref @ V)                                    # the comet's velocity on the reference frame
    assert mo["vx_px_min"] == pytest.approx(v_ref[0], abs=0.01)
    assert mo["vy_px_min"] == pytest.approx(v_ref[1], abs=0.01)


def test_brightness_and_frame_list(night):
    n, systems, main_s, al, track, resid, have, truth = night
    br = n.brightness(al.ref)
    assert all(k == pytest.approx(1.0) for k in br["k"].values())        # same coma, same exposure
    frames = n.frame_list(al, track, resid, None, br, {})
    assert len(frames) == 14
    assert sum(f["w"] for f in frames) == pytest.approx(14.0)
    starless = next(f for f in frames if f["path"] == "comet_10.cr2")
    assert starless["method"] == "path" and starless["m_star"] is not None


def test_frame_scales_recover_a_focal_change():
    """The focal length grows 0.1 % per frame (1.3 % over the night): each frame's scale against
    the reference comes back within 0.02 %, though the alignment holds each run's scale at its
    median."""
    res, meta, truth = make_night(zoom=0.001)
    n, systems, main_s, al, track, resid, have = run_steps(res, meta)
    scales = n.frame_scales(al)
    s_ref = _stars.scale_of(truth[al.ref])
    measured = {p: v for p, v in scales.items() if p != al.ref}
    assert len(measured) >= 11                                 # all star-aligned frames but the reference
    for p, (sc, k) in measured.items():
        want = s_ref / _stars.scale_of(truth[p])               # frame -> reference
        assert sc == pytest.approx(want, abs=2e-4), p
        assert k >= 8
    assert "comet_10.cr2" not in scales                         # placed from the path: not measured


def test_frame_focal_csv_and_drift(tmp_path):
    from cometproc import gearcheck
    frames = [{"path": f"/x/f{i:02d}.cr2", "timestamp": f"2023-02-15T02:{i:02d}:00", "method": "stars",
               "scale_to_reference": 1 / (1 + 0.0015 * i), "scale_stars": 40} for i in range(12)]
    frames.append({"path": "/x/g.cr2", "timestamp": "2023-02-15T02:30:00", "method": "path", "scale_to_reference": None})
    info = {"focal_mm": 1250.0, "implied_focal_mm": 900, "measured_from": "the plate solve"}
    msgs = gearcheck.frame_focal(tmp_path, info, frames)
    rows = (tmp_path / "focal_lengths.csv").read_text().splitlines()
    assert rows[0] == "frame,time,scale_to_reference,focal_mm,stars_matched,alignment" and len(rows) == 13
    assert rows[1].startswith("f00.cr2,2023-02-15T02:00:00,1.000000,900.00,40,stars")
    ff = info["frame_focal"]
    assert ff["frames"] == 12 and ff["of_frames"] == 13 and ff["reference_from"] == "the plate solve"
    assert ff["focal_max_mm"] == pytest.approx(900 * 1.0165, abs=0.1)
    assert len(msgs) == 1 and "changed by 1.5%" in msgs[0] and msgs[0] in info["notes"]
    steady = [dict(f, scale_to_reference=1 + 0.0003 * (i % 3)) for i, f in enumerate(frames[:12])]
    info2 = {"focal_mm": 1250.0}
    assert gearcheck.frame_focal(tmp_path, info2, steady) == [] and "notes" not in info2
    assert info2["frame_focal"]["reference_from"] == "the gear setup"
    info3 = {}
    assert gearcheck.frame_focal(tmp_path, info3, frames[:1]) == [] and "frame_focal" not in info3


def test_too_few_frames():
    res, meta, _ = make_night()
    keep = sorted(res)[:2]
    n = Night({p: res[p] for p in keep}, {p: meta[p] for p in keep}, keep, {}, copy.deepcopy(DEFAULTS), _Rep())
    assert n.too_few() == {"status": "too_few_frames", "frames": 2, "failed": {}}
    n3 = Night(res, meta, sorted(res), {}, copy.deepcopy(DEFAULTS), _Rep())
    assert n3.too_few() is None
