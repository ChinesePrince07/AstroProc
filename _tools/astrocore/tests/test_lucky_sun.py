"""astrocore.lucky: the shared pieces for solarproc and lunarproc. Whole-disc extraction and stacking,
finding and grouping captures, darks and flats from the library, the gear check from a disc's size,
orientation, the light path, eclipse windows and the Moon's mask, capture run folders."""
from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from astrocore import disks, readers, sunmoon  # noqa: E402
from astrocore.lucky import (calib, captures, flats, gearcheck, lightpath, orient, runs, sources,  # noqa: E402
                             stack, synthetic)

SC = {"keep_fraction": "auto", "min_frames": 5, "max_frames": 400, "preselect_fraction": 0.8, "drizzle": 1.0,
      "local_align": "auto", "split_alignment": False, "reference_frames": 10, "ap_size": "auto"}
T0 = dt.datetime(2026, 5, 1, 14, 0, tzinfo=dt.timezone.utc).timestamp()
SUN = {"Sun": ["solar"]}


def _ser(path, frames, t0=T0, dt_s=0.02, bayer=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    sources.write_ser(path, frames, bayer=bayer, instrument="ZWO ASI178MM", times=t0 + np.arange(len(frames)) * dt_s)
    return path


# --------------------------------------------------------------------------- disc extraction
@pytest.mark.parametrize("bayer", [None, "RGGB"])
def test_whole_sun_extracted_followed_and_stacked(tmp_path, bayer):
    truth = synthetic.sun(280, 340, 160, 140, 100, seed=1)
    frames, _b, shifts = synthetic.capture(truth, 50, seed=2, drift_px=(0.4, -0.1), bayer=bayer)
    src = sources.open_source(_ser(tmp_path / "sun.ser", frames, bayer=bayer))
    fs, st = stack.extract_disc(src, tmp_path / "work")
    assert st["status"] == "ok" and fs.ok.all() and fs.disc_radius == pytest.approx(100, rel=0.02)
    cx, cy = fs.centres
    # the disc is followed: its centre moves with the true shifts
    assert np.corrcoef(cx - cx.mean(), shifts[:, 0])[0, 1] > 0.95
    res, info = stack.stack(fs, SC, log=lambda *a: None)
    assert info["alignment_points"] > 20, info
    f = disks.fit_limb(res["image"] if res["image"].ndim == 2 else res["image"].mean(2))
    assert f["ok"] and f["whole_disc"] and f["r"] == pytest.approx(100, rel=0.01)


def test_crescent_disc_found_from_its_limb(tmp_path):
    yy, xx = np.mgrid[0:260, 0:300].astype(np.float32)
    d = np.hypot(xx - 150, yy - 130) < 90
    lit = d & (np.hypot(xx - 110, yy - 130) > 90)                 # a crescent on the right
    truth = np.where(lit, 0.7, 0.02).astype(np.float32)
    frames, _b, _s = synthetic.capture(truth, 20, seed=3)
    fs, st = stack.extract_disc(sources.open_source(_ser(tmp_path / "m.ser", frames)), tmp_path / "w")
    assert st["status"] == "ok" and fs.disc_radius == pytest.approx(90, rel=0.04)
    cx, cy = fs.centres
    assert abs(np.nanmedian(cx) - 150) < 4 and abs(np.nanmedian(cy) - 130) < 4


def test_mask_fn_blanks_each_crop(tmp_path):
    truth = synthetic.sun(200, 200, 100, 100, 70, seed=4)
    frames, _b, _s = synthetic.capture(truth, 8, seed=4, jitter_px=0.2)
    src = sources.open_source(_ser(tmp_path / "s.ser", frames))

    def mask(i, lum):
        m = np.zeros(lum.shape, bool)
        m[80:120, 80:120] = True
        return m
    fs, _ = stack.extract_disc(src, tmp_path / "w", mask_fn=mask)
    assert fs.info["frames_masked"] == 8
    c = np.asarray(fs.crops[0])
    assert (c == 0).sum() >= 0.9 * 40 * 40


# --------------------------------------------------------------------------- finding captures
def _library(tmp_path):
    lib = tmp_path / "lib"
    truth = synthetic.sun(120, 160, 80, 60, 40, seed=5)
    fr, _b, _s = synthetic.capture(truth, 6, seed=5, warp_px=0)
    _ser(lib / "Sun" / "2026-05-01" / "sun_1400.ser", fr)
    _ser(lib / "Sun" / "2026-05-01" / "sun_1400.avi", fr)                       # a duplicate name: the SER wins
    # a close-up pair: two surface captures 2 min apart -> one mosaic
    close = synthetic.sun(400, 400, 200, 200, 600, seed=6)[100:220, 100:260]
    c1, _b, _s = synthetic.capture(close, 6, seed=6, warp_px=0)
    _ser(lib / "Sun" / "2026-05-01" / "pan_1410.ser", c1, t0=T0 + 600)
    _ser(lib / "Sun" / "2026-05-01" / "pan_1412.ser", c1, t0=T0 + 720)
    # darks by folder name, a flat by SharpCap's frame type
    dk = np.full((120, 160), 300, np.uint16)
    _ser(lib / "Sun" / "2026-05-01" / "darks" / "dark.ser", [dk] * 4)
    flat = _ser(lib / "Sun" / "2026-05-01" / "flat_1430.ser", [np.full((120, 160), 30000, np.uint16)] * 4)
    (flat.parent / "flat_1430.CameraSettings.txt").write_text("[ZWO ASI178MM]\nFrameType=Flat\nGain=100\n")
    # a FITS burst of lights and one FITS bias by IMAGETYP
    fits_dir = lib / "Solar" / "2026-05-02"
    fits_dir.mkdir(parents=True)
    for i in range(3):
        readers.write_fits(fits_dir / f"l{i}.fits", fr[i], {"DATE-OBS": f"2026-05-02T15:00:0{i}.000", "EXPTIME": 0.001,
                                                            "INSTRUME": "ZWO ASI178MM", "FILTER": "Continuum"})
    readers.write_fits(fits_dir / "b.fits", dk, {"IMAGETYP": "Bias Frame", "INSTRUME": "ZWO ASI178MM",
                                                 "DATE-OBS": "2026-05-02T16:00:00"})
    (lib / "Jupiter").mkdir()
    _ser(lib / "Jupiter" / "j.ser", fr)                                         # not the Sun's
    return lib


def test_scan_finds_videos_bursts_and_calibration(tmp_path):
    lib = _library(tmp_path)
    cat = captures.scan(lib, SUN, lib / "_processed")
    ids = sorted(c["id"] for c in cat["captures"])
    assert ids == ["Solar/2026-05-02/l0_burst3", "Sun/2026-05-01/pan_1410", "Sun/2026-05-01/pan_1412",
                   "Sun/2026-05-01/sun_1400"], ids
    assert all(c["target"] == "Sun" for c in cat["captures"])
    cals = sorted((c["cal_type"], Path(c["files"][0]).name) for c in cat["calibration"])
    assert cals == [("bias", "b.fits"), ("dark", "dark.ser"), ("flat", "flat_1430.ser")], cals
    by = {c["id"]: c for c in cat["captures"]}
    assert by["Sun/2026-05-01/sun_1400"]["frame_kind"] == "disc"
    assert by["Sun/2026-05-01/pan_1410"]["frame_kind"] == "surface"
    b = by["Solar/2026-05-02/l0_burst3"]
    assert b["kind"] == "burst" and b["n_frames"] == 3 and b["filter"] == "Continuum" and b["source_kind"] == "fits"
    assert b["date"] == "2026-05-02" and b["start_utc"] == "2026-05-02T15:00:00Z"
    assert any("duplicate" in i["reason"] for i in cat["ignored"])
    groups = captures.mosaic_groups(cat["captures"])
    assert [[c["id"] for c in g] for g in groups] == [["Sun/2026-05-01/pan_1410", "Sun/2026-05-01/pan_1412"]]
    assert captures.mosaic_id(groups[0]) == "Sun/2026-05-01/mosaic_1410-1412"
    # the catalogue's files keep a process = no edit
    folder = lib / "_processed" / "Sun"
    captures.save_catalog(cat, folder)
    text = (folder / "catalog.csv").read_text().replace("yes,Sun/2026-05-01/sun_1400", "no,Sun/2026-05-01/sun_1400")
    (folder / "catalog.csv").write_text(text)
    again = captures.load_catalog(folder)
    assert {c["id"]: c["process"] for c in again["captures"]}["Sun/2026-05-01/sun_1400"] == "no"


def test_library_root_and_dates():
    assert captures.library_root(Path("/a/lib/Sun/2026-05-01"), SUN) == Path("/a/lib")
    assert captures.capture_date(("Sun", "2026_05_03 morning"), "2026-05-04T01:00:00Z") == "2026-05-03"
    assert captures.capture_date(("Sun",), "2026-05-04T01:00:00Z") == "2026-05-04"
    assert captures.frame_type_kind("Dark Flat") == "darkflat" and captures.frame_type_kind("Light") is None


# --------------------------------------------------------------------------- darks and flats
def test_dark_bias_and_flat_from_the_library(tmp_path):
    lib = _library(tmp_path)
    cat = captures.scan(lib, SUN, lib / "_processed", probe_frames=False)
    cap = next(c for c in cat["captures"] if c["id"].endswith("sun_1400"))
    for c in cat["calibration"]:
        c.setdefault("gain", cap.get("gain"))
    dark, kind = calib.find_dark(cap, cat["calibration"])
    assert kind == "dark" or kind == "bias"
    m = calib.build_master(dark, tmp_path / "cache")
    assert m.shape == (120, 160) and abs(float(m.mean()) - 300) < 1
    assert (tmp_path / "cache").glob("master_*.npy")
    mt = flats.match(cap, cat["calibration"])
    assert mt is not None and mt["flat"]["files"][0].endswith("flat_1430.ser")
    flat, rep = calib.build_flat(mt, tmp_path / "cache")
    assert flat.shape == (120, 160) and abs(float(np.median(flat)) - 1) < 0.02
    hot = np.full((50, 50), 100.0, np.float32)
    hot[10, 10] = 3000
    assert calib.hot_pixel_map(hot, None)[10, 10]


# --------------------------------------------------------------------------- the gear check from the disc
def test_disc_check_against_the_ephemeris():
    t = dt.datetime(2026, 5, 1, 14, tzinfo=dt.timezone.utc)
    r_arcsec = sunmoon.apparent_radius_deg("sun", t)[0] * 3600
    info = {"setup": "Mak", "pixel_um": 2.4, "focal_mm": 1250.0,
            "expected_scale_arcsec_px": round(206.265 * 2.4 / 1250, 4), "how": "chosen for this run"}
    r_ok = r_arcsec / info["expected_scale_arcsec_px"]
    assert gearcheck.disc_check(dict(info), "sun", t, {"ok": True, "r": r_ok, "span_deg": 360, "whole_disc": True}) is None
    i2 = dict(info)
    msg = gearcheck.disc_check(i2, "sun", t, {"ok": True, "r": r_ok * 0.7, "span_deg": 360, "whole_disc": True})
    assert msg and "Sun's disc" in msg and i2["implied_focal_mm"] == pytest.approx(1250 * 0.7, rel=0.01)
    i3 = dict(info)
    assert gearcheck.disc_check(i3, "sun", t, {"ok": True, "r": r_ok, "span_deg": 30}) is None
    assert i3["disc_check"].startswith("skipped")


# --------------------------------------------------------------------------- orientation
def test_north_from_drift_and_camera_angle():
    t = np.arange(20.0)
    # drift to the right: west is right, north is up already
    d = orient.drift_direction(10 + 2 * t, 50 + 0 * t, t)
    assert d["ok"] and orient.north_from_drift(d["angle_deg"]) == pytest.approx(0, abs=0.5)
    # drift upwards: west is up, so north is left: turn clockwise by 90
    d = orient.drift_direction(10 + 0 * t, 80 - 2 * t, t)
    assert orient.north_from_drift(d["angle_deg"]) == pytest.approx(-90, abs=0.5)
    assert not orient.drift_direction(10 + 0.1 * t, 0 * t, t)["ok"]
    assert orient.north_from_camera(30) == 30 and orient.body_rotation(30, 20) == 10
    img = np.zeros((40, 60), np.float32)
    img[5, 30] = 1                                               # a dot near the top
    out, M = orient.rotate(img, 90)                               # counter-clockwise: the dot goes left
    ys, xs = np.nonzero(out > 0.3)
    assert out.shape == (60, 40) and xs.mean() < 15


# --------------------------------------------------------------------------- the light path
def test_light_path_from_setup_or_picture():
    ha = np.zeros((20, 20, 3), np.float32)
    ha[..., 2] = 0.8
    ha[..., 1] = 0.05
    ha[..., 0] = 0.04
    assert lightpath.guess(ha)["light"] == "h-alpha"
    wl = np.full((20, 20, 3), 0.5, np.float32)
    assert lightpath.guess(wl)["light"] == "white-light"
    assert lightpath.guess(wl[..., 0])["light"] is None
    c = lightpath.choose("white-light", lightpath.guess(ha))
    assert c["light"] == "white-light" and "h-alpha" in c["disagreement"]
    assert lightpath.choose(None, lightpath.guess(wl[..., 0]))["light"] == "white-light"


# --------------------------------------------------------------------------- eclipses
def test_eclipse_windows():
    site = {"lat": 32.7767, "lon": -96.7970, "h": 131.0}           # Dallas, 2024-04-08
    during = dt.datetime(2024, 4, 8, 18, 42, tzinfo=dt.timezone.utc)
    e = sunmoon.eclipse_at("sun", during, site)
    assert e and e["type"] == "total" and e["start"] < during < e["end"]
    assert sunmoon.eclipse_at("sun", dt.datetime(2024, 4, 8, 16, 0, tzinfo=dt.timezone.utc), site) is None
    assert sunmoon.eclipse_at("sun", during) is not None                 # no site: the wide window
    assert sunmoon.eclipse_at("sun", dt.datetime(2026, 5, 1, 14, tzinfo=dt.timezone.utc), site) is None
    lunar = sunmoon.eclipse_at("moon", dt.datetime(2022, 5, 16, 4, 11, tzinfo=dt.timezone.utc))
    assert lunar and lunar["type"] == "total"


def test_eclipse_near():
    near = sunmoon.eclipse_near("sun", dt.datetime(2026, 8, 13, 6, 0, tzinfo=dt.timezone.utc))
    assert near and near["type"] == "solar" and near["start"] < near["max"] < near["end"]
    assert sunmoon.eclipse_near("sun", dt.datetime(2026, 8, 14, 6, 0, tzinfo=dt.timezone.utc)) is None
    assert sunmoon.eclipse_near("sun", dt.datetime(2026, 5, 1, 14, tzinfo=dt.timezone.utc)) is None
    moon = sunmoon.eclipse_near("moon", dt.datetime(2022, 5, 16, 18, 0, tzinfo=dt.timezone.utc))
    assert moon and moon["type"] == "total"


SAMPLE_ECLIPSE = Path(__file__).resolve().parents[2] / "sample_data" / "library" / "Total Eclipse" / "2026-08-12"


def _sun_tool(site):
    from astrocore.lucky import disctool as D
    return D, D.DiscTool(tool="solarproc", version="0", body="sun", target="Sun", site_of=lambda cfg: site)


def test_eclipse_handoff_away_from_the_saved_site():
    """Issue #13: Sun frames of an eclipse seen away from the saved site still go to eclipseproc, by
    the frames' GPS or by a folder named for the eclipse; ordinary Sun captures that day stay."""
    greenwich = {"lat": 51.4769, "lon": -0.0005, "h": 46.0}
    D, T = _sun_tool(greenwich)
    before_c1_at_greenwich = "2026-08-12T16:55:00Z"        # Reykjavik's partial phase has begun, Greenwich's not
    # no GPS, ordinary folder: the saved site decides, as before
    rec = {"relpath": "Sun/2026-08-12/IMG_0001.DNG", "files": [], "start_utc": before_c1_at_greenwich}
    assert D.eclipse_of(T, rec, {}) is None
    # the folder is named for the eclipse: handed off whatever the site
    named = dict(rec, relpath="Sun/Total Solar Eclipse/2026-08-12/IMG_0001.DNG")
    e = D.eclipse_of(T, named, {})
    assert e and "named for an eclipse" in e["how"]
    assert D.eclipse_of(T, dict(rec, relpath="Sun/Total Eclipse 2026/IMG_0001.DNG"), {})
    # a lunar eclipse's folder is not the Sun's eclipse; nor is a folder named so on another day
    assert D.eclipse_of(T, dict(rec, relpath="Sun and Lunar Eclipse/IMG_0001.DNG"), {}) is None
    assert D.eclipse_of(T, dict(named, start_utc="2026-05-01T14:00:00Z"), {}) is None
    # one file processed on its own: its folder's name
    assert D.named_for_eclipse(T, {"relpath": "IMG_0001.DNG", "files": ["D:/x/Solar Eclipse/IMG_0001.DNG"]})
    # GPS at a place that saw no eclipse that day (Dallas): an ordinary Sun capture, even with the
    # saved site elsewhere and the time hours off
    real_gps = D.gps_of
    try:
        D.gps_of = lambda r: {"lat": 32.7767, "lon": -96.7970, "h": 131.0}
        assert D.eclipse_of(T, dict(rec, start_utc="2026-08-12T21:49:36Z"), {}) is None
    finally:
        D.gps_of = real_gps
    # the frames' GPS (the sample eclipse's DNGs say Reykjavik) wins over the saved site
    if not (SAMPLE_ECLIPSE / "IMG_0001.DNG").exists():
        pytest.skip("the sample eclipse is not here")
    readers.install()
    gps_rec = dict(rec, files=[str(SAMPLE_ECLIPSE / f"IMG_000{i}.DNG") for i in (1, 2, 3)])
    g = D.gps_of(gps_rec)
    if g is None:
        pytest.skip("no EXIF GPS reader here (exifread)")
    assert abs(g["lat"] - 64.14) < 0.05
    e = D.eclipse_of(T, gps_rec, {})
    assert e and e["type"] == "total" and "GPS" in e["how"]
    assert D.eclipse_name(T, e) == "total solar eclipse" and D.eclipse_name(T, {"type": "solar"}) == "solar eclipse"
    # the camera's clock read in another zone than its own (hours off): the GPS still places them
    late = D.eclipse_of(T, dict(gps_rec, start_utc="2026-08-12T21:49:36Z"), {})
    assert late and "GPS" in late["how"] and "zone" in late["how"]
    # Moon tools never read GPS: a lunar eclipse is the same wherever the Moon is up
    M = D.DiscTool(tool="lunarproc", version="0", body="moon", target="Moon", site_of=lambda cfg: greenwich)
    assert D.eclipse_of(M, gps_rec, {}) is None


def test_moon_mask_over_the_sun():
    yy, xx = np.mgrid[0:300, 0:300].astype(np.float32)
    sun_ = synthetic.sun(300, 300, 150, 150, 100, seed=7, spots=())
    moon_in = np.hypot(xx - 210, yy - 120) < 103
    img = np.where(moon_in, 0.02, sun_).astype(np.float32)
    m, f = disks.moon_mask(img, r_sun=100, moon_ratio=1.03)
    assert m is not None and abs(f["moon"]["cx"] - 210) < 3 and abs(f["moon"]["cy"] - 120) < 3
    assert m[120, 210] and not m[150, 60]
    m2, _ = disks.moon_mask(sun_, r_sun=100, moon_ratio=1.03)
    assert m2 is None


# --------------------------------------------------------------------------- run folders
def test_capture_run_folders(tmp_path):
    base = tmp_path / "Sun" / "2026-05-01" / "sun_1400"
    now = dt.datetime(2026, 11, 18, 21, 30)
    out, prev = runs.plan_run_folder(base, "0.1.0", now=now)
    assert out.name == "sun_1400_processed-20261118-2130_v0.1.0" and prev is None
    out.mkdir(parents=True)
    (out / "report.json").write_text("{}")
    out2, prev2 = runs.plan_run_folder(base, "0.1.0", now=now)
    assert out2.name.endswith("-2130-2_v0.1.0") and prev2 == out
    assert runs.plan_run_folder(base, "0.1.0", mode="skip_done")[0] is None
    assert runs.plan_run_folder(base, "0.1.0", mode="overwrite")[0] == out
    p = runs.write_session_info(out, {"id": "Sun/x", "target": "Sun", "files": ["a.ser"]}, "solarproc", "0.1.0",
                                ["process"])
    d = json.loads(p.read_text())
    assert d["target"] == "Sun" and d["base"] == str(base) and d["stages_run"] == ["process"]
