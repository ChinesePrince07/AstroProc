"""Tests of the faithful finish (faithful.py, limbfit.py, post.style "faithful"): its measurements
on made-up data with known answers. `python -m pytest tests` (or `python tests/test_faithful.py`)."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from planetproc import config, faithful, limbfit, post  # noqa: E402
from astrocore.lucky.imgutil import to_lum  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_post import BLUR, N, _planet, _radial  # noqa: E402


def test_true_colour_from_the_albedos():
    j, s = faithful.true_colour("Jupiter"), faithful.true_colour("saturn")
    assert j[1] == 1.0 and abs(j[0] - 1.0) < 0.03 and 0.85 < j[2] < 0.92, j       # near neutral
    assert s[0] > 1.05 and s[2] < 0.82, s                                          # warmer
    assert faithful.true_colour("Pluto") is None


def test_diffraction_cutoff():
    fc = faithful.diffraction_cutoff(90, 0.546)                 # 90 mm at 0.546"/px, green
    assert abs(fc - 0.433) < 0.002, fc
    assert faithful.diffraction_cutoff(None, 0.5) is None
    assert faithful.diffraction_mtf(np.array([0.0, fc, 1.0]), fc).tolist() == [1.0, 0.0, 0.0]


def test_blur_from_balance_recovers_a_known_blur():
    d = 80.0
    c = post._F_CENTERS
    ru, ra = np.asarray(faithful.balance_curve("Jupiter")[0]).T
    ref = 10 ** np.interp(c * d, ru, np.log10(ra))
    h_true = np.exp(-(c / 0.08) ** 1.5)
    pn = np.full(len(c), 1e-4)
    ps = 5.0 * ref ** 2 * h_true ** 2 + pn
    h = faithful.blur_from_balance("Jupiter", c, ps, pn, d)
    good = (c * d > faithful.ANCHOR_U[1]) & (ps - pn > 20 * pn)
    assert good.sum() >= 3
    h_rel = h_true / np.median(h_true[(c * d >= faithful.ANCHOR_U[0]) & (c * d <= faithful.ANCHOR_U[1])])
    assert np.allclose(h[good], h_rel[good], rtol=0.1), (h[good], h_rel[good])
    assert np.all(np.diff(h) <= 1e-12)                                              # never rises
    assert faithful.blur_from_balance("Venus", c, ps, pn, d) is None
    assert set(faithful.BALANCE) == {"Jupiter", "Saturn", "Uranus", "Neptune", "Mars"}


def test_limb_fit_recovers_a_known_blur():
    rng = np.random.default_rng(3)
    img = limbfit._disc((150, 160), 79.3, 74.6, 34.0, 0.935, 0.4, 0.8)
    img = limbfit._blur(img, 0.07, 1.4, None) + rng.normal(0, 0.004, img.shape)
    r = limbfit.measure(img, post.planet_region(img.astype(np.float32)), "Jupiter")
    assert r is not None
    f = np.array([0.05, 0.1, 0.15])
    got, want = limbfit.transfer_at(r, f), limbfit.mtf(f, 0.07, 1.4)
    assert np.allclose(got, want, rtol=0.15, atol=0.01), (got, want)
    assert abs(r["k"] - 0.8) < 0.15 and abs(r["radius_px"] - 34.0) < 1.0, r


def test_the_glow_is_measured_and_taken_out():
    import cv2
    img, nimg = _planet(belts=False, noise=0.001)
    lum = to_lum(img)
    glow = 0.15 * cv2.GaussianBlur(lum, (0, 0), 25.0, borderType=cv2.BORDER_CONSTANT)
    hazy = (img * 0.85 + glow[..., None]).astype(np.float32)
    hl = to_lum(hazy)
    reg = post.planet_region(hl)
    sd = post.signed_distance(reg)
    out, _, rep = faithful.remove_halo(hazy, hl, sd, BLUR, 120.0)
    assert rep is not None and 0.10 < rep["share"] < 0.22, rep
    sky = (sd < -4 * BLUR) & (sd > -60)
    assert np.median(to_lum(out)[sky]) < 0.25 * np.median(hl[sky]), rep
    disc = sd > 10
    assert abs(float(np.median(to_lum(out)[disc]) / np.median(lum[disc])) - 1) < 0.08


def _faithful(img, nimg, planet="Jupiter"):
    cfg = config.load_config(None, {"post": {"style": "faithful"}})
    return post.process(img.copy(), nimg.copy(), config.planet_profile(cfg, planet), cfg, 1.0,
                        lambda *a: None, planet=planet, optics={"aperture_mm": 90, "arcsec_px": 0.6})


def test_faithful_finish_restores_and_keeps_the_sky():
    img, nimg = _planet()
    out, rep = _faithful(img, nimg)
    assert rep.get("style") == "faithful"
    ff = rep["faithful"]
    assert ff["blur_from"] == "balance" and ff["peak_gain"] > 1.5, ff
    assert "finest_signal_px" in ff and "diffraction_limit_arcsec" in ff
    crop = slice(N // 2 - 30, N // 2 + 30)
    before = to_lum(img)[crop, crop].mean(axis=1)
    after = to_lum(out)[out.shape[0] // 2 - 30:out.shape[0] // 2 + 30,
                        out.shape[1] // 2 - 30:out.shape[1] // 2 + 30].mean(axis=1)
    assert after.std() / after.mean() > 1.2 * before.std() / before.mean()
    prof, edge = _radial(to_lum(out))
    sky = prof[int(edge + 3 * BLUR):int(edge + 10 * BLUR)]
    assert sky.min() >= -1e-6 and np.max(np.diff(sky)) < 0.01 * prof.max(), np.round(sky, 3)   # no rings


def test_faithful_finish_without_a_noise_image_or_a_balance():
    img, nimg = _planet(belts=False)
    cfg = config.load_config(None, {"post": {"style": "faithful"}})
    out, rep = post.process(img.copy(), None, config.planet_profile(cfg, "Pluto"), cfg, 1.0,
                            lambda *a: None, planet="Pluto")
    assert np.isfinite(out).all() and rep["faithful"]["blur_from"] in ("limb", "spectrum")


def test_the_capture_year_picks_its_hubble_curve():
    assert faithful.balance_curve("Jupiter", 2021)[1] == 2021
    assert faithful.balance_curve("Jupiter", 2023)[1] in (2022, 2024)
    assert faithful.balance_curve("Jupiter", 2010)[1] is None                    # too far: the mean
    assert faithful.balance_curve("Mars", 2022)[1] is None
    assert all(len(a) == len(faithful.BALANCE_POINTS) for y in faithful.BALANCE_YEARS.values() for a in y.values())


def test_venus_is_not_restored_and_mars_uses_its_map():
    img, nimg = _planet(belts=False)
    out, rep = _faithful(img, nimg, "Venus")
    assert rep["faithful"]["blur_from"] is None and rep["faithful"]["peak_gain"] == 1.0, rep["faithful"]
    out, rep = _faithful(img, nimg, "Mars")
    assert rep["faithful"]["blur_from"] == "balance", rep["faithful"]


def test_a_tiny_disc_is_left_alone():
    import cv2
    img, nimg = _planet(belts=False)
    small = cv2.resize(img, (32, 32), interpolation=cv2.INTER_AREA)       # Uranus at 90 mm: ~8 px
    out, rep = _faithful(np.ascontiguousarray(small), np.zeros_like(small), "Uranus")
    assert np.isfinite(out).all()


def test_a_disc_under_12_px_skips_the_faithful_finish_without_crashing():
    """No signed distance is measured under 12 px; the finish used to raise a TypeError."""
    import cv2
    img, nimg = _planet(belts=False)
    small = np.ascontiguousarray(cv2.resize(img, (24, 24), interpolation=cv2.INTER_AREA))   # disc ~5 px
    out, rep = _faithful(small, np.zeros_like(small), "Jupiter")
    assert np.isfinite(out).all()
    assert "too small" in str(rep["faithful"].get("skipped", "")), rep["faithful"]


def test_rings_edge_on_leave_the_limb_to_the_balance():
    img, nimg = _planet(rings=True)
    reg = post.planet_region(to_lum(img))
    assert limbfit.measure(to_lum(img), reg, "Saturn", ring_tilt_deg=2.0) is None
    cfg = config.load_config(None, {"post": {"style": "faithful"}})
    out, rep = post.process(img.copy(), nimg.copy(), config.planet_profile(cfg, "Saturn"), cfg, 1.0,
                            lambda *a: None, planet="Saturn", optics={"ring_tilt_deg": 2.0})
    assert rep["faithful"]["blur_from"] == "balance", rep["faithful"]


def test_local_wiener_keeps_detail_where_the_signal_is():
    rng = np.random.default_rng(4)
    yy, xx = np.mgrid[0:128, 0:128].astype(np.float32)
    detail = 0.05 * np.sin(xx / 2.0) * (xx < 64)                     # fine detail on the left only
    noise = rng.normal(0, 0.01, (128, 128)).astype(np.float32)
    noise2 = rng.normal(0, 0.01, (128, 128)).astype(np.float32)     # another draw: the noise image
    out, w = faithful.local_wiener(detail + noise, noise2)
    left = np.abs(out[:, 8:56] - detail[:, 8:56]).mean()
    right = np.abs(out[:, 72:120]).std()
    assert left < 0.5 * np.abs(noise).mean() + 0.01 and right < 0.6 * noise.std(), (left, right)


def test_dispersion_smear_and_its_correction():
    length, angle = faithful.dispersion_smear((0.0, 1.0), "B")
    assert abs(length - 0.93) < 1e-6 and abs(angle - np.pi / 2) < 1e-6
    assert faithful.dispersion_smear((0.0, 1.0), "R")[0] < faithful.dispersion_smear((0.0, 1.0), "G")[0] < length
    t = faithful.smear_correction(2.0, 0.0)
    along, across = t(np.array([0.0]), np.array([0.2])), t(np.array([0.2]), np.array([0.0]))
    assert along[0] > 1.0 > across[0]                           # boosted along the smear, not across
    assert np.allclose(faithful.smear_correction(0.1, 0.0)(np.zeros((3, 3)), np.zeros((3, 3))), 1.0)


def test_the_target_is_the_telescope():
    f = np.array([0.05, 0.2, 0.4])
    g = faithful.restore_transfer(post._F_CENTERS, np.full(len(post._F_CENTERS), 0.5), 0.45, fc=0.4)
    assert g(f)[2] == 1.0 and g(f)[0] > g(f)[1]                    # nothing beyond the cut-off



def test_the_curve_is_read_at_the_true_diameter():
    from planetproc import ephem
    assert faithful.SATURN_RING_RATIO == ephem.SATURN_RING_RATIO
    assert abs(faithful.true_diameter("Saturn", 227.0) - 227.0 / ephem.SATURN_RING_RATIO) < 1e-9
    assert faithful.true_diameter("Jupiter", 60.0) > 66.0                # its limb darkening: ~14 % smaller
    assert faithful.true_diameter("Pluto", 60.0) == 60.0 and faithful.true_diameter("Jupiter", 0.0) == 0.0
    img, nimg = _planet()
    out, rep = _faithful(img, nimg)
    assert rep["faithful"]["diameter_px"] > rep["disc_px"], rep["faithful"]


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
