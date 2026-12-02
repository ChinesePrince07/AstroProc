"""astrocore.lucky.flats: flats for video. Synthetic sensors throughout: a ringed, off-centre
vignette like an uneven solar filter's, dust shadows, the Bayer colours' own gains with a second
green 2 % brighter than the first, an offset, and noise."""
from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from astrocore.lucky import flats, stack  # noqa: E402
from test_lucky import BIG, CS, SETTINGS, _texture, _warp  # noqa: E402

H, W = 160, 208
OFFSET = 512.0                     # the sensor's offset (raw units)
GAINS = {"R": 0.9, "G1": 1.0, "G2": 1.02, "B": 0.8}


def _optics(h=H, w=W, dust=True):
    """What stays put on the sensor: the vignette, a solar filter's rings, dust shadows."""
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    r2 = ((xx - w * 0.35) ** 2 + (yy - h * 0.45) ** 2) / (w * w)
    g = (1.0 - 0.8 * r2) * (1 + 0.08 * np.cos(np.hypot(xx - 0.6 * w, yy - 0.3 * h) / 7))
    if dust:
        for cx, cy, r, depth in ((0.3, 0.3, 6, 0.25), (0.7, 0.6, 9, 0.15), (0.5, 0.8, 4, 0.3)):
            d = np.hypot(xx - cx * w, yy - cy * h)
            g *= 1 - depth * np.exp(-((d - r) / 2.0) ** 2)        # a dust donut
    return g.astype(np.float32)


def _colour_gains(h=H, w=W):
    """RGGB: each position's own gain, the second green 2 % above the first."""
    c = np.empty((h, w), np.float32)
    c[0::2, 0::2], c[0::2, 1::2] = GAINS["R"], GAINS["G1"]
    c[1::2, 0::2], c[1::2, 1::2] = GAINS["G2"], GAINS["B"]
    return c


def _shots(level, n, seed, response, dark=0.0):
    rng = np.random.default_rng(seed)
    out = []
    for _ in range(n):
        sig = level * response
        f = OFFSET + dark + sig + rng.normal(0, 1, sig.shape) * np.sqrt(sig + 25)
        out.append(np.clip(np.rint(f), 0, 65535).astype(np.uint16))
    return out


def _masters(bayer="RGGB", dust=True):
    resp = _optics(dust=dust) * (_colour_gains() if bayer else 1.0)
    flat_frames = _shots(30000, 24, 1, resp, dark=40.0)       # flat-dark: the offset plus a little dark current
    fd_frames = _shots(0, 24, 2, np.zeros_like(resp), dark=40.0)
    flat, frep = flats.combine_frames(lambda: iter(flat_frames))
    fd, _ = flats.combine_frames(lambda: iter(fd_frames))
    return flat, fd, resp, frep


def _bayer_frameset(raw_frames, tmp_path, bayer="RGGB"):
    fs = stack.extract_surface(list(enumerate(raw_frames)), len(raw_frames), tmp_path, bayer=bayer,
                               max_value=65535, size=min(H, W))
    return fs


def _planes(cfa_img, h0=0, w0=0):
    """The four Bayer positions of an RGGB crop starting at (h0, w0) (both even)."""
    return {"R": cfa_img[0::2, 0::2], "G1": cfa_img[0::2, 1::2], "G2": cfa_img[1::2, 0::2], "B": cfa_img[1::2, 1::2]}


def test_combining_a_calibration_video():
    flat, fd, resp, rep = _masters()
    assert rep["frames"] == 24 and rep["clipped_fraction"] < 0.02, rep
    want = OFFSET + 40 + 30000 * resp
    assert np.abs(flat / want - 1).max() < 0.01
    assert abs(float(fd.mean()) - (OFFSET + 40)) < 1.0
    with pytest.raises(ValueError):
        flats.combine_frames(lambda: iter([np.zeros((4, 4)), np.zeros((4, 6))]))


def test_the_flat_takes_out_vignetting_dust_and_rings(tmp_path):
    """A uniform light through the same sensor comes out flat within its noise in every colour, and
    the two greens alike (one scale for both); the colours keep their balance otherwise (each
    colour scaled to 1 at its 95th percentile, so the flat adds no colour cast)."""
    flat, fd, resp, _ = _masters()
    master, rep = flats.master_flat(flat, "RGGB", flat_dark=fd)
    assert rep["offset"] == "flat-dark" and rep["unusable_share"] == 0
    assert abs(rep["green_ratio"] - 1.02) < 0.002, rep          # the sensor's greens, as the flat saw them
    lights = _shots(8000, 16, 7, resp)
    dark = np.full((H, W), OFFSET, np.float32)                   # the lights' own dark: just the offset here
    fs = _bayer_frameset(lights, tmp_path / "a")
    fs.master = dark
    before = np.mean([stack.prepare(fs, i, as_cfa=True) for i in range(fs.n)], 0)
    flats.attach(fs, master)
    after = np.mean([stack.prepare(fs, i, as_cfa=True) for i in range(fs.n)], 0)
    pb, pa = _planes(before), _planes(after)
    for c in pa:
        spread_b = float(np.std(pb[c]) / np.mean(pb[c]))
        spread_a = float(np.std(pa[c]) / np.mean(pa[c]))
        assert spread_b > 0.08 and spread_a < 0.006, (c, spread_b, spread_a)
    ratio = float(np.mean(pa["G2"]) / np.mean(pa["G1"]))
    assert abs(ratio - 1.0) < 0.001, ratio
    # with a scale for each green the flat forgets their difference, and it stays in the lights
    each = (flat - fd).astype(np.float32)
    for _c, (dy, dx) in {"R": (0, 0), "G1": (0, 1), "G2": (1, 0), "B": (1, 1)}.items():
        each[dy::2, dx::2] /= np.percentile(each[dy::2, dx::2], 95)
    fs.flat = each
    pe = _planes(np.mean([stack.prepare(fs, i, as_cfa=True) for i in range(fs.n)], 0))
    assert abs(float(np.mean(pe["G2"]) / np.mean(pe["G1"])) - 1.02) < 0.002


def test_debayered_frames_and_a_flat_of_ones(tmp_path):
    """Debayered (the stacker's colour path): a flat of ones changes nothing; the real flat evens
    the colour frame too."""
    flat, fd, resp, _ = _masters()
    lights = _shots(8000, 2, 9, resp)
    fs = _bayer_frameset(lights, tmp_path)
    fs.master = np.full((H, W), OFFSET, np.float32)
    plain = stack.prepare(fs, 0)
    flats.attach(fs, np.ones((H, W), np.float32))
    ones = stack.prepare(fs, 0)
    assert np.array_equal(ones, plain)
    flats.attach(fs, flats.master_flat(flat, "RGGB", flat_dark=fd)[0])
    img = stack.prepare(fs, 0)[8:-8, 8:-8]
    for c in range(3):
        assert np.std(img[..., c]) / np.mean(img[..., c]) < 0.03, c
    assert np.std(plain[8:-8, 8:-8, 1]) / np.mean(plain[8:-8, 8:-8, 1]) > 0.08


def test_the_flat_dark_matters():
    """Without its flat-dark (nor a bias) the flat keeps the offset, and dividing by it leaves a
    weaker vignette in the frames; with the black level given instead, nearly as good."""
    flat, fd, resp, _ = _masters(bayer=None)
    light = OFFSET + 8000 * resp

    def residual(master):
        out = (light - OFFSET) / master
        return float(np.std(out) / np.mean(out))
    good = residual(flats.master_flat(flat, None, flat_dark=fd)[0])
    none, rep = flats.master_flat(flat, None)
    assert rep["offset"] == "black level"
    black = residual(flats.master_flat(flat, None, black=OFFSET)[0])
    assert good < 0.002 and black < 0.003 and residual(none) > 2 * black, (good, black, residual(none))
    with pytest.raises(ValueError):
        flats.master_flat(flat, None, flat_dark=fd[:10])


def test_the_field_beyond_a_filter_is_left_alone():
    flat, fd, _resp, _ = _masters(bayer=None)
    flat = flat.copy()
    flat[:, :20] = fd[:, :20]                 # no light there: beyond the image circle
    master, rep = flats.master_flat(flat, None, flat_dark=fd)
    assert np.isfinite(master).all() and np.all(master[:, :20] == 1.0)
    assert 0.08 < rep["unusable_share"] < 0.11, rep


def test_a_closeup_stacked_through_its_flat(tmp_path):
    """A close-up of the Sun's surface whose texture moves under the dust and vignette while they
    stay put: through its flat the stack matches the texture's truth; without it, the dust and the
    vignette are in the stack."""
    rng = np.random.default_rng(4)
    tex = _texture()
    resp = _optics(CS, CS)
    yy, xx = np.mgrid[0:CS, 0:CS].astype(np.float32)
    o = (BIG - CS) / 2
    frames = []
    for k in range(40):
        sx, sy = rng.normal(0, 4.0, 2)
        w = _warp(rng, 1.0)
        img = cv2.remap(cv2.GaussianBlur(tex, (0, 0), 0.7 + abs(rng.normal(0, 0.5))),
                        (xx + o + sx + w[0]).astype(np.float32), (yy + o + sy + w[1]).astype(np.float32),
                        cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT)
        sig = img * resp * 40000
        f = OFFSET + sig + rng.normal(0, 1, sig.shape) * np.sqrt(sig + 25)
        frames.append((k, np.clip(np.rint(f), 0, 65535).astype(np.uint16)))
    flat_frames = _shots(30000, 16, 3, resp)
    flat, _ = flats.combine_frames(lambda: iter(flat_frames))
    master, _ = flats.master_flat(flat, None, black=OFFSET)
    truth = cv2.GaussianBlur(tex, (0, 0), 0.7)[int(o):int(o) + CS, int(o):int(o) + CS]

    def err(img, border=28):
        from astrocore.lucky import align
        dx, dy, _ = align.register(truth, img, highpass=stack.SURFACE_HIGHPASS_PX)
        a = align.translate(img, dx, dy)[border:-border, border:-border]
        t = truth[border:-border, border:-border]
        k, c = np.polyfit(a.ravel(), t.ravel(), 1)
        return float(np.abs(k * a + c - t).mean())

    plain = stack.extract_surface(frames, len(frames), tmp_path / "plain", max_value=65535)
    plain.master = np.full((CS, CS), OFFSET, np.float32)
    r0, _ = stack.stack(plain, SETTINGS, log=lambda *a: None)
    fl = stack.extract_surface(frames, len(frames), tmp_path / "flat", max_value=65535)
    flats.attach(fl, master, pedestal=OFFSET)                 # no dark: the pedestal comes off first
    r1, info = stack.stack(fl, SETTINGS, log=lambda *a: None)
    e0, e1 = err(r0["image"]), err(r1["image"])
    assert info["surface"] and e1 < 0.4 * e0, (e1, e0)          # 0.006 against 0.029
    # kept with the capture's frames
    stack.save_frameset(fl, tmp_path / "flat")
    back = stack.load_frameset(tmp_path / "flat")
    assert np.array_equal(back.flat, fl.flat) and back.pedestal == OFFSET
    assert np.array_equal(stack.prepare(back, 3), stack.prepare(fl, 3))
    with pytest.raises(ValueError):
        flats.attach(fl, master[:-2])


def _rec(kind, **k):
    r = {"cal_type": kind, "camera": "ZWO ASI178MC", "width": 3096, "height": 2080, "bit_depth": 16,
         "gain": 100, "exposure_ms": 2.0, "start_utc": "2026-06-01T15:00:00+00:00", "files": [f"{kind}.ser"]}
    r.update(k)
    return r


def test_matching_a_flat_and_its_flat_dark():
    cap = {"camera": "ZWO ASI178MC", "width": 3096, "height": 2080, "bit_depth": 16, "gain": 200,
           "exposure_ms": 0.5, "start_utc": "2026-06-01T16:30:00+00:00"}
    same = _rec("flat", files=["same.ser"])
    later = _rec("flat", start_utc="2026-06-03T15:00:00+00:00", files=["later.ser"])
    roi = _rec("flat", width=1024, height=768, files=["roi.ser"])
    df = _rec("darkflat", start_utc="2026-06-01T15:05:00+00:00", files=["df.ser"])
    dk = _rec("dark", files=["dark.ser"])
    other_gain = _rec("darkflat", gain=300, files=["df300.ser"])
    m = flats.match(cap, [later, roi, same, dk, other_gain, df])
    assert m["flat"] is same and m["same_session"] and m["flat_dark"] is df and m["note"] is None, m
    # a dark at the flat's gain and exposure stands in for a dark flat
    m = flats.match(cap, [same, dk, other_gain])
    assert m["flat_dark"] is dk and m["flat_dark_kind"] == "dark"
    # nothing at the flat's gain and exposure: a bias, else the black level, with a note
    m = flats.match(cap, [same, _rec("bias", exposure_ms=0.001, files=["b.ser"])])
    assert m["flat_dark_kind"] == "bias" and "bias" in m["note"]
    m = flats.match(cap, [same, other_gain])
    assert m["flat_dark"] is None and "black level" in m["note"]
    # another session only when allowed, with a note; never another frame size or camera
    assert flats.match(cap, [later, roi]) is None
    m = flats.match(cap, [later, roi], max_days=3)
    assert m["flat"] is later and not m["same_session"] and "another session" in m["note"], m
    assert flats.match(cap, [_rec("flat", camera="ZWO ASI290MM")], max_days=30) is None
    assert flats.match(cap, [_rec("flat", bit_depth=8)]) is None
    # dates only: the same date is the same session
    dated = {k: v for k, v in cap.items() if k != "start_utc"}
    dated["date"] = "2026-06-01"
    assert flats.match(dated, [_rec("flat", start_utc=None, date="2026-06-01")])["same_session"]
    assert flats.match(dated, [_rec("flat", start_utc=None, date="2026-06-02")]) is None


def test_the_green_code_and_colour_frames():
    assert flats.cfa_of("RGGB") == [[0, 1], [3, 2]] and flats.cfa_of("BGGR") == [[2, 1], [3, 0]]
    assert flats.cfa_of(None) is None
    rgb = np.ones((20, 30, 3), np.float32) * np.array([2.0, 4.0, 8.0], np.float32)
    n = flats.normalise(rgb, None)
    assert n.shape == rgb.shape and np.allclose(n, 1.0)
