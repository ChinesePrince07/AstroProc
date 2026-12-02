"""The sensor-pattern step stores frames and residuals as float16 (largest value 65504). Calibrated
values beyond that (a bright star divided by a vignetted flat) used to become inf, then NaN;
they are now left out as unusable pixels (the issue: float16 overflow in the pattern step)."""
import sys
import warnings
from concurrent.futures import Future
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from astrocore import stack as S  # noqa: E402

H, W, N = 160, 200, 12
CFA = [[0, 1], [3, 2]]
WARM = (60, 50)                       # (row, col) of a warm pixel fixed on the sensor
STARS = [(40, 60), (90, 120), (120, 70), (60, 150), (30, 170), (130, 160)]   # canvas (row, col)


def _canvas():
    pad = 40
    yy, xx = np.mgrid[0:H + pad, 0:W + pad]
    sky = 1000.0 + 0.5 * xx + 0.3 * yy
    for y, x in STARS:
        sky += 300000.0 * np.exp(-((xx - x) ** 2 + (yy - y) ** 2) / 8.0)     # peaks far beyond 65504
    return sky.astype(np.float32)


CANVAS = _canvas()


def _shift(i):
    return 3 * i, 2 * i               # (tx, ty): the sky moves over the sensor, the pattern doesn't


def _fake_load(path, group, cal_dir, pattern=None, deband=False):
    i = int(Path(path).stem.split("_")[1])
    tx, ty = _shift(i)
    img = CANVAS[ty:ty + H, tx:tx + W].copy()
    img[WARM] += 800.0
    return img, {"cfa": CFA}, img, None


class _SyncPool:
    def __init__(self, *a, **k):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def submit(self, fn, *args):
        f = Future()
        f.set_result(fn(*args))
        return f


class _Rep:
    def progress(self, *a, **k):
        pass


def test_to_f16_never_gives_inf():
    a = np.array([0.0, 100.0, -50000.0, 70000.0, 3e5, np.inf, -np.inf, np.nan], np.float32)
    out, bad = S.to_f16(a)
    assert np.isfinite(out).all()
    assert bad.tolist() == [False, False, False, True, True, True, True, True]
    assert np.allclose(out[:3], [0.0, 100.0, -50000.0], rtol=1e-3)         # float16 rounding


def test_pattern_frame_leaves_out_pixels_too_bright_for_float16(monkeypatch):
    monkeypatch.setattr(S, "_load_calibrated", _fake_load)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        path, img, mask = S.pattern_frame("/x/f_0.cr2", "g", "/c")
    assert img.dtype == np.float16 and np.isfinite(img).all()
    assert mask is not None and mask.dtype == bool
    y, x = STARS[0]
    assert not mask[y, x] and mask[0, 0] and mask[WARM]
    assert not mask.all() and (~mask).sum() < 0.02 * mask.size           # only the brightest cores


def test_pattern_frame_keeps_the_flat_mask(monkeypatch):
    flat_mask = np.ones((H, W), bool)
    flat_mask[:5] = False

    def load(*a, **k):
        img, meta, _, _ = _fake_load(*a, **k)
        return img, meta, img, flat_mask

    monkeypatch.setattr(S, "_load_calibrated", load)
    _, _, mask = S.pattern_frame("/x/f_0.cr2", "g", "/c")
    assert not mask[:5].any() and not mask[STARS[0]]


def test_measure_pattern_with_frames_beyond_float16(monkeypatch):
    monkeypatch.setattr(S, "_load_calibrated", _fake_load)
    monkeypatch.setattr(S, "ProcessPoolExecutor", _SyncPool)
    frames = [{"path": f"/x/f_{i}.cr2", "m": [[1, 0, _shift(i)[0]], [0, 1, _shift(i)[1]]],
               "k": 1.0, "bg": [0.0] * 3} for i in range(N)]
    ss = {"pattern_frames": N, "pattern_min_frames": 5, "deband_frames": False}
    with warnings.catch_warnings():
        warnings.simplefilter("error", RuntimeWarning)
        pat, info = S.measure_pattern(frames, "g", Path("/c"), (H, W), [0.0] * 3, CFA, ss, 1, _Rep())
    assert info["used"] and info["frames"] == N
    assert pat.shape == (H, W) and np.isfinite(pat).all()
    assert pat[WARM] > 500                                   # the warm pixel is found...
    quiet = np.ones((H, W), bool)
    quiet[WARM[0] - 3:WARM[0] + 4, WARM[1] - 3:WARM[1] + 4] = False
    assert np.abs(pat[quiet]).max() < 100                    # ...and the stars leave no holes or spikes
