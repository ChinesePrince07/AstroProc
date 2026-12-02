"""Per-frame row banding removal (stack.deband_rows)."""
import numpy as np

from astrocore.stack import deband_rows


def _frame(banding: float, seed: int = 1, h: int = 600, w: int = 900):
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:h, 0:w]
    sky = 0.05 + 0.02 * xx / w + 0.01 * np.exp(-((xx - w / 2) ** 2 + (yy - h / 2) ** 2) / 5e4)
    rows = rng.normal(0, banding, h)[:, None] * (1 + 0.5 * np.sin(xx / w * 3)) if banding else 0
    img = sky + rng.normal(0, 0.004, (h, w)) + rows
    for _ in range(150):
        y, x = rng.integers(5, h - 5), rng.integers(5, w - 5)
        img[y - 2:y + 3, x - 2:x + 3] += 0.3
    return img.astype(np.float32), sky


def _row_spread(img, sky):
    return float(np.std(np.median((img - sky)[:, 50:-50], axis=1)))


def test_banding_removed():
    img, sky = _frame(0.0015)
    mask = np.ones(img.shape, bool)
    out, ratio = deband_rows(img, mask)
    assert ratio > 3
    assert _row_spread(out, sky) < 0.4 * _row_spread(img, sky)
    # the sky's own level and gradient are kept
    assert abs(float(np.median(out - img))) < 2e-4
    assert abs(float(np.median((out - img)[:, :100])) - float(np.median((out - img)[:, -100:]))) < 3e-4


def test_clean_frame_untouched():
    img, _ = _frame(0.0)
    out, ratio = deband_rows(img, np.ones(img.shape, bool))
    assert ratio < 1.5
    assert out is img


def test_mask_kept_zero():
    img, _ = _frame(0.0015)
    mask = np.ones(img.shape, bool)
    mask[:, :60] = False
    img[~mask] = 0
    out, _ = deband_rows(img, mask)
    assert np.all(out[~mask] == 0)


def test_tiny_frame_skipped():
    img = np.zeros((40, 40), np.float32)
    out, ratio = deband_rows(img, None)
    assert out is img and ratio == 0.0
