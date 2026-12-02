"""astrocore.lucky: the shared pieces for lunarproc (and solarproc). The synthetic Moon, its lit share,
north from its lit side and from its drift less its own motion, the light path's Moon names, the edge
measured on the lit limb only, colour filters named and grouped into colour sets, the channels
registered and combined, the mineral colour, filters from file names and capture settings, and the
shared pipeline's DiscTool."""
from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from astrocore import disks, sunmoon  # noqa: E402
from astrocore.lucky import (captures, colour, disctool, lightpath, lrgb, orient, sharpen, sources,  # noqa: E402
                             synthetic)
from astrocore.lucky.imgutil import to_lum  # noqa: E402

T = dt.datetime(2026, 5, 26, 2, 0, tzinfo=dt.timezone.utc)
SITE = {"lat": 51.48, "lon": 0.0, "h": 0.0}


def _turned(img, deg, centre):
    M = cv2.getRotationMatrix2D(centre, deg, 1.0)
    h, w = img.shape[:2]
    return cv2.warpAffine(img, M, (w, h), flags=cv2.INTER_CUBIC, borderValue=0.01)


# --------------------------------------------------------------------------- the synthetic Moon
@pytest.mark.parametrize("phase", [0.0, 60.0, 120.0])
def test_synthetic_moon_any_phase(phase):
    m = synthetic.moon(300, 320, 160, 150, 110, phase_deg=phase, seed=1)
    f = disks.fit_limb(m)
    assert f["ok"] and f["r"] == pytest.approx(110, rel=0.01) and abs(f["cx"] - 160) < 1.5
    share = disks.lit_share(m, f)
    assert share == pytest.approx((1 + np.cos(np.radians(phase))) / 2, abs=0.05), share


def test_synthetic_moon_colour():
    m = synthetic.moon(300, 320, 160, 150, 110, phase_deg=30, colour=1.0, seed=2)
    assert m.shape == (300, 320, 3)
    lum = m.mean(axis=2)
    inside = lum > 0.2 * lum.max()
    br = (m[..., 0] - m[..., 2])[inside] / lum[inside]
    assert np.percentile(br, 95) > 0.03 and np.percentile(br, 5) < -0.02          # blue maria, warmer highlands
    frames, _b, _s = synthetic.capture(m, 3, seed=3, bayer="RGGB", max_value=4095)
    assert frames[0].ndim == 2 and frames[0].dtype == np.uint16


# --------------------------------------------------------------------------- orientation
def test_north_from_the_lit_side():
    md = sunmoon.moon_disc(T, SITE)
    truth = synthetic.moon(340, 400, 200, 170, 110, phase_deg=md["phase_angle_deg"],
                           bright_pa_deg=md["bright_limb_pa_deg"], seed=4)
    for cam in (0.0, 25.0, -70.0):
        img = _turned(truth, cam, (200.0, 170.0))
        f = disks.fit_limb(img)
        lit = img > f["sky"] + 0.2 * (f["level"] - f["sky"])
        b = orient.north_from_bright_limb(lit, f["cx"], f["cy"], f["r"], md["bright_limb_pa_deg"])
        assert b["ok"] and abs(((b["rotation_deg"] + cam) + 180) % 360 - 180) < 3.0, (cam, b)
    full = synthetic.moon(300, 300, 150, 150, 100, phase_deg=0, seed=5)
    f = disks.fit_limb(full)
    assert not orient.north_from_bright_limb(full > 0.1, f["cx"], f["cy"], f["r"], 0.0)["ok"]


def test_drift_offset_moon_and_sun():
    m = orient.drift_offset_deg("moon", T, SITE)
    s = orient.drift_offset_deg("sun", T, SITE)
    assert 0.1 < abs(m["offset_deg"]) < 3 and 0.2 < m["own_arcsec_s"][0] < 0.8      # east: about 0.5"/s, less or more seen from a site
    assert abs(s["offset_deg"]) < 0.2
    assert m["sky_arcsec_s"] == pytest.approx(15.041 * np.cos(np.radians(sunmoon.moon_disc(T)["dec"])), rel=0.02)


def test_rotate_crop_whole_disc():
    m = synthetic.moon(300, 320, 150, 160, 100, phase_deg=40, seed=6)
    f = disks.fit_limb(m)
    out, rep = orient.rotate_crop(m, f, 30.0, 0.1)
    assert abs(out.shape[0] - 220) <= 2 and out.shape[0] == out.shape[1] and rep["rotation_deg"] == 30.0


# --------------------------------------------------------------------------- light path and the edge
def test_lightpath_moon_names():
    m = synthetic.moon(200, 200, 100, 100, 70, phase_deg=30, seed=7)
    red = np.dstack([0.05 * m, 0.08 * m, m])
    mask = disks.circle_mask(m.shape, 100, 100, 60)
    assert lightpath.guess(red, mask)["light"] == "h-alpha"                         # the Sun's name, unchanged
    assert lightpath.guess(red, mask, body="moon")["light"] == "red"
    grey = np.dstack([m, m, m])
    assert lightpath.guess(grey, mask, body="moon")["light"] == "white-light"
    assert lightpath.choose("white-light", {"light": "red", "reason": "x"})["disagreement"]
    assert lightpath.choose("ir-pass", {"light": "red", "reason": "x"})["disagreement"] is None


def test_psf_measured_on_the_lit_limb_only():
    truth = synthetic.moon(300, 300, 150, 150, 110, phase_deg=70, seed=8)
    blurred = cv2.GaussianBlur(truth, (0, 0), 1.6)
    f = disks.fit_limb(blurred)
    mask = disks.circle_mask(blurred.shape, f["cx"], f["cy"], f["r"]).astype(np.uint8)
    lit = blurred > f["sky"] + 0.2 * (f["level"] - f["sky"])
    where = cv2.dilate(lit.astype(np.uint8), np.ones((29, 29), np.uint8)) > 0
    s_lit = sharpen.estimate_psf_sigma(blurred, mask, where)
    assert s_lit == pytest.approx(1.6, abs=0.45), s_lit
    assert sharpen.estimate_psf_sigma(blurred, mask) == sharpen.estimate_psf_sigma(blurred, mask, None)
    out, rep = sharpen.sharpen_disc(blurred, None, f, where=where)
    assert rep["blur"] == "measured at the limb" and out.shape == blurred.shape


# --------------------------------------------------------------------------- colour sets
@pytest.mark.parametrize("text,ch", [("Red", "R"), ("R", "R"), ("Blue 2", "B"), ("Lum", "L"), ("Clear", "L"),
                                     ("UV/IR cut", "L"), ("IR685", "IR"), ("IR-pass 742 nm", "IR"), ("ZWO G", "G"),
                                     ("685nm IR", "IR"), ("Ha", None), ("OIII", None), ("L-Pro", None), (None, None)])
def test_channel_of(text, ch):
    assert lrgb.channel_of(text) == ch


def _rec(i, flt, minute, folder="Moon/2026-05-26", **kw):
    t = T + dt.timedelta(minutes=minute)
    return {"id": f"{folder}/c{i}", "filter": flt, "camera": "Mono", "width": 400, "height": 340,
            "start_utc": captures.fmt_utc(t.timestamp()), **kw}


def test_colour_sets_grouped():
    recs = [_rec(0, "R", 0), _rec(1, "G", 1), _rec(2, "B", 2), _rec(3, "L", 3),     # one LRGB set
            _rec(4, "R", 40), _rec(5, "G", 41),                                       # no blue: none
            _rec(6, "R", 80), _rec(7, "G", 81), _rec(8, "B", 82), _rec(9, "R", 83), _rec(10, "G", 84),
            _rec(11, "B", 85),                                                        # two RGB sets in a row
            _rec(12, "R", 120, bayer="RGGB"), _rec(13, "G", 121, bayer="RGGB"), _rec(14, "B", 122, bayer="RGGB")]
    sets = lrgb.colour_sets(recs, 15 * 60)
    assert [sorted(s["channels"]) for s in sets] == [["B", "G", "L", "R"], ["B", "G", "R"], ["B", "G", "R"]]
    assert lrgb.set_id(sets[0]["members"]) == "Moon/2026-05-26/colour_0200-0203"
    assert lrgb.reference_channel(sets[0]["channels"]) == "L" and lrgb.reference_channel({"R": 1, "G": 1}) == "G"


def _channels(rot=(0.0, 0.5, 1.0, 1.5), shift=(0, 1.5, -2.0, 0.7)):
    md = sunmoon.moon_disc(T, SITE)
    t = synthetic.moon(340, 400, 195, 168, 110, phase_deg=md["phase_angle_deg"], bright_pa_deg=md["bright_limb_pa_deg"],
                       colour=1.0, seed=6)
    src = {"R": t[..., 2], "G": t[..., 1], "B": t[..., 0], "L": t.mean(axis=2)}
    out = {}
    for (c, img), a, s in zip(src.items(), rot, shift, strict=True):
        M = cv2.getRotationMatrix2D((195.0, 168.0), a, 1.0)
        M[0, 2] += s
        out[c] = cv2.GaussianBlur(cv2.warpAffine(img, M, (400, 340), flags=cv2.INTER_CUBIC, borderValue=0.01),
                                  (0, 0), 1.2)
    return t, out


def test_register_and_combine_lrgb():
    t, ch = _channels()
    reg, rep = lrgb.register(ch, "L")
    assert all(c in reg for c in "RGBL")
    assert rep["R"]["theta_deg"] == pytest.approx(-1.5, abs=0.1) and rep["B"]["theta_deg"] == pytest.approx(-0.5, abs=0.1)
    assert all(rep[c]["residual_px_after"] < 0.1 for c in "RGB")
    f = disks.fit_limb(reg["L"])
    mask = disks.circle_mask(reg["L"].shape, f["cx"], f["cy"], 0.9 * f["r"]) & (reg["L"] > 0.2 * reg["L"].max())
    img, crep = lrgb.combine(reg, mask)
    assert img.shape == (340, 400, 3) and crep["luminance"] == "L"
    # the brightness is L's (on RGB's level), the colour RGB's: grey on average, the maria bluer
    lum = to_lum(img)
    assert np.corrcoef(lum[mask], reg["L"][mask])[0, 1] > 0.99
    med = np.median(img[mask], axis=0)
    assert abs(med[0] / med[2] - 1) < 0.03
    mono, _r = lrgb.combine({c: reg[c] for c in "RGB"}, mask)
    assert "luminance" not in _r and mono.shape == img.shape


def test_mineral_raises_colour_keeps_brightness():
    m = synthetic.moon(260, 260, 130, 130, 100, phase_deg=20, colour=1.0, seed=9)
    rng = np.random.default_rng(0)
    noisy = np.clip(m + rng.normal(0, 0.004, m.shape), 0, None).astype(np.float32)
    mask = to_lum(noisy) > 0.3 * to_lum(noisy).max()
    out, rep = colour.mineral(noisy, strength=4.0, mask=mask)
    L0, r0 = colour.chroma_ratios(noisy)
    L1, r1 = colour.chroma_ratios(out)
    assert np.allclose(to_lum(out)[mask], to_lum(noisy)[mask], rtol=0.02)
    spread0 = np.std(cv2.GaussianBlur(r0[..., 0], (0, 0), 3)[mask])
    spread1 = np.std(cv2.GaussianBlur(r1[..., 0], (0, 0), 3)[mask])
    assert spread1 > 2.5 * spread0                                    # the colour raised ...
    assert rep["colour_noise_after"] < 2.0 * rep["colour_noise_before"]  # ... its noise much less so
    grey, rg = colour.mineral(to_lum(m), 3.0)
    assert grey.ndim == 2 and "skipped" in rg


# --------------------------------------------------------------------------- filters of captures
def test_filters_from_names_and_settings(tmp_path):
    assert captures.filter_from_name("Moon_221015_R") == "R"
    assert captures.filter_from_name("jup_IR685") == "IR685"
    assert captures.filter_from_name("sun_1400") is None and captures.filter_from_name("moon_b_2200") is None
    frames = [np.full((40, 50), 100, np.uint16)] * 3
    p = tmp_path / "Moon" / "moon_2200.ser"
    p.parent.mkdir(parents=True)
    sources.write_ser(p, frames, instrument="Mono", times=T.timestamp() + np.arange(3) * 0.1)
    p.with_name("moon_2200.CameraSettings.txt").write_text("[Mono]\nGain=100\nFilter=Blue\n")
    assert captures.video_record(p)["filter"] == "Blue"
    q = tmp_path / "Moon" / "moon_G_2201.ser"
    sources.write_ser(q, frames, instrument="Mono", times=T.timestamp() + np.arange(3) * 0.1)
    assert captures.video_record(q)["filter"] == "G"


def test_disctool_spec():
    T_ = disctool.DiscTool(tool="lunarproc", version="0.1.0", body="moon", target="Moon", finish=None,
                           site_of=lambda c: None, targets_of=lambda c: {"Moon": []}, non_defaults=lambda c: {},
                           write_json=None, eclipse_label="lunar eclipse", mask_moon=False, colour_sets=True)
    assert T_.possessive == "the Moon's"
    cat = {"mosaics": [{"id": "a", "panels": ["x"]}], "colour_sets": [{"id": "b", "panels": ["y", "z"]}]}
    assert [g["id"] for g in disctool.groups_of(cat)] == ["a", "b"]
    rec = {"start_utc": "2025-03-14T06:30:00Z", "duration_s": 60}
    assert disctool.eclipse_of(T_, rec, {})["type"] == "total"
