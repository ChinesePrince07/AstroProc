"""astrocore.scales: stacks at different image scales on one grid, combined detail size by detail size."""
from __future__ import annotations

import math
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from astrocore import scales as S  # noqa: E402

N = 192


def _planet(n=N, r=70.0, cx=None, cy=None, angle=0.0):
    """A banded, limb-darkened, slightly flattened disc with fine spots (the truth)."""
    cx = n / 2 - 0.3 if cx is None else cx
    cy = n / 2 + 0.4 if cy is None else cy
    y, x = np.mgrid[0:n, 0:n].astype(np.float64)
    t = math.radians(angle)
    u = (x - cx) * math.cos(t) + (y - cy) * math.sin(t)
    v = -(x - cx) * math.sin(t) + (y - cy) * math.cos(t)
    rr = np.sqrt((u / r) ** 2 + (v / (0.94 * r)) ** 2)
    limb = np.sqrt(np.clip(1 - rr ** 2, 0, 1)) ** 0.5
    bands = 0.7 + 0.15 * np.sin(v / r * 9.0) + 0.06 * np.sin(v / r * 31.0 + 1.0)
    rng = np.random.default_rng(3)
    spots = np.zeros_like(u)
    for _ in range(40):
        a, b = rng.uniform(-0.7, 0.7, 2) * r
        spots += 0.12 * np.exp(-((u - a) ** 2 + (v - b) ** 2) / (2 * 1.6 ** 2))
    return np.where(rr < 1, (bands + spots) * limb, 0.0).astype(np.float32)


def test_disc_finds_centre_size_and_angle():
    d = S.disc(_planet(angle=25.0))
    assert d is not None
    assert abs(d["cx"] - (N / 2 - 0.3)) < 0.6 and abs(d["cy"] - (N / 2 + 0.4)) < 0.6, d
    assert abs(d["diameter"] - 140) < 4, d
    assert abs(((d["angle_deg"] - 25.0 + 90) % 180) - 90) < 4, d
    assert S.disc(np.zeros((40, 40), np.float32)) is None


def test_resampling_by_scale_lines_up():
    """A stack at half the image scale, put on the fine grid by the discs' size ratio, a turn and a
    shift, lands on the fine one."""
    fine = _planet()
    small = cv2.resize(cv2.GaussianBlur(fine, (0, 0), 1.0), (N // 2, N // 2), interpolation=cv2.INTER_AREA)
    M_turn = S.scale_matrix((N / 4, N / 4), (N / 4 + 3.2, N / 4 - 1.7), 1.0, 2.0)
    small = S.warp(small, M_turn, small.shape)                      # the second stack is turned and shifted
    df, ds = S.disc(fine), S.disc(small)
    f = df["diameter"] / ds["diameter"]
    assert abs(f - 2.0) < 0.06, f
    M0 = S.scale_matrix((ds["cx"], ds["cy"]), (df["cx"], df["cy"]), f)
    w0 = S.warp(small, M0, fine.shape)
    R, ok = S.register(fine, w0, sigma=2.0)
    assert ok
    w = S.warp(small, S.compose(R, M0), fine.shape)
    inner = S.disc_mask(fine.shape, df, grow=0.8) > 0.5
    err = float(np.abs(cv2.GaussianBlur(w, (0, 0), 2) - cv2.GaussianBlur(fine, (0, 0), 2))[inner].mean())
    err0 = float(np.abs(cv2.GaussianBlur(w0, (0, 0), 2) - cv2.GaussianBlur(fine, (0, 0), 2))[inner].mean())
    assert err < 0.02 and err < 0.5 * err0, (err, err0)
    g = S.match_gain(w * 1.7, fine, inner, 2.0)
    assert abs(float(g[0]) - 1 / 1.7) < 0.02, g


def test_weights_sum_to_one_and_respect_the_resolution_limit():
    f = np.linspace(0, 0.7, 60)
    sig = 1e4 * np.exp(-f / 0.05)
    a = {"f": f, "signal": sig + 1.0, "noise": np.ones_like(f), "nyquist": 0.5}
    b = {"f": f, "signal": sig * S.band_limit(f, 0.25) ** 2 + 0.1, "noise": 0.1 * S.band_limit(f, 0.25) ** 2 + 1e-9,
         "nyquist": 0.25}
    ws, summary = S.frequency_weights((64, 64), [a, b])
    tot = ws[0] + ws[1]
    assert np.allclose(tot, 1.0, atol=1e-5)
    fg = np.hypot(np.fft.fftfreq(64)[:, None], np.fft.rfftfreq(64)[None, :])
    assert float(ws[1][fg >= 0.25].max()) < 1e-6            # nothing finer than the coarse stack's pixels
    assert float(ws[1][fg < 0.05].mean()) > 0.6              # where both have the detail: the less noisy wins
    assert summary[1]["share_fine"] < 0.05 and summary[1]["share_coarse"] > 0.3, summary
    # a stack whose details moved weighs less at fine detail
    ws2, _ = S.frequency_weights((64, 64), [a, dict(b, offset_px=6.0)])
    mid = (fg > 0.08) & (fg < 0.2)
    assert float(ws2[1][mid].mean()) < float(ws[1][mid].mean())


def test_combined_is_closer_to_the_truth_than_either_stack():
    """The known answer: a fine but noisy stack and a coarse, clean one (half the image scale, a
    quarter of the noise per pixel). Combined on the fine grid, the result is nearer the truth (seen
    through the fine stack's blur) than either, and keeps the fine stack's fine detail."""
    rng = np.random.default_rng(7)
    truth = cv2.GaussianBlur(_planet(), (0, 0), 1.2)
    nf, nc = 0.05, 0.0125
    fine = truth + rng.normal(0, nf, truth.shape).astype(np.float32)
    fine_noise = rng.normal(0, nf, truth.shape).astype(np.float32)            # the half-stacks' difference
    small = cv2.resize(truth, (N // 2, N // 2), interpolation=cv2.INTER_AREA)
    coarse = small + rng.normal(0, nc, small.shape).astype(np.float32)
    coarse_noise = rng.normal(0, nc, small.shape).astype(np.float32)
    df, dc = S.disc(fine), S.disc(coarse)
    M = S.scale_matrix((dc["cx"], dc["cy"]), (df["cx"], df["cy"]), df["diameter"] / dc["diameter"])
    wc, wcn = S.warp(coarse, M, fine.shape), S.warp(coarse_noise, M, fine.shape)
    win = S.disc_mask(fine.shape, df, soft=4.0)
    members = []
    for img, nz, nyq in ((fine, fine_noise, 0.5), (wc, wcn, 0.25)):
        f, sp = S.radial_power(img, win)
        _, npw = S.radial_power(nz, win)
        members.append({"f": f, "signal": sp, "noise": npw, "nyquist": nyq})
    ws, summary = S.frequency_weights(fine.shape, members)
    out = S.combine([fine, wc], ws)
    inner = S.disc_mask(fine.shape, df, grow=0.9) > 0.5
    k = np.hypot(np.fft.fftfreq(N)[:, None], np.fft.rfftfreq(N)[None, :])

    def band(a, lo, hi):
        return np.fft.irfft2(np.fft.rfft2(a) * ((k >= lo) & (k < hi)), s=a.shape)

    def rms(a, lo=0.0, hi=0.2):           # the error at the detail sizes both stacks hold
        return float(np.sqrt((band(a - truth, lo, hi)[inner] ** 2).mean()))
    e_fine, e_coarse, e_out = rms(fine), rms(wc), rms(out)
    assert e_out < 0.6 * e_fine and e_out < 1.1 * e_coarse, (e_out, e_fine, e_coarse)
    # finer than the coarse stack's pixels the fine stack is all there is: its detail is kept as it was
    assert abs(rms(out, 0.27, 0.5) - rms(fine, 0.27, 0.5)) < 1e-3

    def fine_power(a):
        return float((np.abs(np.fft.rfft2(a * win))[(k > 0.27) & (k < 0.35)] ** 2).mean())
    assert abs(fine_power(out) / fine_power(fine) - 1) < 0.02
    assert summary[1]["share_fine"] < 0.05, summary
    on = S.combine([fine_noise, wcn], ws)                         # the noise image goes the same way
    assert float(band(on, 0, 0.2)[inner].std()) < 0.6 * float(band(fine_noise, 0, 0.2)[inner].std())


def test_rotation_offset():
    assert S.rotation_offset_px(60, 50, None) == 0.0
    d = S.rotation_offset_px(60, 50, 9.925)          # Jupiter, a minute, 100 px disc
    assert abs(d - 60 * 2 * math.pi / (9.925 * 3600) * 50) < 1e-9 and 0.4 < d < 0.6
