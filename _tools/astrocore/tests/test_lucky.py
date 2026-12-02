"""astrocore.lucky: the lucky-imaging core (from planetproc). planetproc's own tests and
its synthetic check cover the stacker end to end; these check the pieces without planetproc."""
from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from astrocore.lucky import align, imgutil, stack  # noqa: E402

S = 96
SETTINGS = {"keep_fraction": "auto", "min_frames": 5, "max_frames": 400, "preselect_fraction": 0.8,
            "drizzle": 1.0, "local_align": "auto", "split_alignment": False, "reference_frames": 10,
            "ap_size": "auto"}


def _disc(cx, cy, r=18, size=S, blur=1.2):
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    rr = np.hypot(xx - cx, yy - cy)
    d = np.where(rr < r, 0.5 + 0.2 * np.sin(xx / 3.0) * np.cos(yy / 4.0), 0.0).astype(np.float32)
    return cv2.GaussianBlur(d, (0, 0), blur) + 0.03


def _frameset(n=40, seed=1, times=None):
    rng = np.random.default_rng(seed)
    crops = np.empty((n, S, S), np.uint16)
    shifts = rng.normal(0, 1.0, (n, 2))
    blur = 1.0 + np.abs(rng.normal(0, 0.5, n))
    for k in range(n):
        img = _disc(S / 2 + shifts[k, 0], S / 2 + shifts[k, 1], blur=blur[k]) + rng.normal(0, 0.01, (S, S))
        crops[k] = (np.clip(img, 0, 1) * 60000).astype(np.uint16)
    q = np.array([imgutil.gradient_energy(c.astype(np.float32) / 60000, None) for c in crops], np.float32)
    z = np.zeros(n, np.int32)
    return stack.FrameSet(path="synthetic", n=n, size=S, bayer=None, channels=1, max_value=65535,
                          crops=crops, x0=z, y0=z, ok=np.ones(n, bool), quality=q,
                          level=np.full(n, 0.5 * 60000, np.float32), saturated=np.zeros(n, np.float32),
                          diam_frames=np.full(n, 36.0, np.float32), diameter=36.0, extent=36.0,
                          times=times, frame_shape=(S, S))


def test_registration_is_sub_pixel():
    ref = _disc(S / 2, S / 2)
    for dx, dy in ((1.3, -0.7), (-2.45, 3.1)):
        m = np.float32([[1, 0, dx], [0, 1, dy]])
        img = cv2.warpAffine(ref, m, (S, S), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
        sx, sy, q = align.register(ref, img)
        assert abs(sx - dx) < 0.08 and abs(sy - dy) < 0.08, (sx, sy, dx, dy)
        assert q > 4
        back = align.translate(img, sx, sy)
        assert np.abs(back - ref)[20:-20, 20:-20].mean() < 0.01


def test_stack_and_its_noise_image():
    fs = _frameset()
    res, info = stack.stack(fs, SETTINGS, log=lambda *a: None)
    assert info["frames_contributing"] >= 10 and info["rotation"] is None, info
    # aligned and scaled to the true disc, the stack is closer to it than its best single frame is
    truth = _disc(S / 2, S / 2, blur=1.0)

    def error(img):
        dx, dy, _ = align.register(truth, img)
        a = align.translate(img, dx, dy)[24:-24, 24:-24].ravel()
        t = truth[24:-24, 24:-24].ravel()
        k, c = np.polyfit(a, t, 1)
        return float(np.abs(k * a + c - t).mean())
    assert error(res["image"]) < 0.7 * error(res["best_frame"]), (error(res["image"]), error(res["best_frame"]))
    # the noise image is about as strong as one frame's noise over the frames stacked
    est = float(np.std(res["noise"][24:-24, 24:-24]))
    assert 0.3 * 0.01 / np.sqrt(info["frames_contributing"]) < est < 3 * 0.01 / np.sqrt(info["frames_contributing"])


def test_the_time_window_is_the_tools():
    fs = _frameset(times=np.arange(40) * 1.0)
    seen = {}

    def window(fs_, idx, log):
        seen["n"] = len(idx)
        return idx[:12], {"frames_in_window": 12}
    res, info = stack.stack(fs, SETTINGS, window, log=lambda *a: None)
    assert seen["n"] >= 30 and info["rotation"] == {"frames_in_window": 12}
    assert set(res["used"]) <= set(np.arange(40)[:40]) and info["frames_candidates"] == 12


def test_pool_and_saving(tmp_path):
    a = _frameset(seed=2)
    b = _frameset(n=30, seed=3)
    for f, d in ((a, tmp_path / "a"), (b, tmp_path / "b")):
        d.mkdir()
        mm = np.memmap(d / "crops.u16", dtype=np.uint16, mode="w+", shape=f.crops.shape)
        mm[:] = f.crops
        mm.flush()
        f.crops = mm
        stack.save_frameset(f, d)
    la, lb = stack.load_frameset(tmp_path / "a"), stack.load_frameset(tmp_path / "b")
    assert np.array_equal(np.asarray(la.crops), np.asarray(a.crops)) and la.diameter == a.diameter
    pool = stack.Pool([la, lb])
    assert pool.n == 70 and np.allclose(np.median(pool.quality[:40]), 1.0)
    assert np.array_equal(stack.prepare(pool, 45), stack.prepare(lb, 5))
    res, info = stack.stack(pool, SETTINGS, log=lambda *a: None)
    assert res is not None and info["frames_total"] == 70


def test_keep_share_and_hot_pixels():
    assert stack.keep_share("auto") is None and stack.keep_share(50) == stack.keep_share("50%") == 0.5
    raw = np.full((10, 10), 100, np.uint16)
    raw[4, 4] = 60000
    hot = np.zeros_like(raw, bool)
    hot[4, 4] = True
    assert imgutil.fix_hot_pixels(raw, hot, None)[4, 4] == 100
    m = imgutil.disc_mask(_disc(S / 2, S / 2), rel=0.15, dilate=0)
    assert abs(m.sum() - np.pi * 18 ** 2) < 0.15 * np.pi * 18 ** 2


# ---------------------------------------------------------------------------------------- 0.18
from astrocore.lucky import restore, sharpen  # noqa: E402


def _blurred_disc(sigma, size=160, r=50, rng=None):
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    rr = np.hypot(xx - size / 2, yy - size / 2)
    d = np.where(rr < r, 0.6, 0.0).astype(np.float32)
    out = cv2.GaussianBlur(d, (0, 0), sigma) + 0.02
    return out if rng is None else out + rng.normal(0, 0.003, out.shape).astype(np.float32)


def test_the_blur_measured_at_the_limb():
    for sigma in (1.5, 3.0):
        img = _blurred_disc(sigma)
        m = imgutil.disc_mask(img, rel=0.12, dilate=0)
        est = sharpen.estimate_psf_sigma(img, m)
        assert abs(est - sigma) < 0.25 * sigma, (sigma, est)


def test_sharpening_undoes_blur_and_holds_the_limb():
    img = _blurred_disc(2.0)
    t = sharpen.sharpen_transfer(2.0, 1.4, 0.75)
    assert t(np.array([0.0]))[0] == 1.0 and t(np.array([0.08]))[0] > 1.1
    out = sharpen.radial_filter(img, t)
    sd = sharpen.signed_distance(sharpen.target_region(img))
    held = sharpen.hold_limb(out, img, sd, 2.0)
    sky = sd < -3
    assert held[sky].min() >= img[sky].min() - 1e-6          # no dark moat outside the limb
    edge = lambda x: float(np.abs(np.diff(x[80, 20:60])).max())   # noqa: E731
    assert edge(held) > 1.2 * edge(img)                        # the limb is steeper


def test_diffraction_and_the_wiener_filter():
    fc = restore.diffraction_cutoff(90, 0.35)          # 90 mm at 0.35"/px
    assert 0.25 < fc < 0.3
    f = np.array([0.0, fc / 2, fc, 2 * fc])
    m = restore.diffraction_mtf(f, fc)
    assert m[0] == 1.0 and 0.35 < m[1] < 0.4 and m[2] == 0.0 and m[3] == 0.0
    centers = np.linspace(0.01, 0.49, 25)
    snr = 100.0 * np.exp(-centers / 0.05)
    h = np.exp(-(centers / 0.1) ** 2)
    g = restore.wiener_transfer(centers, snr, h, restore.supported_cutoff(centers, snr))
    assert g(0.05) > 1.0 and abs(g(0.45) - 1.0) < 1e-9       # boost where the signal is, none in the noise
    assert restore.supported_cutoff(centers, snr, fc=0.1) == 0.1


def test_the_blur_from_the_spectrum():
    centers = np.linspace(0.01, 0.49, 49)
    scene = 1e3 * centers ** -restore.SCENE_SLOPE
    h = np.exp(-(2 * np.pi * 1.5 * centers) ** 2 / 2)
    pn = np.full_like(centers, 1e-3)
    est = restore.blur_from_spectrum(centers, scene * h * h + pn, pn, 200.0)
    # anchored where the signal is least blurred: the coarsest ring of the anchor band
    k0 = int(np.argmax(centers >= restore.ANCHOR_F[0]))
    ok = (centers > centers[k0]) & (scene * h * h > 10 * pn)
    assert np.allclose(est[ok], (h / h[k0])[ok], rtol=0.02)


def test_the_channels_offset():
    g = _blurred_disc(1.5)
    r = cv2.warpAffine(g, np.float32([[1, 0, 1.4], [0, 1, -0.6]]), g.shape[::-1], flags=cv2.INTER_CUBIC)
    dx, dy, how = align.rgb_shift(g, r, imgutil.disc_mask(g, rel=0.12, dilate=0))
    assert how in ("registered", "centroid") and abs(dx - 1.4) < 0.15 and abs(dy + 0.6) < 0.15


# ---------------------------------------------------------------------------------------- 0.19
# A close-up of the Sun's or Moon's surface, no limb: a texture larger than the crop, a vignette
# fixed to the sensor (it doesn't move with the texture), whole-frame jitter, a seeing warp that
# changes from frame to frame, varying blur and noise.
CS = 192                   # the crop
BIG = 288                  # the texture


def _texture(seed=5):
    rng = np.random.default_rng(seed)
    t = cv2.GaussianBlur(rng.normal(0, 1, (BIG, BIG)).astype(np.float32), (0, 0), 1.6)
    t = t / t.std()
    yy, xx = np.mgrid[0:BIG, 0:BIG].astype(np.float32)
    for _ in range(6):        # a few darker spots (sunspots, crater floors)
        cx, cy, r = rng.uniform(40, BIG - 40), rng.uniform(40, BIG - 40), rng.uniform(4, 9)
        t -= 2.5 * np.exp(-((xx - cx) ** 2 + (yy - cy) ** 2) / (2 * r * r))
    return 0.5 + 0.06 * t


def _vignette():
    """Strong, off-centre and ringed, like an uneven solar filter's."""
    yy, xx = np.mgrid[0:CS, 0:CS].astype(np.float32)
    r2 = ((xx - CS * 0.3) ** 2 + (yy - CS * 0.4) ** 2) / CS ** 2
    rings = 1 + 0.15 * np.cos(np.hypot(xx - 60, yy - 80) / 9)
    return ((1.0 - 0.9 * r2) * rings).astype(np.float32)


def _warp(rng, amp):
    """A smooth random displacement field (px), about amp rms."""
    g = rng.normal(0, 1, (2, 5, 5)).astype(np.float32)
    f = np.stack([cv2.resize(c, (CS, CS), interpolation=cv2.INTER_CUBIC) for c in g])
    return amp * f / (f.std() + 1e-9)


def _closeup_frames(n=50, seed=11, jitter=4.0, warp=1.0):
    rng = np.random.default_rng(seed)
    tex = _texture()
    vig = _vignette()
    yy, xx = np.mgrid[0:CS, 0:CS].astype(np.float32)
    o = (BIG - CS) / 2
    frames, truth = [], []
    for k in range(n):
        sx, sy = rng.normal(0, jitter, 2)
        w = _warp(rng, warp)
        blur = 0.7 + abs(rng.normal(0, 0.6))
        img = cv2.remap(cv2.GaussianBlur(tex, (0, 0), blur), (xx + o + sx + w[0]).astype(np.float32),
                        (yy + o + sy + w[1]).astype(np.float32), cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT)
        img = img * vig + rng.normal(0, 0.006, (CS, CS)).astype(np.float32)
        frames.append((k, (np.clip(img, 0, 1) * 60000).astype(np.uint16)))
        truth.append((sx, sy))
    sharp = cv2.GaussianBlur(tex, (0, 0), 0.7)[int(o):int(o) + CS, int(o):int(o) + CS] * vig
    return frames, np.array(truth), sharp


def _error(img, truth, border=28):
    dx, dy, _ = align.register(truth, img, highpass=stack.SURFACE_HIGHPASS_PX)
    a = align.translate(img, dx, dy)[border:-border, border:-border].ravel()
    t = truth[border:-border, border:-border].ravel()
    k, c = np.polyfit(a, t, 1)
    return float(np.abs(k * a + c - t).mean())


def test_registration_on_surface_detail():
    """Under a ringed vignette fixed to the sensor, the high-passed frames lock onto the texture
    to a tenth of a pixel. (The partial whitening alone already keeps a plain correlation off the
    vignette: high-passing gains little there, 0.05 against 0.07 px; it matters for which patches
    have texture, the alignment points.)"""
    rng = np.random.default_rng(2)
    tex, vig = _texture(), _vignette()
    yy, xx = np.mgrid[0:CS, 0:CS].astype(np.float32)
    o = (BIG - CS) / 2

    def shot(dx, dy):
        img = cv2.remap(tex, (xx + o + dx).astype(np.float32), (yy + o + dy).astype(np.float32), cv2.INTER_CUBIC)
        return img * vig + rng.normal(0, 0.006, (CS, CS)).astype(np.float32)
    ref = shot(0, 0)
    errs = {None: [], stack.SURFACE_HIGHPASS_PX: []}
    for dx, dy in ((3.3, -2.1), (-6.4, 4.7), (1.2, 7.9), (-9.0, -3.0)):
        img = shot(dx, dy)
        for hp in errs:
            sx, sy, _ = align.register(ref, img, highpass=hp)      # img(x) = ref(x + d): measures -d
            errs[hp].append(np.hypot(sx + dx, sy + dy))
    assert max(errs[stack.SURFACE_HIGHPASS_PX]) < 0.1, errs
    assert np.mean(errs[stack.SURFACE_HIGHPASS_PX]) <= np.mean(errs[None]) + 0.005, errs


def test_stacking_a_closeup(tmp_path):
    frames, _shifts, truth = _closeup_frames(warp=2.0)
    fs = stack.extract_surface(frames, len(frames), tmp_path, max_value=65535)
    assert fs.surface and fs.size == CS and fs.ok.all() and (fs.quality > 0).all()
    res, info = stack.stack(fs, SETTINGS, log=lambda *a: None)
    assert info["surface"] and info["alignment_points"] >= 16 and info["uncovered_border_px"] > 0, info
    glob, ginfo = stack.stack(fs, dict(SETTINGS, local_align=False), log=lambda *a: None)
    assert ginfo["alignment_points"] == 0
    e_local, e_glob, e_best = _error(res["image"], truth), _error(glob["image"], truth), _error(res["best_frame"], truth)
    # the stack beats its best frame, and the alignment points (each part of the frame aligned on
    # its own) beat aligning the frame as one
    assert e_local < 0.7 * e_best, (e_local, e_best)
    assert e_local < 0.92 * e_glob, (e_local, e_glob)      # 0.75-0.90 over five other seeds
    # the sharper frames grade higher: the grade follows the blur, not the brightness
    frames2, _, _ = _closeup_frames(n=6, seed=3, jitter=0.0, warp=0.0)
    soft = [(k, cv2.GaussianBlur(f, (0, 0), 2.0)) for k, f in frames2]
    a = stack.extract_surface(frames2, 6, tmp_path / "a")
    b = stack.extract_surface(soft, 6, tmp_path / "b")
    assert (a.quality > 2 * b.quality).all()


def test_frame_kind_and_saving_a_closeup(tmp_path):
    assert imgutil.frame_kind(_disc(S / 2, S / 2)) == "disc"
    frames, _, _ = _closeup_frames(n=5)
    lum = frames[0][1].astype(np.float32) / 60000
    assert imgutil.frame_kind(lum) == "surface"
    term = lum.copy()
    term[:, : CS // 3] *= 0.02                             # a terminator's shadow across it
    assert imgutil.frame_kind(term) == "surface"
    yy, xx = np.mgrid[0:CS, 0:CS].astype(np.float32)
    arc = np.where(np.hypot(xx - CS * 1.4, yy - CS / 2) < CS, lum, 0.0).astype(np.float32)   # the limb's arc
    assert imgutil.frame_kind(arc) == "surface"
    fs = stack.extract_surface(frames, 5, tmp_path)
    stack.save_frameset(fs, tmp_path)
    back = stack.load_frameset(tmp_path)
    assert back.surface and np.array_equal(np.asarray(back.crops), np.asarray(fs.crops))
    try:
        stack.Pool([back, _frameset()])
    except ValueError:
        pass
    else:
        raise AssertionError("a close-up pooled with a disc")
