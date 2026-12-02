"""The noise image: the sensor's fixed pattern, shared by both half-stacks, is measured from the sky
around the planet and added (stack.fixed_pattern, fpn_frame). `python tests/test_noise.py`."""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from planetproc import config, stack  # noqa: E402
from astrocore.lucky import sources  # noqa: E402
from astrocore.lucky import stack as core  # noqa: E402  (the stacker's settings live there)
from astrocore.lucky.imgutil import to_lum  # noqa: E402

H, W, R, N = 240, 320, 40, 120


def _stacks(drift, pattern=0.02, seed=7):
    """The same capture (planet positions, random noise) with and without a fixed pattern."""
    rng = np.random.default_rng(seed)
    fpn = rng.normal(0, pattern, (H, W)).astype(np.float32)
    pos = [(W / 2 + rng.normal(0, drift), H / 2 + rng.normal(0, drift)) for _ in range(N)]
    noise = [rng.normal(0, 0.02, (H, W)).astype(np.float32) for _ in range(N)]
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)

    def frames(with_fpn):
        for k, (cx, cy) in enumerate(pos):
            rr = np.hypot(xx - cx, yy - cy)
            disc = np.where(rr < R, 0.6 * np.sqrt(np.clip(1 - (rr / R) ** 2, 0, 1)) ** 0.4, 0)
            disc = cv2.GaussianBlur(disc.astype(np.float32), (0, 0), 1.5) + 0.05
            yield (np.clip(disc + noise[k] + (fpn if with_fpn else 0), 0, 1) * 60000).astype(np.uint16)
    cfg = config.load_config(None, None)
    prof = config.planet_profile(cfg, "Jupiter")
    out = {}
    for with_fpn in (True, False):
        d = Path(tempfile.mkdtemp(prefix="planetproc_noise_"))
        sources.write_ser(d / "t.ser", frames(with_fpn), bayer="RGGB")
        fs, _ = stack.extract(sources.open_source(str(d / "t.ser")), d / "w", cfg, lambda *a: None)
        out[with_fpn] = (fs,) + stack.stack(fs, cfg, prof, lambda *a: None)
    return out


def _hp(x):
    return x - cv2.GaussianBlur(x, (0, 0), 3)


def test_the_fixed_pattern_is_in_the_noise_image():
    for split in (False, True):
        old = core.SPLIT_ALIGN
        core.SPLIT_ALIGN = split
        try:
            for drift in (0.7, 3.0):
                out = _stacks(drift)
                fs, a, info = out[True]
                _, b, _ = out[False]
                lum = to_lum(a["image"])
                m = cv2.erode((lum > 0.4 * lum.max()).astype(np.uint8), np.ones((9, 9))) > 0
                true_left = _hp(lum - to_lum(b["image"]))[m].std()            # the pattern the stack holds
                with_pattern = _hp(to_lum(a["noise"]))[m].std()
                plain = _hp(to_lum(b["noise"]))[m].std()
                assert fs.info["fixed_pattern"]["measured_share"] > 0.5
                assert info["fixed_pattern_in_noise"] is not None, info
                if not split:
                    # the half-stacks' difference alone misses the pattern (with the split the
                    # halves' different shifts spread it: at 3 px drift it is a quarter as strong)
                    assert info["fixed_pattern_in_noise"] > 1.0, info
                    assert plain < 0.4 * true_left, (drift, plain, true_left)
                # with it the noise image matches what is left
                total = np.hypot(true_left, plain)
                assert 0.7 * total < with_pattern < 1.4 * total, (split, drift, with_pattern, true_left, plain)
        finally:
            core.SPLIT_ALIGN = old


def test_no_pattern_adds_little_and_survives_saving():
    out = _stacks(1.5, pattern=0.0)
    fs, a, info = out[True]
    assert info["fixed_pattern_in_noise"] is None or info["fixed_pattern_in_noise"] < 0.35, info
    d = Path(tempfile.mkdtemp(prefix="planetproc_noise_"))
    import shutil
    shutil.copy(fs.crops.filename, d / Path(fs.crops.filename).name)
    stack.save_frameset(fs, d)
    back = stack.load_frameset(d)
    assert back.fpn is not None and np.array_equal(back.fpn, fs.fpn)
    back.crops._mmap.close()



def test_the_noise_floor_raises_only_what_falls_short():
    rng = np.random.default_rng(3)
    white = rng.normal(0, 1.0, (128, 128)).astype(np.float32)
    smooth = cv2.GaussianBlur(white, (0, 0), 1.0) * 2.0      # less fine-scale noise than `white`
    up, gain = stack.noise_floor(smooth, white)
    assert gain > 1.5, gain
    f = np.hypot(np.fft.fftfreq(128)[:, None], np.fft.fftfreq(128)[None, :])
    fine = (f > 0.3) & (f < 0.5)

    def p(x):
        return float((np.abs(np.fft.fft2(x)) ** 2)[fine].mean())
    assert abs(p(up) / p(white) - 1) < 0.25, p(up) / p(white)          # fine scales raised to the floor
    coarse = (f > 0.01) & (f < 0.06)
    pc = float((np.abs(np.fft.fft2(up)) ** 2)[coarse].mean()) / float((np.abs(np.fft.fft2(smooth)) ** 2)[coarse].mean())
    assert abs(pc - 1) < 0.15, pc                                        # coarse scales, above the floor, kept
    same, g1 = stack.noise_floor(white, 0.5 * white)
    assert np.allclose(same, white, atol=1e-4) and g1 == 1.0             # nothing lowered
    rgb, _ = stack.noise_floor(np.dstack([smooth] * 3), np.dstack([white] * 3))
    assert rgb.shape == (128, 128, 3)


def test_alignment_points_get_the_floor():
    out = _stacks(1.5, pattern=0.0)
    _, a, info = out[True]
    assert info["alignment_points"] > 0 and info["noise_floor_gain"] is not None, info
    assert info["noise_floor_gain"] >= 1.0



def test_split_halves_see_independent_noise():
    rng = np.random.default_rng(5)
    a = rng.normal(0, 1.0, (96, 96)).astype(np.float32)
    even, odd = core._split_lums(a)
    assert even.shape == odd.shape == a.shape
    par = core._split_parity(96)
    # each image is made from its own half of the 2x2 blocks only
    b = a.copy()
    b[~par] += rng.normal(0, 1.0, int((~par).sum())).astype(np.float32)   # change only the odd blocks
    e2, o2 = core._split_lums(b)
    assert np.allclose(e2, even, atol=1e-6) and not np.allclose(o2, odd, atol=1e-3)


def test_alignment_points_on_bayer_frames_can_use_the_split():
    out = _stacks(1.5, pattern=0.0)
    assert out[False][2]["split_alignment"] is False                 # off by default
    old = core.SPLIT_ALIGN
    core.SPLIT_ALIGN = True
    try:
        out = _stacks(1.5, pattern=0.0)
    finally:
        core.SPLIT_ALIGN = old
    _, a, info = out[False]
    assert info["alignment_points"] > 0 and info["split_alignment"] is True, info
    assert np.isfinite(a["image"]).all() and a["noise"] is not None



def test_two_halves_tell_the_seeing_from_the_noise():
    rng = np.random.default_rng(9)
    true = rng.normal(0, 0.5, (2000, 3, 2))
    a = true + rng.normal(0, 0.3, true.shape)
    b = true + rng.normal(0, 0.3, true.shape)
    _, _, f, seeing, noise = core._shrink(a, b)
    assert np.allclose(seeing, 0.5, atol=0.04) and np.allclose(noise, 0.3, atol=0.03), (seeing, noise)
    assert np.allclose(f, 0.25 / (0.25 + 0.09), atol=0.05)



def test_the_share_of_frames_kept():
    assert stack.keep_share("auto") is None and stack.keep_share(None) is None
    assert stack.keep_share(0.5) == stack.keep_share(50) == stack.keep_share("50%") == stack.keep_share("0.5") == 0.5
    assert stack.keep_share(100) == 1.0 and stack.keep_share("1") == 1.0
    for bad in (0, -5, 150, "half"):
        try:
            stack.keep_share(bad)
        except ValueError:
            pass
        else:
            raise AssertionError(bad)
    rng = np.random.default_rng(1)
    even = 1 + rng.normal(0, 0.03, 1000)          # grades within a few % (as in real raw videos)
    uneven = np.exp(rng.normal(0, 0.12, 1000))    # seeing that comes and goes
    assert stack.grade_spread(even) < stack.EVEN_SPREAD < stack.UNEVEN_SPREAD < stack.grade_spread(uneven)
    assert stack._auto_keep(1000, stack.grade_spread(even)) == stack.EVEN_KEEP
    assert stack._auto_keep(1000, stack.grade_spread(uneven)) == 0.25
    assert stack._auto_keep(1000, None) == 0.25 and stack._auto_keep(200, 1.0) == 0.5
    mid = (stack.EVEN_SPREAD + stack.UNEVEN_SPREAD) / 2
    assert abs(stack._auto_keep(1000, mid) - (0.25 + stack.EVEN_KEEP) / 2) < 1e-9


def test_the_report_says_how_many_frames_and_why():
    out = _stacks(1.5, pattern=0.0)
    _, a, info = out[False]
    assert info["keep_how"] == "auto" and info["grade_spread"] is not None, info
    assert 0 < info["keep_fraction"] <= 1


if __name__ == "__main__":
    import traceback
    bad = 0
    for name, fn in sorted(globals().items()):
        if not name.startswith("test_") or not callable(fn):
            continue
        try:
            fn()
            print("ok  ", name)
        except Exception:  # noqa: BLE001
            bad += 1
            print("FAIL", name)
            traceback.print_exc()
    print("ALL OK" if not bad else f"{bad} FAILED")
    sys.exit(1 if bad else 0)
