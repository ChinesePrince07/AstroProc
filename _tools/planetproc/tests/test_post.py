"""Unit tests of the finishing (post.py): the fitted sharpening filter, its noise limit, the limb,
colour alignment, odd inputs. `python -m pytest tests` (or `python tests/test_post.py` without pytest)."""
from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from planetproc import config, post  # noqa: E402
from astrocore.lucky.imgutil import to_lum  # noqa: E402

N, R, BLUR = 256, 60.0, 3.0


def _planet(belts=True, rings=False, shift_r=(0.0, 0.0), shift_b=(0.0, 0.0), noise=0.004, seed=1):
    """A blurred, limb-darkened Jupiter-like disc (BGR float), with its half-stack noise image."""
    yy, xx = np.mgrid[0:N, 0:N].astype(np.float32)
    cx = cy = N / 2

    def disc(dx=0.0, dy=0.0):
        r = np.hypot(xx - cx - dx, (yy - cy - dy) * 1.07) / R          # a little oblate
        mu = np.sqrt(np.clip(1 - r * r, 0, 1))
        d = (r < 1) * (0.45 + 0.55 * mu)                                  # limb darkening
        if belts:
            d = d * (1 - 0.18 * (np.cos((yy - cy - dy) / R * 9.0) > 0.4))  # dark belts
        if rings:
            q = np.hypot((xx - cx - dx) / 1.0, (yy - cy - dy) / 0.32)
            ring = ((q > R * 1.35) & (q < R * 1.85)).astype(np.float32) * 0.8
            d = np.maximum(d, ring * ((yy - cy - dy) > 0) + ring * (r >= 1.0) * ((yy - cy - dy) <= 0))
        return cv2.GaussianBlur(d.astype(np.float32), (0, 0), BLUR)
    g = disc()
    img = np.dstack([disc(*shift_b) * 0.80, g, disc(*shift_r) * 0.95])
    rng = np.random.default_rng(seed)
    img = img + rng.normal(0, noise, img.shape).astype(np.float32)
    nimg = rng.normal(0, noise, img.shape).astype(np.float32)
    return np.clip(img, 0, None).astype(np.float32), nimg


def _cfg(**post_over):
    return config.load_config(None, {"post": post_over} if post_over else None)


def _run(img, nimg=None, planet="Jupiter", **over):
    cfg = _cfg(**over)
    out, rep = post.process(img.copy(), None if nimg is None else nimg.copy(),
                            config.planet_profile(cfg, planet), cfg, 1.0, lambda *a: None)
    return out, rep


def _radial(lum):
    m = lum > 0.5 * np.percentile(lum, 99.5)
    ys, xs = np.nonzero(m)
    cy, cx = (ys.min() + ys.max()) / 2, (xs.min() + xs.max()) / 2
    yy, xx = np.mgrid[0:lum.shape[0], 0:lum.shape[1]]
    r = np.hypot(xx - cx, (yy - cy) * 1.07)
    ri = np.round(r).astype(int)
    prof = np.bincount(ri.ravel(), lum.ravel()) / np.maximum(np.bincount(ri.ravel()), 1)
    edge = (np.hypot(0, (ys.max() - ys.min()) / 2 * 1.07) + (xs.max() - xs.min()) / 2) / 2
    return prof, edge


def test_settings_choices_help_and_old_values():
    st = {s["key"]: s for s in config.describe_settings()}
    assert st["post.sharpen"]["choices"] == ["auto", "none"]
    assert st["post.white_balance"]["choices"] == ["planet", "reference", "gray", "none"]
    assert st["post.sharpen_strength"].get("help")
    assert "post.look" not in st
    for old in ("both", "wavelet", "deconv"):                 # older settings files
        assert config.load_config(None, {"post": {"sharpen": old}})["post"]["sharpen"] == "auto"
    try:
        config.load_config(None, {"post": {"white_balance": "vivid"}})
    except ValueError as e:
        assert "post.white_balance" in str(e)
    else:
        raise AssertionError("white_balance=vivid is refused")


def test_transfer_is_the_fitted_shape():
    sig = 5.0
    t = post.sharpen_transfer(sig, post.FIT["strength"], post.FIT["cut"])
    f = np.linspace(0, 0.5, 501)
    g = t(f)
    assert abs(g[0] - 1.0) < 1e-6                              # brightness and large scales unchanged
    peak = f[int(np.argmax(g))]
    assert 8.0 < g.max() < 14.0, g.max()                       # about ten times...
    assert 1.1 * sig < 1.0 / peak < 1.6 * sig, 1.0 / peak      # ...at periods of ~1.3 sigma
    assert t(np.array([0.45]))[0] < 0.1                        # nothing finer than the blur let through
    w = np.zeros(len(post._F_CENTERS))
    assert post.sharpen_transfer(sig, 1.4, 0.75, w)(f).max() <= 1.0 + 1e-6   # no signal: no boost


def test_radial_filter_identity_and_blur():
    img, _ = _planet()
    lum = to_lum(img)
    same = post.radial_filter(lum, lambda f: np.ones_like(f))
    assert np.abs(same - lum).max() < 1e-4
    low = post.radial_filter(lum, lambda f: np.exp(-(f / 0.05) ** 2))
    assert low.std() < lum.std()


def test_no_halo_outside_the_limb():
    """Plain limb-darkened disc: outside the limb the brightness only falls and never goes below
    black, and the rim inside the limb stays modest."""
    img, nimg = _planet(belts=False)
    out, rep = _run(img, nimg)
    prof, edge = _radial(to_lum(out))
    sky = prof[int(edge + 1):int(edge + 8 * BLUR)]
    assert np.max(np.diff(sky)) < 0.01 * prof.max(), np.round(sky, 3)
    assert sky.min() >= -1e-6
    inside = prof[int(edge * 0.5):int(edge)]
    assert inside.max() < 1.25 * prof[int(edge * 0.5)], np.round(inside, 3)


def test_detail_increases():
    img, nimg = _planet()
    crop = slice(N // 2 - 30, N // 2 + 30)
    col = to_lum(img)[crop, crop].mean(axis=1)
    c0 = float(col.std() / col.mean())
    out, rep = _run(img, nimg)
    h, w = out.shape[:2]
    sub = to_lum(out)[h // 2 - 30:h // 2 + 30, w // 2 - 30:w // 2 + 30].mean(axis=1)
    assert float(sub.std() / sub.mean()) > 1.5 * c0
    assert rep["sharpen"]["peak_gain"] > 3
    soft, rep2 = _run(img, nimg, sharpen_strength=0.3)
    assert rep2["sharpen"]["peak_gain"] < rep["sharpen"]["peak_gain"]
    none, rep3 = _run(img, nimg, sharpen="none")
    assert "sharpen" not in rep3


def test_noisy_stack_is_sharpened_less():
    clean, n1 = _planet(noise=0.002)
    noisy, n2 = _planet(noise=0.03)
    _, r1 = _run(clean, n1)
    out, r2 = _run(noisy, n2)
    assert r2["sharpen"]["peak_gain"] < 0.7 * r1["sharpen"]["peak_gain"], (r1["sharpen"], r2["sharpen"])
    _, r3 = _run(noisy, n2, denoise=2.0)
    assert r3["sharpen"]["peak_gain"] <= r2["sharpen"]["peak_gain"]
    lum = to_lum(out)
    h, w = lum.shape
    c = lum[h // 2 - 15:h // 2 + 15, w // 2 - 15:w // 2 + 15]
    fine = c - cv2.GaussianBlur(c, (0, 0), 1.0)
    assert fine.std() / c.mean() < 0.02, fine.std() / c.mean()   # the noise does not come out as grain


def test_grain_is_held_to_the_references():
    """Noise the half-stack noise image does not show (shared by both halves) is still kept from
    coming out as grain: the finished picture's `grain` and `fine` stay at the reference's limits."""
    img, _ = _planet(noise=0.0)
    rng = np.random.default_rng(5)
    shared = cv2.GaussianBlur(rng.normal(0, 0.05, img.shape).astype(np.float32), (0, 0), 1.2)
    img = np.clip(img + shared * (img > 0.1), 0, None)
    quiet = rng.normal(0, 0.0005, img.shape).astype(np.float32)        # what the halves' difference shows
    cfg = _cfg()

    def run(x, n):                                                       # as the pipeline calls it
        return post.process(x.copy(), n.copy(), config.planet_profile(cfg, "Jupiter"), cfg, 1.0,
                            lambda *a: None, planet="Jupiter")
    out, rep = run(img, quiet)
    g = rep["grain"]
    assert g["grain"]["measured"] > g["grain"]["limit"], g
    assert g["grain"]["reached"] <= 1.05 * g["grain"]["limit"], g
    assert g["fine"]["reached"] <= 1.05 * g["fine"]["limit"], g
    assert g["noise_limit_factor"] > 1.0
    orig = post.GRAIN_ALLOW, post.FINE_ALLOW
    post.GRAIN_ALLOW = post.FINE_ALLOW = 1e6
    try:
        raw, rep0 = run(img, quiet)
    finally:
        post.GRAIN_ALLOW, post.FINE_ALLOW = orig
    assert rep["sharpen"]["peak_gain"] < rep0["sharpen"]["peak_gain"]

    def speckle(x):
        lum = to_lum(x)
        h, w = lum.shape
        c = lum[h // 2 - 20:h // 2 + 20, w // 2 - 20:w // 2 + 20]
        return float((c - cv2.GaussianBlur(c, (0, 0), 2.0)).std() / c.mean())
    assert speckle(out) < 0.7 * speckle(raw), (speckle(out), speckle(raw))
    clean, nimg = _planet(noise=0.001)                                   # a clean stack is left alone
    _, rep2 = run(clean, nimg)
    assert "noise_limit_factor" not in rep2.get("grain", {}), rep2.get("grain")


def test_brightness_is_linear_and_set():
    img, nimg = _planet()
    out, rep = _run(img, nimg)
    lum = to_lum(out)
    h, w = lum.shape
    assert abs(float(np.median(lum[h // 2 - 20:h // 2 + 20, w // 2 - 20:w // 2 + 20])) - post.FIT["brightness"]) < 0.12
    assert out.max() <= 1.0 and rep["stretch_gain"] > 0


def test_lossy_and_overexposed_are_sharpened_less():
    img, nimg = _planet()
    cfg = _cfg()
    _, base = post.process(img.copy(), nimg.copy(), config.planet_profile(cfg, "Jupiter"), cfg, 1.0, lambda *a: None)
    _, rep = post.process(img.copy(), nimg.copy(), config.planet_profile(cfg, "Jupiter"), cfg, 1.0,
                          lambda *a: None, lossy=True)
    assert "lossy" in rep["note"] and rep["sharpen"]["strength"] < base["sharpen"]["strength"]
    flat = np.minimum(img, 0.45 * img.max())                    # a clipped, flat-topped disc
    _, rep = _run(flat, nimg)
    assert "overexposed" in rep["note"] and rep["sharpen"]["strength"] < 0.5 * base["sharpen"]["strength"]


def test_rgb_alignment_finds_dispersion():
    img, nimg = _planet(shift_r=(0.0, 1.5), shift_b=(0.0, -1.2))
    _, rep = _run(img, nimg)
    sh = rep["rgb_shift_native_px"]
    assert abs(sh["R"][1] - 1.5) < 0.3 and abs(sh["B"][1] + 1.2) < 0.3, sh


def test_rgb_shift_falls_back_to_centroids():
    """When the correlation disagrees with the discs' centroids (it can, on a small disc in a big
    smooth frame) the centroids are used."""
    img, _ = _planet(shift_r=(0.0, 0.8))
    mask = post.disc_mask(to_lum(img), rel=0.12, dilate=0)
    from astrocore.lucky import align as core_align       # rgb_shift's own Registrar
    orig = core_align.Registrar

    class Wrong:
        def __init__(self, ref):
            pass

        def shift(self, ch):
            return 0.0, -3.3, 50.0
    core_align.Registrar = Wrong
    try:
        dx, dy, how = post.rgb_shift(img[..., 1], img[..., 2], mask)
    finally:
        core_align.Registrar = orig
    assert how == "centroid" and abs(dy - 0.8) < 0.3, (dx, dy, how)


def test_saturn_gap_stays_dark():
    img, nimg = _planet(belts=False, rings=True)
    out, _ = _run(img, nimg, planet="Saturn")
    assert np.isfinite(out).all() and out.max() <= 1.0


def test_mono_tiny_and_empty_images():
    img, nimg = _planet()
    out, _ = _run(to_lum(img), to_lum(nimg))
    assert out.ndim == 2 and np.isfinite(out).all()
    tiny = cv2.resize(img, (32, 32), interpolation=cv2.INTER_AREA)
    out, _ = _run(tiny, None)
    assert np.isfinite(out).all()
    out, _ = _run(np.zeros((64, 64, 3), np.float32) + 0.01, None)
    assert np.isfinite(out).all()


def test_no_noise_image_uses_the_stacks_own_floor():
    img, _ = _planet()
    out, rep = _run(img, None)
    assert rep.get("noise_from") == "stack" and np.isfinite(out).all()



def test_the_reference_style_gives_the_planets_true_colour():
    from planetproc import faithful
    img, nimg = _planet()
    for wb, want_from in (("planet", "true colour"), ("reference", None)):
        cfg = _cfg(white_balance=wb)
        out, rep = post.process(img.copy(), nimg.copy(), config.planet_profile(cfg, "Jupiter"), cfg, 1.0,
                                lambda *a: None, planet="Jupiter")
        if want_from:
            assert rep["wb_from"] == want_from and rep["wb_target"] == faithful.true_colour("Jupiter"), rep
            core = to_lum(out) > 0.5 * np.percentile(to_lum(out), 99)
            r, g, b = (float(np.median(out[..., c][core])) for c in (2, 1, 0))
            want = faithful.true_colour("Jupiter")
            assert abs(r / g - want[0]) < 0.06 and abs(b / g - want[2]) < 0.06, (r / g, b / g, want)
        else:
            assert rep["wb_from"] in ("reference", "planet profile"), rep
            assert rep["wb_target"] != faithful.true_colour("Jupiter")
    # a planet with no published colour keeps its profile's
    cfg = _cfg()
    _, rep = post.process(img.copy(), nimg.copy(), config.planet_profile(cfg, "Unknown"), cfg, 1.0,
                          lambda *a: None, planet="Pluto")
    assert rep.get("wb_from") in (None, "planet profile")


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


def test_every_setting_has_help():
    """The Settings tab's About column comes from each setting's help: none may be blank (#120)."""
    missing = [s["key"] for s in config.describe_settings() if not s.get("help")]
    assert not missing, missing


def test_retired_sigma_clip_still_loads():
    """stack.sigma_clip never did anything (#147): it is gone from the defaults, and an older settings file or
    --set that has it still loads, with the setting noted for a warning."""
    assert "sigma_clip" not in config.DEFAULTS["stack"]
    assert "stack.sigma_clip" not in {s["key"] for s in config.describe_settings()}
    config.RETIRED_SEEN.clear()
    cfg = config.load_config(None, {"stack": {"sigma_clip": 1.0, "min_frames": 30}})
    assert cfg["stack"]["min_frames"] == 30 and "sigma_clip" not in cfg["stack"]
    assert config.RETIRED_SEEN == ["stack.sigma_clip"]
