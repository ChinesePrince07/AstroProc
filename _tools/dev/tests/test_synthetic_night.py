"""The synthetic-night generator: its geometry, its known answers and its files. No internet: the
stars are made up (or a stand-in Gaia answer)."""
import json
import math
import sys
from pathlib import Path

import numpy as np
import pytest

DEV = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DEV))
import synthetic_night as S  # noqa: E402

ASTRO_CAM, SCOPE = "ZWO ASI2600MC Pro", "Sky-Watcher Esprit 100ED"
DSLR = "Canon EOS 4000D"


def night(**kw) -> S.Night:
    base = dict(camera=ASTRO_CAM, optic=SCOPE, random_stars=True, frames=5, darks=2, flats=2, bias=2,
                size=(240, 160), seed=4)
    base.update(kw)
    return S.Night(**base)


def light(path: Path) -> np.ndarray:
    from astrocore import frames as F
    from astrocore import readers as R
    R.install()
    return F.read_mosaic(path)[0]


def test_projection_round_trip_and_orientation():
    p = S.Pointing(83.8, -5.4, 1.5, 0.0, 600, 400)
    x, y = np.array([10.0, 300.0, 555.5]), np.array([20.0, 200.0, 390.25])
    ra, dec = p.to_sky(x, y)
    x2, y2 = p.to_pixels(ra, dec)
    assert np.allclose(x, x2, atol=1e-6) and np.allclose(y, y2, atol=1e-6)
    assert p.to_sky(300, 200)[0] == pytest.approx(83.8) and p.to_sky(300, 200)[1] == pytest.approx(-5.4)
    # north up, east left (not mirrored), 1.5"/px
    (_, d_up), (r_left, _) = (p.to_sky(300, 100), p.to_sky(200, 200))
    assert d_up[0] - (-5.4) == pytest.approx(100 * 1.5 / 3600, rel=1e-3)
    assert (r_left[0] - 83.8) * math.cos(math.radians(5.4)) == pytest.approx(100 * 1.5 / 3600, rel=1e-3)
    # --angle 90: north points 90 degrees east of up, which is to the left (east is left)
    q = S.Pointing(83.8, -5.4, 1.5, 90.0, 600, 400)
    x, y = q.to_pixels(83.8, -5.4 + 0.01)
    assert x[0] == pytest.approx(300 - 24, abs=1e-3) and y[0] == pytest.approx(200, abs=1e-3)


def test_same_seed_same_night_and_a_new_seed_another(tmp_path):
    a, b, c = tmp_path / "a", tmp_path / "b", tmp_path / "c"
    S.make_night(night(), a)
    S.make_night(night(), b)
    S.make_night(night(seed=5), c)
    files = sorted(p.relative_to(a / "library") for p in (a / "library").rglob("*") if p.is_file())
    assert len(files) == 5 + 2 + 2 + 2
    for f in files:
        assert (a / "library" / f).read_bytes() == (b / "library" / f).read_bytes(), f
    assert (a / "truth").rglob("truth.json").__next__().read_text() == \
        (b / "truth").rglob("truth.json").__next__().read_text()
    one = files[0]
    assert (a / "library" / one).read_bytes() != (c / "library" / one).read_bytes()


def test_truth_says_where_each_star_lands(tmp_path):
    """A bright star's centroid in a dithered, rotated light is where the frame's offset and rotation
    put its truth position."""
    t = S.make_night(night(frames=4, rotation=3.0, dither=10.0, drift=1.0, hot_pixels=0, size=(320, 240),
                           object="none"), tmp_path)
    p = t["pointing"]
    pt = S.Pointing(p["ra"], p["dec"], p["scale_arcsec_px"], p["angle_deg"], p["width"], p["height"])
    stars = sorted(t["stars"], key=lambda s: -s["e_s"][1])
    fr = t["frames"][-1]
    assert fr["rot_deg"] == pytest.approx(3.0) and (fr["dx"], fr["dy"]) != (0, 0)
    img = light(next((tmp_path / "library").rglob(fr["file"])))
    green = (img[0::2, 1::2] + img[1::2, 0::2]) / 2                      # half resolution
    xs, ys = S.transform(np.array([s["x"] for s in stars]), np.array([s["y"] for s in stars]),
                         {"dx": fr["dx"], "dy": fr["dy"], "rot": fr["rot_deg"]}, pt)
    checked = 0
    for x, y in zip(xs, ys, strict=True):
        hx, hy = (x - 0.5) / 2, (y - 0.5) / 2                               # green's half-resolution grid
        if not (8 < hx < green.shape[1] - 8 and 8 < hy < green.shape[0] - 8):
            continue
        near = [s for s, (x2, y2) in zip(stars, zip(xs, ys, strict=True), strict=True)
                if 0 < math.hypot(x2 - x, y2 - y) < 12 and s["e_s"][1] > 0.02 * stars[0]["e_s"][1]]
        if near:
            continue                                                        # a blend: skip
        x0, y0 = int(round(hx)), int(round(hy))
        cut = green[y0 - 4:y0 + 5, x0 - 4:x0 + 5]
        cut = np.clip(cut - np.median(green[y0 - 8:y0 + 9, x0 - 8:x0 + 9]), 0, None)
        yy, xx = np.mgrid[-4:5, -4:5]
        cx, cy = (cut * xx).sum() / cut.sum() + x0, (cut * yy).sum() / cut.sum() + y0
        assert math.hypot(cx - hx, cy - hy) < 0.35, (x, y, cx, cy)
        checked += 1
        if checked == 6:
            break
    assert checked >= 3


def test_frame_troubles_are_drawn_and_recorded(tmp_path):
    t = S.make_night(night(frames=8, clouds=2, trails=1, blurred=1, object="none", hot_pixels=0), tmp_path)
    flags = [f["flags"] for f in t["frames"]]
    assert sum("cloud" in f for f in flags) == 2
    assert sum("trail" in f for f in flags) == 1
    assert sum("blurred" in f for f in flags) == 1
    for f in t["frames"]:
        assert (f["transparency"] < 0.7) == ("cloud" in f["flags"])
    lib = tmp_path / "library"
    peak = {f["file"]: np.percentile(light(next(lib.rglob(f["file"]))), 99.9) for f in t["frames"]}
    clear = [peak[f["file"]] for f in t["frames"] if not f["flags"]]
    cloudy = [peak[f["file"]] for f in t["frames"] if f["flags"] == ["cloud"]]
    assert cloudy and max(cloudy) < min(clear)                                         # the stars are dimmer through cloud


def test_files_say_what_the_tools_read(tmp_path):
    from astrocore import frames as F
    from astrocore import readers as R
    R.install()
    t = S.make_night(night(), tmp_path / "fits")
    f = next((tmp_path / "fits" / "library").rglob("Light_000.fits"))
    hdr, _ = R.read_fits_header(f)
    assert hdr["INSTRUME"] == ASTRO_CAM and hdr["BAYERPAT"] == "RGGB" and hdr["IMAGETYP"] == "Light Frame"
    assert hdr["EXPTIME"] == 120.0 and hdr["FOCALLEN"] == pytest.approx(550.0)
    assert R.fits_frame_type(next((tmp_path / "fits" / "library").rglob("Dark_000.fits"))) == "dark"
    gear = json.loads((tmp_path / "fits" / "synthetic_gear.json").read_text())
    assert gear["setups"][0]["camera"] == ASTRO_CAM and gear["setups"][0]["locked"] is True
    assert t["setup"]["scale_arcsec_px"] == pytest.approx(206.265 * 3.76 / 550, rel=1e-3)

    t = S.make_night(night(camera=DSLR, optic="Sky-Watcher Evostar 72ED"), tmp_path / "dng")
    f = next((tmp_path / "dng" / "library").rglob("Light_000.dng"))
    ex = F.read_raw_exif(f)
    assert ex["camera"] == DSLR and ex["exposure_s"] == pytest.approx(120.0) and ex["iso"] == 800
    assert t["sensor"]["file"] == ".dng" and t["sensor"]["black_adu"] == 2048


def test_a_mono_camera_writes_grey_frames_and_one_truth_plane(tmp_path):
    from astrocore import readers as R
    t = S.make_night(night(camera="ZWO ASI2600MM Pro"), tmp_path)
    hdr, _ = R.read_fits_header(next((tmp_path / "library").rglob("Light_000.fits")))
    assert "BAYERPAT" not in hdr and t["sensor"]["colour"] is False
    sky, _ = R.read_fits_data(next((tmp_path / "truth").rglob("sky.fits")))
    assert sky.ndim == 2


def test_gaia_stars_are_placed_by_their_coordinates(tmp_path, monkeypatch):
    from astrocore import gaia
    got = [{"ra": 10.0 + 0.004 * i, "dec": 41.0 + 0.003 * i, "g": 9 + 0.3 * i, "bprp": 0.8} for i in range(-6, 7)]
    got.append({"ra": 10.0, "dec": 41.01, "g": 12.0, "bprp": float("nan")})     # no colour: Sun-like
    monkeypatch.setattr(gaia, "fetch_catalog", lambda *a, **k: {"ok": True, "stars": got, "source": "stand-in"})
    t = S.make_night(night(random_stars=False, ra=10.0, dec=41.0, object="galaxy", object_arcmin=4), tmp_path)
    assert t["stars_source"] == "Gaia DR3, stand-in" and t["object"]["kind"] == "galaxy"
    centre = min(t["stars"], key=lambda s: abs(s["ra"] - 10.0) + abs(s["dec"] - 41.0))
    assert (centre["x"], centre["y"]) == pytest.approx((120.0, 80.0), abs=1e-3)
    assert any(s["bprp"] == 0.82 for s in t["stars"])


def test_unknown_gear_names_suggest_built_in_ones():
    with pytest.raises(SystemExit, match="did you mean: .*ASI2600MC Pro"):
        S.night_gear(night(camera="ASI2600"), {})
    gear = {"cameras": [{"name": "My cam", "pixel_um": 4.0, "pixels": [800, 600], "colour": True}],
            "optics": [{"name": "My scope", "kind": "telescope", "focal_mm": 400, "aperture_mm": 80}]}
    g, s = S.night_gear(night(camera="My cam", optic="My scope"), gear)
    assert s.scale_arcsec_px == pytest.approx(206.265 * 4 / 400) and g["cameras"][0]["exif"] == ["My cam"]


def test_the_command_refuses_to_overwrite_and_checks_its_settings(tmp_path):
    args = ["--out", str(tmp_path), "--camera", ASTRO_CAM, "--optic", SCOPE, "--random-stars", "--size", "128x96",
            "--frames", "5", "--darks", "1", "--flats", "1", "--bias", "1"]
    assert S.main(args) == 0
    with pytest.raises(SystemExit, match="isn't empty"):
        S.main(args)
    with pytest.raises(SystemExit, match="WxH"):
        S.main([*args[:7], "--size", "big"])
    with pytest.raises(SystemExit, match="at least --clouds"):
        S.main([*args[:7], "--frames", "2", "--clouds", "3"])
