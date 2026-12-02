"""Tail tools: radius-adaptive smoothing, the tail stretch, the Sun-right turn and the change series."""
import json
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cometproc import tail  # noqa: E402
from cometproc.config import load_config  # noqa: E402


def test_adaptive_smooth_keeps_the_coma_sharp():
    rng = np.random.default_rng(1)
    img = rng.normal(0, 1, (200, 300)).astype(np.float32)
    valid = np.ones(img.shape, bool)
    out = tail.adaptive_smooth(img, valid, 150, 100, 20, 120, 8.0)
    yy, xx = np.mgrid[0:200, 0:300]
    r = np.hypot(xx - 150, yy - 100)
    assert np.allclose(out[r < 19], img[r < 19], atol=1e-5)          # untouched inside r0
    assert out[r > 125].std() < 0.15 * img[r > 125].std()           # strongly smoothed far out
    assert abs(out.mean() - img.mean()) < 0.02


def _comet(h=240, w=360, x=180.3, y=120.2, knot=None, tail_deg=180.0):
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    r = np.hypot(xx - x, yy - y)
    coma = 400.0 / (r + 2.0) * np.exp(-r / 60.0)
    a = math.radians(tail_deg)                                       # counter-clockwise from +x; 180: left
    along = (xx - x) * math.cos(a) - (yy - y) * math.sin(a)
    perp = (xx - x) * math.sin(a) + (yy - y) * math.cos(a)
    tl = 6.0 * np.exp(-perp ** 2 / 50) * (along > 0) * np.exp(-np.clip(along, 0, None) / 200)
    lum = coma + tl
    if knot is not None:                                             # a blob in the tail
        lum += 8.0 * np.exp(-((xx - (x - knot)) ** 2 + (yy - y) ** 2) / 18)
    return np.stack([lum * 0.8, lum, lum * 1.2], axis=2).astype(np.float32)


def test_tail_look_and_sun_right():
    ts = load_config(None)["tail"]
    rng = np.random.default_rng(2)
    img = _comet() + rng.normal(0, 0.3, (240, 360, 3)).astype(np.float32)
    valid = np.ones(img.shape[:2], bool)
    p = tail.tail_params(img, valid, 180.3, 120.2, 15.0, 0.3, ts)
    look = tail.tail_look(img, valid, 180.3, 120.2, p)
    L = look.mean(axis=2)
    assert L[120, 180] > 0.9                                         # the coma is bright
    assert L[120, 60] > 0.25 and L[120, 60] > 2 * L[30, 60]          # the faint tail stands out
    assert L[10:30, 300:350].mean() < 0.05                           # the sky stays dark
    # a tail pointing up (anti-solar direction 90 deg): turned, it points right
    up = _comet(tail_deg=90.0) + rng.normal(0, 0.3, (240, 360, 3)).astype(np.float32)
    lu = tail.tail_look(up, valid, 180.3, 120.2, tail.tail_params(up, valid, 180.3, 120.2, 15.0, 0.3, ts))
    turned = tail.sun_right(lu, 180.3, 120.2, 90.0).mean(axis=2)
    cy, cx = np.unravel_index(np.argmax(turned), turned.shape)
    right = turned[cy - 3:cy + 4, cx + 60:cx + 110].mean()
    left = turned[cy - 3:cy + 4, cx - 110:cx - 60].mean()
    above = turned[cy - 110:cy - 60, cx - 3:cx + 4].mean()
    assert right > left + 0.1 and right > above + 0.1


class Rep:
    def info(self, *a, **k):
        pass

    warning = info


def test_series_shows_a_moving_knot(tmp_path):
    ts, fs = load_config(None)["tail"], load_config(None)["finish"]
    rng = np.random.default_rng(3)
    knots = [40, 70, 100, 130]
    arrs, info = {}, []
    for b, k in enumerate(knots):
        img = _comet(knot=k) + rng.normal(0, 0.3, (240, 360, 3)).astype(np.float32)
        arrs[f"f{b:03d}"] = img
        arrs[f"w{b:03d}"] = np.ones((240, 360), np.float16)
        info.append({"bin": b, "frames": 5, "time_min": 20.0 * b})
    np.savez_compressed(tmp_path / "frames.npz", **arrs)
    (tmp_path / "frames.json").write_text(json.dumps({"scale": 1.0, "window_min": 20, "frames": info}))
    out = tail.series(tmp_path, (slice(None), slice(None)), {"matrix": None}, np.ones(3, np.float32),
                      (180.3, 120.2), 15.0, 0.3, ts, fs, tmp_path, lambda t: f"{t:.0f} min", Rep())
    assert any(o.endswith("tail_series.gif") for o in out) and any(o.endswith("tail_changes.gif") for o in out)
    from PIL import Image
    im = Image.open(tmp_path / "tail_changes.gif")
    frames = []
    for i in range(len(knots)):
        im.seek(i)
        frames.append(np.asarray(im.convert("L"), np.float32) / 255)
    for i, k in enumerate(knots):
        at = frames[i][117:124, int(180 - k) - 2:int(180 - k) + 3].mean()
        assert at > 0.7, (i, at)                                      # the knot is where it is now ...
        other = knots[(i + 2) % len(knots)]
        away = frames[i][117:124, int(180 - other) - 2:int(180 - other) + 3].mean()
        assert away < 0.5, (i, away)                                  # ... and not where it was/will be
