"""The cleaner finish: a clean dark sky, the sky darkened by a curve that keeps faint
signal, an edge tint removed with the sky's colour, and a colour balance that doesn't trust
stars inside a bright nebula."""
import json

import numpy as np

from astrocore import finish as F
from astrocore.defaults import DEFAULTS


def _sky_with_nebula(seed=2, h=360, w=540, blotch=0.01, noise=0.02):
    """Flat sky (0) with blotchy noise, a faint round nebula, a few stars and dark specks."""
    import cv2
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    neb = 0.25 * np.exp(-((xx - 150) ** 2 + (yy - 180) ** 2) / (2 * 45 ** 2))
    img = np.zeros((h, w, 3), np.float32)
    img += neb[..., None] * np.array([1.4, 0.8, 1.0], np.float32)
    bl = cv2.GaussianBlur(rng.normal(0, 1, (h, w)).astype(np.float32), (0, 0), 5.0)
    img += (blotch / bl.std() * bl)[..., None]
    img += rng.normal(0, noise, img.shape).astype(np.float32)
    stars = []
    for _ in range(25):
        x, y = rng.uniform(300, w - 15), rng.uniform(15, h - 15)
        g = np.exp(-((xx - x) ** 2 + (yy - y) ** 2) / (2 * 1.6 ** 2))
        img += 2.0 * g[..., None]
        stars.append((int(round(y)), int(round(x))))
    specks = [(int(rng.uniform(20, h - 20)), int(rng.uniform(300, w - 20))) for _ in range(30)]
    for y, x in specks:
        img[y, x] -= 0.4
    return img, np.ones((h, w), bool), neb, stars, specks


def _blotch(L, mask):
    import cv2
    m = cv2.GaussianBlur(L, (0, 0), 6.0)
    return float(np.std(m[mask]))


def test_clean_background_smooths_sky_only():
    img, valid, neb, stars, specks = _sky_with_nebula()
    fs = F.resolve_options(DEFAULTS["finish"])
    out, signal, info = F.clean_background(img, valid, 0.02, fs)
    assert info["applied"]
    sky = np.zeros(valid.shape, bool)
    sky[20:-20, 320:-20] = True
    for y, x in stars:
        sky[max(0, y - 20):y + 21, max(0, x - 20):x + 21] = False
    L0, L1 = img.mean(axis=2), out.mean(axis=2)
    assert _blotch(L1, sky) < 0.8 * _blotch(L0, sky)          # blotches in the sky reduced (5 px ones partly)
    assert info["sky_noise_after"] < 0.4 * info["sky_noise_before"]   # the fine grain much more
    # the nebula's core and the stars are untouched
    core = neb > 0.15
    assert np.abs(out - img)[core].mean() < 0.002 and np.abs(out - img)[core].max() < 0.05
    for y, x in stars:
        assert abs(L1[y, x] - L0[y, x]) < 0.05 * L0[y, x]
    # dark specks filled
    assert np.median([L1[y, x] for y, x in specks]) > -0.1
    assert signal[core].min() > 0.99 and signal[sky].mean() < 0.3


def test_clean_background_off():
    img, valid, *_ = _sky_with_nebula()
    out, signal, info = F.clean_background(img, valid, 0.02, {**DEFAULTS["finish"], "background_smoothing": 0})
    assert not info["applied"] and out is img


def test_darken_sky_curve():
    y = np.linspace(0, 1, 2001).astype(np.float32)
    d = F.darken_sky(y, 0.15, 0.07)
    assert np.all(np.diff(d) >= 0)                              # monotonic
    assert abs(float(np.interp(0.15, y, d)) - 0.07) < 1e-3      # the sky lands at sky_level
    assert d[-1] == 1.0 and d[0] == 0.0
    # faint signal just above the sky stands out from it as much as before, or more (relative to the sky)
    s0, s1 = np.interp([0.15, 0.20], y, d)
    assert (s1 - s0) / s0 > (0.20 - 0.15) / 0.15 and (s1 - s0) > 0.9 * (0.20 - 0.15)
    # bright parts nearly unchanged
    assert abs(float(np.interp(0.6, y, d)) - 0.6) < 0.03
    assert np.array_equal(F.darken_sky(y, 0.07, 0.07), y)


def test_natural_sky_level_dark():
    img, valid, *_ = _sky_with_nebula(noise=0.01)
    fs = F.resolve_options(DEFAULTS["finish"])
    out, p = F.stretch_natural(img, valid, 0.01, fs)
    sky = out[20:-20, 320:-20].mean(axis=2)
    lvl = float(np.median(sky)) * 255
    assert 8 <= lvl <= 30, lvl                                  # about 10-25 of 255


def test_edge_tint_removed_nebula_kept():
    h, w = 400, 600
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    rng = np.random.default_rng(5)
    img = np.full((h, w, 3), 10.0, np.float32) + rng.normal(0, 0.5, (h, w, 3)).astype(np.float32)
    img[..., 0] += 0.15 * np.clip(1 - xx / 150.0, 0, 1) ** 2    # red rising over the last quarter of the left edge
    neb = 0.6 * np.exp(-((xx - 380) ** 2 + (yy - 200) ** 2) / (2 * 50 ** 2))
    img[..., 0] += neb
    valid = np.ones((h, w), bool)
    bg = F.background_builtin(img, valid, 3, 32, colour_detail=True)
    x = img - bg["model"]
    rg = x[..., 0] - x[..., 1]
    assert bg["colour_detail"]["applied"]
    before = img[..., 0] - img[..., 1]
    assert float(np.median(rg[:, 10:40])) < 0.4 * float(np.median(before[:, 10:40]))   # most of the edge tint gone
    assert float(np.median(rg[180:220, 360:400])) > 0.4          # the nebula keeps its colour
    bg0 = F.background_builtin(img, valid, 3, 32)
    assert "colour_detail" not in bg0


def test_balance_ignores_stars_in_nebula_and_uses_camera(tmp_path):
    settings = json.loads(json.dumps(DEFAULTS))
    book = F.ColourBook(tmp_path, settings)
    book.record("Cam|200mm", "M42", [0.73, 1.0, 1.44], 380, 380)
    book.record("Cam|telescope", "M45", [0.5, 1.0, 0.9], 72)      # old row, few stars: not trusted
    assert book.reference("Cam|telescope") is None
    ref = book.camera_reference("Cam|telescope")
    assert ref and ref["optics"] == ["200mm"] and abs(ref["gains"][2] - 1.44) < 1e-6
    fs = F.resolve_options(DEFAULTS["finish"])
    g, info = F.choose_balance(np.array([0.54, 1.0, 0.86]), 72, ref, "auto", fs, dark_stars=12)
    assert info["source"] == "equipment" and abs(g[0] - 0.73) < 1e-6
    assert "dark sky" in info["note"] and info["equipment_optics"] == ["200mm"]
    g2, info2 = F.choose_balance(np.array([0.72, 1.0, 1.40]), 300, ref, "auto", fs, dark_stars=250)
    assert info2["source"] == "image"


def test_deband_rows_that_change_along_the_row():
    """Row banding whose level drifts from one side of the frame to the other (undithered frames
    that drifted along the rows keep it): the windowed pass removes what a whole-row offset can't."""
    rng = np.random.default_rng(9)
    h, w = 300, 1200
    img = rng.normal(0, 1.0, (h, w, 3)).astype(np.float32) + 10
    a = rng.normal(0, 0.5, h).astype(np.float32)               # each row's level on the left ...
    b = rng.normal(0, 0.5, h).astype(np.float32)               # ... and on the right
    t = np.linspace(0, 1, w, dtype=np.float32)
    band = a[:, None] * (1 - t)[None, :] + b[:, None] * t[None, :]
    img += band[..., None]
    valid = np.ones((h, w), bool)

    def residual(x):
        L = x.mean(axis=2) - 10
        segs = [L[:, i * 150:(i + 1) * 150].mean(axis=1) for i in range(8)]
        truth = [band[:, i * 150:(i + 1) * 150].mean(axis=1) for i in range(8)]
        return float(np.mean([np.std(s - s.mean() - (0 * tr)) for s, tr in zip(segs, truth, strict=True)]))

    before = residual(img)
    g, info_g = F.deband(img, valid, local=False)
    loc, info_l = F.deband(img, valid, local=True)
    assert info_g["rows"] and info_l["rows"] and info_l["rows_local"]["applied"]
    assert residual(loc) < 0.6 * residual(g) < 0.8 * before
    assert not info_l["columns"]
