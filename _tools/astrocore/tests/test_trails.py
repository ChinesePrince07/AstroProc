"""Satellite and plane trails (astrocore.trails): found, told from stars, nebulae and a comet's tail,
repeated streaks dropped, masked, reported."""
from __future__ import annotations

import math

import numpy as np
import pytest

from astrocore import trails

H, W = 400, 600


def _field(seed=1, nstars=300, nebula=0.0, core=0.0):
    """A half-resolution frame: sky, noise (3 ADU), stars, optionally a nebula with a bright core."""
    rng = np.random.default_rng(seed)
    img = np.full((H, W), 100.0) + rng.normal(0, 3, (H, W))
    yy, xx = np.mgrid[0:H, 0:W]
    r2 = (xx - 300) ** 2 + (yy - 200) ** 2
    img += nebula * np.exp(-r2 / (2 * 80 ** 2)) + core * np.exp(-r2 / (2 * 6 ** 2))
    st = np.random.default_rng(99)
    for x, y, f in zip(st.uniform(0, W, nstars), st.uniform(0, H, nstars), 40 * st.pareto(1.3, nstars) + 20, strict=True):
        x0, y0 = int(x), int(y)
        sl = (slice(max(0, y0 - 6), y0 + 7), slice(max(0, x0 - 6), x0 + 7))
        img[sl] += f * np.exp(-((xx[sl] - x) ** 2 + (yy[sl] - y) ** 2) / (2 * 1.2 ** 2))
    return img


def _line(img, a, b, amp, sigma=0.9, x_from=None, x_to=None):
    """Adds the trail y = a x + b (optionally only between x_from and x_to)."""
    yy, xx = np.mgrid[0:H, 0:W]
    d = np.abs(yy - (a * xx + b)) / math.sqrt(1 + a * a)
    t = amp * np.exp(-d ** 2 / (2 * sigma ** 2))
    if x_from is not None:
        t *= (xx >= x_from) & (xx <= x_to)
    return img + t


def _on_line(tr, a, b, tol=1.5):
    return all(abs(y - (a * x + b)) / math.sqrt(1 + a * a) < tol for x, y in ((tr["x0"], tr["y0"]), (tr["x1"], tr["y1"])))


@pytest.mark.parametrize("amp", [5.0, 100.0, 2000.0])
def test_trail_found_end_to_end(amp):
    found = trails.detect(_line(_field(), 0.5, 40, amp))
    assert len(found) == 1
    t = found[0]
    assert _on_line(t, 0.5, 40)
    assert abs(t["angle_deg"] - math.degrees(math.atan(0.5))) < 0.3
    assert min(t["x0"], t["x1"]) < 3 and max(t["x0"], t["x1"]) > W - 4      # across the whole frame
    assert t["reach"] <= 6


def test_short_trail_has_its_ends():
    (t,) = trails.detect(_line(_field(2), -0.3, 300, 60.0, x_from=150, x_to=450))
    xs = sorted([t["x0"], t["x1"]])
    assert abs(xs[0] - 150) < 6 and abs(xs[1] - 450) < 6


@pytest.mark.parametrize("seed", range(5))
def test_nothing_in_stars_and_noise(seed):
    assert trails.detect(_field(seed, nstars=1500)) == []


def test_nebula_core_is_not_a_trail():
    assert trails.detect(_field(3, nebula=300.0, core=3000.0)) == []


def test_two_trails():
    img = _line(_line(_field(4), 0.5, 40, 80.0), -1.2, 380, 50.0)
    found = trails.detect(img)
    assert len(found) == 2
    assert any(_on_line(t, 0.5, 40) for t in found) and any(_on_line(t, -1.2, 380) for t in found)


def test_protected_comet_tail():
    """A comet's tail runs from its nucleus: a line through the protected circle is left alone."""
    img = _field(5, nstars=200)
    yy, xx = np.mgrid[0:H, 0:W]
    cx, cy = 300.0, 200.0
    r = np.hypot(xx - cx, yy - cy)
    img += 800.0 / (r + 1.5) * np.exp(-r / 30)
    img = _line(img, 0.2, cy - 0.2 * cx, 30.0, sigma=1.5, x_from=cx, x_to=W)       # the tail
    assert len(trails.detect(img)) == 1
    assert trails.detect(img, protect=[(cx, cy, 15.0)]) == []
    # a satellite elsewhere is still found
    sat = trails.detect(_line(img, -0.6, 120, 60.0), protect=[(cx, cy, 15.0)])
    assert len(sat) == 1 and _on_line(sat[0], -0.6, 120)


def test_invalid_area_and_tiny_frames():
    img = _line(_field(6), 0.5, 40, 100.0)
    valid = np.ones((H, W), bool)
    valid[:, :300] = False
    (t,) = trails.detect(img, valid)
    assert min(t["x0"], t["x1"]) >= 295
    assert trails.detect(np.zeros((40, 40))) == []


def test_to_full_and_mask():
    (t,) = trails.detect(_line(_field(7), 0.5, 40, 100.0))
    (f,) = trails.to_full([t])
    assert f["x0"] == pytest.approx(2 * t["x0"] + 0.5, abs=0.06)
    m = trails.mask([f], (2 * H, 2 * W))
    yy, xx = np.mgrid[0:2 * H, 0:2 * W]
    # the true line at full resolution: y_full = 2 (0.5 (x_full - 0.5) / 2 + 40) + 0.5
    d = np.abs(yy - (0.5 * (xx - 0.5) + 80.5)) / math.sqrt(1.25)
    assert m[d < 2].mean() > 0.99                        # the trail is covered
    assert m[d > f["reach_px"] + 6].sum() == 0           # and nothing far from it
    assert m.mean() < 0.05


def _frame(path, trails_, shift):
    return {"path": path, "m": [[1, 0, shift], [0, 1, 0.0]], "trails": trails_}


def test_drop_fixed_on_sky_and_sensor():
    seg = {"x0": 0.0, "y0": 100.0, "x1": 1000.0, "y1": 600.0, "reach_px": 4.0}
    sat = {"x0": 0.0, "y0": 900.0, "x1": 1000.0, "y1": 100.0, "reach_px": 4.0}
    # a spike fixed on the sky: in sensor pixels it moves with the drift (shift), so the sky view lines it up
    frames = [_frame(f"f{i}", [{**seg, "x0": seg["x0"] - 5 * i, "x1": seg["x1"] - 5 * i}], 5.0 * i) for i in range(6)]
    frames[2]["trails"].append(sat)
    dropped = trails.drop_fixed(frames)
    assert len(dropped) == 6
    assert [len(f["trails"]) for f in frames] == [0, 0, 1, 0, 0, 0] and frames[2]["trails"][0] is sat
    # a bad column: fixed on the sensor, moving on the sky
    col = {"x0": 300.0, "y0": 0.0, "x1": 300.0, "y1": 800.0, "reach_px": 2.0}
    frames = [_frame(f"g{i}", [dict(col)], 7.0 * i) for i in range(5)]
    assert len(trails.drop_fixed(frames)) == 5
    # one satellite in one frame stays
    frames = [_frame(f"h{i}", [dict(sat)] if i == 1 else [], 3.0 * i) for i in range(5)]
    assert trails.drop_fixed(frames) == [] and frames[1]["trails"] == [sat]


def test_summary_and_message():
    frames = [{"path": f"/x/IMG_{i}.CR2", "trails": [{"x0": 0}] * (2 if i == 3 else (1 if i in (1, 5) else 0))}
              for i in range(40)]
    s = trails.summary(frames, "mask", 0.0031, [{"path": "/x/IMG_9.CR2"}])
    assert s["frames_with_trails"] == 3 and s["trails"] == 4 and s["frames_discarded"] == 0
    assert s["fixed_features_ignored"] == 1 and [b["frame"] for b in s["by_frame"]] == ["IMG_1.CR2", "IMG_3.CR2", "IMG_5.CR2"]
    msg = trails.message("g", s)
    assert "3 of 40 frames carried satellite or plane trails (4 trails)" in msg
    assert "0.31 % of pixel values masked" in msg and msg.endswith("no frame discarded")
    assert "clipping" in trails.message("g", trails.summary(frames, "report"))
    assert "no satellite or plane trails" in trails.message("g", trails.summary(frames[:1], "mask", 0.0))
    assert "off" in trails.message("g", trails.summary(frames, "off"))


def test_contact_sheet(tmp_path):
    img = _line(_field(8), 0.5, 40, 100.0)
    (t,) = trails.detect(img)
    th, f = trails.thumb(np.repeat(img[..., None], 3, axis=2))
    out = trails.contact_sheet([{"name": "IMG_1.CR2", "thumb": th, "f": f, "trails": trails.to_full([t])},
                                {"name": "IMG_2.CR2", "thumb": th, "f": f, "trails": []}], tmp_path / "trails.jpg")
    assert out and (tmp_path / "trails.jpg").exists()
    assert trails.contact_sheet([{"name": "a", "thumb": th, "f": f, "trails": []}], tmp_path / "none.jpg") is None


def test_stack_options():
    from astrocore import stack
    assert stack.trail_options({})["mode"] == "mask"
    assert stack.trail_options({"trails": "off"}) is None
    assert stack.trail_options({"trails": "report", "trail_sigma": 3})["sigma"] == 3.0
    assert stack.trail_mode({"trails": "nonsense"}) == "mask"
