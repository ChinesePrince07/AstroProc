"""Large colour blotches in the faint sky: kept where the nights agree (real), faded where not."""
import numpy as np

from astrocore import skycolour as K


def _blob(h, w, x, y, r):
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    return np.exp(-((xx - x) ** 2 + (yy - y) ** 2) / (2 * r * r))


H, W = 300, 450
NEB = _blob(H, W, 120, 150, 40)                  # a real red nebula, the same every night


def _night(seed, blotch=0.06):
    rng = np.random.default_rng(seed)
    img = np.zeros((H, W, 3), np.float32) + 1.0
    img[..., 0] += 0.25 * NEB
    img[..., 1] += 0.08 * NEB
    img[..., 2] += 0.05 * NEB
    for _ in range(6):                           # colour blotches that change from night to night
        b = _blob(H, W, rng.uniform(250, 430), rng.uniform(20, 280), rng.uniform(25, 45))
        img[..., rng.integers(0, 3)] += blotch * b * rng.choice([-1.0, 1.0])
    img += rng.normal(0, 0.01, img.shape).astype(np.float32)
    return img


def test_agreement_keeps_real_colour_and_fades_blotches():
    valid = np.ones((H, W), bool)
    am = K.AgreementMap((H, W))
    nights = [_night(s) for s in range(4)]
    for n in nights:
        am.add(n, np.ones((H, W), np.float32), valid)
    keep, neff = am.keep()
    assert np.nanmedian(neff) > 3.5
    up = lambda a: np.kron(a, np.ones((am.f, am.f)))[:H, :W] if am.f > 1 else a
    k_r = up(keep[0])
    assert np.nanmean(k_r[NEB > 0.5]) > 0.7                  # the nebula's colour: kept
    blot_area = (NEB < 0.01) & (np.arange(W)[None, :] > 250)
    assert np.nanmean(k_r[blot_area]) < 0.5                  # the blotches' colour: mostly faded


def test_apply_compare_reduces_blotches_not_nebula():
    valid = np.ones((H, W), bool)
    am = K.AgreementMap((H, W))
    nights = [_night(s) for s in range(4)]
    for n in nights:
        am.add(n, np.ones((H, W), np.float32), valid)
    keep, _ = am.keep()
    import cv2
    agreement = np.stack([cv2.resize(keep[i], (W, H), interpolation=cv2.INTER_LINEAR) for i in range(2)])
    combined = np.mean(nights, axis=0) - 1.0                 # background removed
    out, info = K.apply(combined, valid, "compare", agreement)
    cr_in, cb_in, _ = K.large_chroma(combined, valid, K.scale_px(W))
    cr_out, cb_out, _ = K.large_chroma(out, valid, K.scale_px(W))
    side = (NEB < 0.01) & (np.arange(W)[None, :] > 250)
    assert np.std(cr_out[side]) < 0.6 * np.std(cr_in[side])
    core = NEB > 0.7
    assert np.mean(cr_out[core]) > 0.8 * np.mean(cr_in[core])
    assert np.allclose(out.mean(axis=2), combined.mean(axis=2), atol=1e-5)     # brightness unchanged
    assert info["mode"] == "compare"


def test_one_stack_falls_back_to_brightness():
    valid = np.ones((H, W), bool)
    x = _night(7, blotch=0.08) - 1.0
    out, info = K.apply(x, valid, "compare", None)
    assert info["mode"].startswith("smooth")
    same, info = K.apply(x, valid, "keep")
    assert same is x and info["mode"] == "keep"
    neu, _ = K.apply(x, valid, "neutral")
    side = (NEB < 0.01) & (np.arange(W)[None, :] > 250)
    c0, _, _ = K.large_chroma(x, valid, K.scale_px(W))
    c1, _, _ = K.large_chroma(neu, valid, K.scale_px(W))
    assert np.std(c1[side]) < 0.5 * np.std(c0[side])


def test_star_white_makes_star_light_neutral():
    rng = np.random.default_rng(3)
    img = np.zeros((H, W, 3), np.float32) + 0.1
    tint = np.array([2.0, 1.0, 1.4], np.float32)             # camera channels: red twice as sensitive
    for _ in range(80):
        img += (rng.uniform(5, 20) * _blob(H, W, rng.uniform(10, W - 10), rng.uniform(10, H - 10), 1.5))[..., None] * tint
    img += rng.normal(0, 0.01, img.shape).astype(np.float32)
    wb = K.star_white(img, np.ones((H, W), bool))
    assert np.allclose(wb * tint, wb[1] * tint[1], rtol=0.05)
