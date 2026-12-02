"""astrocore.disks beyond eclipses: one disc's limb, the Sun or the Moon at any phase, whole,
an arc, or larger than the frame (fit_limb); the Sun's limb darkening (limb_darkening, flatten_limb).
The eclipse fits (fit_discs, limb_circle's defaults) are tested by eclipseproc."""
from __future__ import annotations

import math
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from astrocore import disks  # noqa: E402

H, W, R = 600, 800, 220.0


def moon(cx, cy, r, phase_deg, pa_deg=0.0, blur=1.5, seed=0):
    """The Moon at a phase angle (0 full, 90 quarter, 140 a crescent), lit from position angle pa:
    Lommel-Seeliger (mu0 / (mu0 + mu): brightest at the lit limb), a mottled albedo, a soft terminator."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    x, y = (xx - cx) / r, (yy - cy) / r
    rho2 = x * x + y * y
    z = np.sqrt(np.clip(1 - rho2, 0, 1))
    a, p = math.radians(phase_deg), math.radians(pa_deg)
    mu0 = x * math.sin(a) * math.cos(p) + y * math.sin(a) * math.sin(p) + z * math.cos(a)
    alb = 0.8 + 0.6 * cv2.GaussianBlur(rng.normal(0, 1, (H, W)).astype(np.float32), (0, 0), 6)
    lit = np.where((rho2 < 1) & (mu0 > 0), alb * mu0 / (mu0 + z + 1e-6) * 2, 0.0).astype(np.float32)
    return cv2.GaussianBlur(lit, (0, 0), blur) * 0.5 + 0.01 + rng.normal(0, 0.004, (H, W)).astype(np.float32)


def sun(cx, cy, r, law=(0.6, 0.0), blur=1.5, seed=0):
    """The Sun with the quadratic limb-darkening law I = 1 - a (1 - mu) - b (1 - mu)^2."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    rho2 = ((xx - cx) ** 2 + (yy - cy) ** 2) / r ** 2
    x = 1 - np.sqrt(np.clip(1 - rho2, 0, 1))
    disc = np.where(rho2 < 1, 1 - law[0] * x - law[1] * x * x, 0.0).astype(np.float32)
    return cv2.GaussianBlur(disc, (0, 0), blur) * 0.6 + 0.01 + rng.normal(0, 0.004, (H, W)).astype(np.float32)


SUNS = {"whole": (400, 300, 220.0), "an arc, the centre off the frame": (400, -150, 400.0),
        "larger than the frame": (1100, 300, 900.0)}


@pytest.mark.parametrize("name", list(SUNS))
def test_the_suns_limb_whole_arc_or_larger_than_the_frame(name):
    cx, cy, r = SUNS[name]
    f = disks.fit_limb(sun(cx, cy, r))
    assert f["ok"] and f["precise"], f
    assert abs(f["r"] / r - 1) < 0.004, (f["r"], r)
    assert math.hypot(f["cx"] - cx, f["cy"] - cy) < 0.005 * r, f
    assert f["whole_disc"] == (name == "whole")


@pytest.mark.parametrize("phase,pa", [(5, 0), (50, 0), (90, 30), (140, 0), (140, 200)])
def test_the_moon_at_any_phase(phase, pa):
    f = disks.fit_limb(moon(400, 300, R, phase, pa))
    assert f["ok"] and f["precise"] and f["whole_disc"], f
    # brightest at its lit limb, dark past the terminator: the radius within half a percent
    assert abs(f["r"] / R - 1) < 0.005, (phase, f["r"])
    assert math.hypot(f["cx"] - 400, f["cy"] - 300) < 2.0, f
    want = {5: 1.0, 50: 0.82, 90: 0.5, 140: 0.12}[phase]      # the lit share of the disc, roughly
    assert abs(f["lit_fraction"] - want) < 0.15, (phase, f["lit_fraction"])


def test_the_old_fit_drifts_on_a_crescent_and_calls_its_terminator_a_moon():
    """Why fit_limb: on a crescent the eclipse fit takes the terminator for an eclipsing Moon and
    its default limb refinement drifts outwards (the reason for fit_limb's own options)."""
    img = moon(400, 300, R, 140)
    f = disks.fit_discs(img, smooth=2.0)
    s = f["sun"]
    c = disks.limb_circle(img, s["cx"], s["cy"], s["r"])
    assert f["moon"] is not None and c["r"] / R - 1 > 0.01
    assert abs(disks.fit_limb(img)["r"] / R - 1) < 0.005


@pytest.mark.parametrize("law", [(0.6, 0.0), (0.47, 0.23)])
@pytest.mark.parametrize("name", list(SUNS))
def test_limb_darkening_and_flattening(name, law):
    cx, cy, r = SUNS[name]
    img = sun(cx, cy, r, law)
    f = disks.fit_limb(img)
    ld = disks.limb_darkening(img, f)
    assert abs(ld["a"] - law[0]) < 0.05 and abs(ld["b"] - law[1]) < 0.05, ld
    flat = disks.flatten_limb(img, f, ld)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    rho = np.hypot(xx - cx, yy - cy) / r
    sel = (rho < 0.97) & (np.sqrt(np.clip(1 - rho ** 2, 0, 1)) > 0.2)
    v = cv2.GaussianBlur(flat, (0, 0), 3)[sel]
    assert np.percentile(v, 98) / np.percentile(v, 2) - 1 < 0.02
    assert np.array_equal(flat[rho > 1.05], img[rho > 1.05])          # the sky left as it was


def test_no_limb_in_a_closeup():
    rng = np.random.default_rng(1)
    tex = 0.5 + 0.05 * cv2.GaussianBlur(rng.normal(0, 1, (H, W)).astype(np.float32), (0, 0), 2)
    f = disks.fit_limb(tex)
    assert not f["ok"] and ("limb" in f["reason"] or "disc" in f["reason"]), f
