"""Capture advisor (astrocore.advisor): synthetic nights, captures and eclipses with known answers."""
from __future__ import annotations

import csv
import datetime as dt
import json
import math
from types import SimpleNamespace

import numpy as np

from astrocore import advisor as A

T0 = dt.datetime(2026, 11, 20, 21, 0, 0)
MANIFEST = ["path", "timestamp", "cls", "group", "stars", "fwhm_px", "elong", "sky", "exposure_s", "iso"]


def _kinds(items, level=None):
    return [a["kind"] for a in items if level is None or a["level"] == level]


# ---------------------------------------------------------------------------- the rules
def test_sampling_verdicts():
    assert A.sampling(1.2)["verdict"] == "under"
    assert A.sampling(3.0)["verdict"] == "well"
    over = A.sampling(6.0, 9.6, 1.6)
    assert over["verdict"] == "over" and "binning" in over["advice"] and "0.50x" in over["advice"]
    assert "9.6\" at 1.60\"/px" in over["text"]
    # before shooting: the seeing setting, not a measured star size
    pre = A.sampling(3.0 / 0.69, 3.0, 0.69, measured=False)
    assert pre["verdict"] == "over" and pre["text"].startswith("oversampled: 3.0\" seeing spans 4.3 px")
    assert A.sampling(float("nan"))["verdict"] is None
    # small star sizes are measured at half resolution: the advice says so
    assert "half resolution" in A.sampling(1.3)["advice"]


def test_lucky_sampling():
    # a 3.75 um camera samples best at f/11-f/19 (3-5x the pixel size)
    assert A.lucky_sampling(13.9, 3.75)["verdict"] == "well"
    assert A.lucky_sampling(13.9, 3.75)["best"] == [11.2, 18.8]
    over = A.lucky_sampling(27.8, 3.75)              # a 2x Barlow on the Mak
    assert over["verdict"] == "over" and "weaker Barlow" in over["advice"]
    under = A.lucky_sampling(5.0, 4.3)
    assert under["verdict"] == "under" and "Barlow" in under["advice"]
    assert A.lucky_sampling(None, 3.75)["verdict"] is None


def test_sub_length_read_noise_limited():
    # sky noise variance 1.5x the read noise's: read-noise limited; longer subs advised
    a = A.sub_length(30, math.sqrt(2.5) * 3.0, 3.0, sky_frac=0.01)
    assert a["level"] == A.CHANGE and a["kind"] == "sub_length"
    assert abs(a["sky_to_read_variance"] - 1.5) < 1e-6
    assert a["suggested_s"] >= 180 and "read-noise limited" in a["message"]
    assert a["gain"] > 0.3


def test_sub_length_capped_by_sky_and_comet():
    # the sky already at 10 % of full scale: at most 1.5x longer
    a = A.sub_length(60, math.sqrt(2.0) * 3.0, 3.0, sky_frac=0.10)
    assert a["suggested_s"] <= 90 and "15 %" in a["message"]
    # a comet's motion allows at most 40 s
    b = A.sub_length(30, math.sqrt(2.0) * 3.0, 3.0, sky_frac=0.01, max_s=40, max_why="the comet's motion allows no longer")
    assert b["suggested_s"] == 40 and "comet" in b["message"]
    # already near the sky cap: a higher ISO instead
    c = A.sub_length(60, math.sqrt(2.0) * 3.0, 3.0, sky_frac=0.14)
    assert "higher ISO" in c["message"] and "suggested_s" not in c


def test_sub_length_sky_limited():
    a = A.sub_length(300, math.sqrt(41) * 3.0, 3.0, sky_frac=0.05)
    assert a["level"] == A.OK and "sky-limited" in a["message"] and a["suggested_s"] < 300
    b = A.sub_length(120, math.sqrt(16) * 3.0, 3.0)
    assert b["level"] == A.OK and "keep this sub length" in b["message"]
    assert A.sub_length(30, 5.0, 0.0) is None


def test_sub_length_small_gain_is_info():
    # sky variance 5x the read noise's: longer subs would gain under 15 %: worth knowing, not a change
    a = A.sub_length(30, math.sqrt(6.0) * 3.0, 3.0, sky_frac=0.01)
    assert a["level"] == A.INFO and a["gain"] < 0.15 and "nearly sky-limited" in a["message"]


def test_sub_length_tracking_note():
    a = A.sub_length(30, math.sqrt(2.0) * 3.0, 3.0, sky_frac=0.01, elongation=1.45)
    assert "tracking" in a["message"]


def test_dither():
    t = np.arange(40) * 60.0
    drift = A.dither(0.02 * t, 0.01 * t, t, 3.7)
    assert drift["level"] == A.CHANGE and "never dithered" in drift["message"] and drift["suggested_px"] == 12
    rng = np.random.default_rng(3)
    small = A.dither(rng.normal(0, 2.5, 40), rng.normal(0, 2.5, 40), t, 4.0)
    assert small["level"] == A.CHANGE and "only about" in small["message"]
    good = A.dither(rng.normal(0, 12, 40), rng.normal(0, 12, 40), t, 4.0)
    assert good["level"] == A.OK and "enough" in good["message"]
    assert A.dither([1, 2], [1, 2], [0, 1]) is None
    assert A.dither_amount(float("nan")) == 10 and A.dither_amount(20) == 30


def test_nice_seconds_and_format():
    assert A.nice_seconds(37) == 40 and A.nice_seconds(37, up=False) == 30
    assert A.fmt_s(90) == "1.5 min" and A.fmt_s(120) == "2 min" and A.fmt_s(0.004) == "1/250 s"


# ---------------------------------------------------------------------------- a deep-sky run folder
def _night_folder(tmp_path, exposure=30, frame_noise=4.5, read_noise=3.0, dithered=False, fwhm=3.6, scale=1.5):
    """A deepskyproc run folder: manifest.csv, calibration\\calibration.json (a master bias),
    stacks\\<group>\\report.json with each frame's noise and transform, gear.json."""
    out = tmp_path / "run"
    g = "300mm_ISO800_30s"
    rng = np.random.default_rng(5)
    frames, rows = [], []
    for i in range(20):
        name = f"IMG_{i:04d}.CR2"
        dx, dy = (rng.normal(0, 12), rng.normal(0, 12)) if dithered else (0.0, 0.0)
        x, y = 1.5 * i + dx, 0.8 * i + dy                      # a slow drift, dithered or not
        k = 1.0 + 0.02 * rng.standard_normal()
        frames.append({"path": f"C:/lights/{name}", "m": [[1, 0, -x], [0, 1, -y]], "k": k,
                       "noise_norm": frame_noise * k})
        rows.append({"path": f"C:/lights/{name}", "timestamp": (T0 + dt.timedelta(seconds=40 * i)).isoformat(),
                     "cls": "light", "group": g, "stars": 300, "fwhm_px": fwhm, "elong": 1.1, "sky": 0.01,
                     "exposure_s": exposure, "iso": 800})
    out.mkdir(parents=True)
    with open(out / "manifest.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=MANIFEST)
        w.writeheader()
        w.writerows(rows)
    (out / "calibration").mkdir()
    bias = str(out / "calibration" / "bias.npy")
    (out / "calibration" / "calibration.json").write_text(json.dumps({
        "groups": {g: {"bias": bias, "dark": None, "flat": None}},
        "masters": {"b": {"kind": "bias", "file": bias, "stats": {"frames": 400, "pixel_noise": read_noise}}}}))
    (out / "stacks" / g).mkdir(parents=True)
    (out / "stacks" / g / "report.json").write_text(json.dumps({
        "group": g, "frames": frames, "fwhm_px_median": fwhm, "image_scale_arcsec_px": scale}))
    return out, g


def test_night_report_read_noise_limited_undithered(tmp_path):
    out, g = _night_folder(tmp_path)
    rep = A.night_report(out, "deepskyproc", "M42 2026-11-20")
    changes = _kinds(rep["advice"], A.CHANGE)
    assert "sub_length" in changes and "dither" in changes
    sub = next(a for a in rep["advice"] if a["kind"] == "sub_length")
    assert sub["group"] == g and sub["read_noise_from"] == "bias"
    assert abs(sub["sky_to_read_variance"] - (4.5 ** 2 - 3.0 ** 2) / 3.0 ** 2) < 0.02
    samp = next(a for a in rep["advice"] if a["kind"] == "sampling")
    assert samp["verdict"] == "well" and abs(samp["fwhm_arcsec"] - 5.4) < 1e-6
    assert rep["summary"].startswith("2 things")
    assert rep["groups"][0]["read_noise_from"] == "bias"


def test_night_report_sky_limited_dithered_oversampled(tmp_path):
    out, _g = _night_folder(tmp_path, exposure=180, frame_noise=12.0, dithered=True, fwhm=6.5, scale=0.7)
    rep = A.night_report(out, "deepskyproc")
    lv = {a["kind"]: a["level"] for a in rep["advice"]}
    assert lv["sub_length"] == A.OK and lv["dither"] == A.OK and lv["sampling"] == A.CHANGE
    assert "oversampled" in next(a["message"] for a in rep["advice"] if a["kind"] == "sampling")


def test_night_no_bias_or_dark(tmp_path):
    out, g = _night_folder(tmp_path)
    (out / "calibration" / "calibration.json").write_text(json.dumps({"groups": {g: {}}, "masters": {}}))
    rep = A.night_report(out, "deepskyproc")
    assert "read_noise_unknown" in _kinds(rep["advice"], A.INFO)


def test_night_write_and_never_fails(tmp_path):
    out, _g = _night_folder(tmp_path)
    r = A.night(out, "deepskyproc", None, "M42")
    assert (out / A.FILE_MD).is_file() and (out / A.FILE_JSON).is_file()
    md = (out / A.FILE_MD).read_text(encoding="utf-8")
    assert "## To change next time" in md and "## The numbers behind it" in md
    assert json.loads((out / A.FILE_JSON).read_text())["advice"] == r["advice"]
    assert A.night(tmp_path / "missing", "deepskyproc") == {}


def test_comet_motion(tmp_path):
    out = tmp_path / "comet"
    out.mkdir()
    g = "telescope_ISO1600_120s"
    rows, fl = [], []
    for i in range(12):
        name = f"IMG_{i:04d}.CR2"
        rows.append({"path": f"C:/c/{name}", "timestamp": (T0 + dt.timedelta(seconds=130 * i)).isoformat(),
                     "cls": "light", "group": g, "stars": 100, "fwhm_px": 3.0, "elong": 1.1, "sky": 0.01,
                     "exposure_s": 120, "iso": 1600})
        fl.append({"path": f"C:/c/{name}", "group": g, "k": 1.0, "noise": [4.0, 3.5, 4.1],
                   "m_star": [[1, 0, -15.0 * i], [0, 1, 0.0]]})
    with open(out / "manifest.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=MANIFEST)
        w.writeheader()
        w.writerows(rows)
    (out / "locate.json").write_text(json.dumps({"frame_list": fl, "motion": {"speed_px_min": 2.0},
                                                 "sky": {"measured_scale_arcsec_px": 2.0}}))
    rep = A.night_report(out, "cometproc")
    cm = next(a for a in rep["advice"] if a["kind"] == "comet_motion")
    assert cm["level"] == A.CHANGE and abs(cm["moved_px"] - 4.0) < 1e-9 and abs(cm["longest_s"] - 45) < 1e-9
    assert "45 s or less" in cm["message"]
    assert "read_noise_unknown" in _kinds(rep["advice"])       # no calibration here
    assert "dither" in _kinds(rep["advice"], A.CHANGE)


# ---------------------------------------------------------------------------- captures
def _fs(level=0.6, n=500, max_value=255, diameter=None, frame=(480, 640)):
    return SimpleNamespace(ok=np.ones(n, bool), level=np.full(n, level * max_value), max_value=max_value,
                           diameter=diameter or 0.0, frame_shape=frame, surface=False)


def test_capture_oversampled_dim_rotation():
    res = {"gear": {"pixel_um": 3.75, "focal_mm": 3750, "aperture_mm": 90},     # f/41.7: a 3x Barlow
           "extract": {"median_saturated_fraction": 0.0},
           "stack": {"frames_contributing": 120, "frames_total": 3000,
                     "rotation": {"capture_span_s": 180, "max_window_s": 75, "window_used_s": 75}},
           "post": {"psf_sigma_px": 4.0}, "linear": {"scale": 1.0}}
    rec = {"exposure_ms": 8, "n_frames": 3000, "duration_s": 180, "files": ["C:/j/jup.ser"]}
    items = A.capture_advice(_fs(0.15), res, rec, "Jupiter")
    ch = _kinds(items, A.CHANGE)
    assert {"f_ratio", "dim", "frames", "rotation"} <= set(ch)
    assert "seeing" in _kinds(items, A.INFO)                      # blur 9.4 px: the seeing set the detail
    rot = next(a for a in items if a["kind"] == "rotation")
    assert "Jupiter" in rot["message"] and "60 s" in rot["message"]
    assert "but Jupiter turns" in rot["message"] and "the Jupiter" not in rot["message"]   # #125
    assert "frame_rate" in _kinds(items, A.INFO)                   # 17 fps with 8 ms frames


def test_capture_good_and_clipped():
    res = {"gear": {"pixel_um": 3.75, "focal_mm": 1250, "aperture_mm": 90},
           "extract": {"median_saturated_fraction": 0.03},
           "stack": {"frames_contributing": 800, "frames_total": 4000,
                     "rotation": {"capture_span_s": 60, "max_window_s": 90}}}
    items = A.capture_advice(_fs(0.9), res, {"exposure_ms": 30, "n_frames": 4000, "duration_s": 60}, "Mars")
    lv = {a["kind"]: a["level"] for a in items}
    assert lv["f_ratio"] == A.OK and lv["clipped"] == A.CHANGE and lv["long_exposure"] == A.CHANGE
    assert lv["rotation"] == A.OK and "frames" not in lv and "dim" not in lv


def test_capture_whole_disc_and_16_bit():
    # a whole-disc Sun at f/6 with 2.9 um pixels: undersampled, but a Barlow wouldn't fit the disc
    res = {"gear": {"pixel_um": 2.9, "focal_mm": 480, "aperture_mm": 80}}
    items = A.capture_advice(_fs(0.1, diameter=420, frame=(480, 640)), res, {}, "Sun")
    fr = next(a for a in items if a["kind"] == "f_ratio")
    assert fr["level"] == A.INFO and "mosaic or close-ups" in fr["message"]
    assert next(a for a in items if a["kind"] == "dim")["level"] == A.CHANGE
    # the same in a 16-bit container: its full scale is unknown, so the level isn't judged
    items = A.capture_advice(_fs(0.1, max_value=65535, diameter=420), res, {}, "Sun")
    assert "dim" not in _kinds(items)


def test_capture_no_aperture_and_write(tmp_path):
    items = A.capture_advice(None, {"gear": {"pixel_um": 2.9, "focal_mm": 1000}}, {})
    assert _kinds(items) == ["f_ratio"] and items[0]["level"] == A.INFO
    out = tmp_path / "cap"
    r = A.capture(_fs(), {"gear": {"pixel_um": 3.75, "focal_mm": 1250, "aperture_mm": 90}}, {}, out, "solarproc",
                  target="Sun")
    assert (out / A.FILE_MD).is_file() and r["summary"].startswith("Nothing to change")
    assert "error" in A.capture(_fs(), "not a dict", {}, out, "solarproc")


# ---------------------------------------------------------------------------- eclipses
def _eclipse_rows(partial_level=0.6, partial_sat=0.0, totality=(1 / 1000, 1 / 250, 1 / 60, 1 / 15, 0.25, 1.0, 2.0),
                  short_sat=0.0):
    rows = []
    for _i in range(20):
        rows.append({"cls": "partial", "exposure_s": 1 / 1000, "black": 100, "clip": 4100,
                     "p99_9": partial_level, "sat_frac": partial_sat})
    for j, e in enumerate(totality):
        rows.append({"cls": "totality", "exposure_s": e, "black": 100, "clip": 4100, "p99_9": 0.7,
                     "sat_frac": short_sat if j == 0 else 0.05})
    return rows


def test_eclipse_good():
    items = A.eclipse_advice(_eclipse_rows())
    assert {a["kind"]: a["level"] for a in items} == {"partial_exposure": A.OK, "totality_bracket": A.OK}


def test_eclipse_dim_partials_narrow_bracket_clipped_short():
    items = A.eclipse_advice(_eclipse_rows(partial_level=0.1, totality=(1 / 250, 1 / 60, 1 / 15), short_sat=0.01))
    lv = {a["kind"]: a for a in items}
    assert lv["partial_exposure"]["level"] == A.CHANGE and "2.8 stops" in lv["partial_exposure"]["message"]
    msg = lv["totality_bracket"]["message"]
    assert lv["totality_bracket"]["level"] == A.CHANGE and "4.1 stops" in msg and "shortest" in msg


def test_eclipse_short_longest_frame():
    # 8 stops, but nothing past 1/8 s: the outer corona is short of light
    items = A.eclipse_advice(_eclipse_rows(totality=(1 / 2000, 1 / 500, 1 / 125, 1 / 30, 1 / 8)))
    tb = next(a for a in items if a["kind"] == "totality_bracket")
    assert tb["level"] == A.CHANGE and "the longest frame was 1/8 s" in tb["message"]


def test_eclipse_clipped_partials_and_files(tmp_path):
    items = A.eclipse_advice(_eclipse_rows(partial_sat=0.01))
    assert next(a for a in items if a["kind"] == "partial_exposure")["level"] == A.CHANGE
    out = tmp_path / "ecl"
    out.mkdir()
    rows = _eclipse_rows()
    with open(out / "manifest.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    paths = A.eclipse(out)
    assert set(paths) == {"capture_advice", "capture_advice_json"} and (out / A.FILE_MD).is_file()
    assert A.eclipse(tmp_path / "missing") == {}


def test_target_names_read_as_a_sentence():
    """A planet is named bare ("Jupiter turns"), the Sun and the Moon with "the", an unknown target as "the planet"
    (#125)."""
    assert A._the("Jupiter", "planet") == "Jupiter"
    assert A._the("Moon", "target") == "the Moon" and A._the("Sun", "target") == "the Sun"
    assert A._the("", "planet") == "the planet" and A._the("planet", "planet") == "the planet"
    rot = {"capture_span_s": 20, "max_window_s": 90, "window_used_s": 20}
    res = {"gear": {"pixel_um": 3.75, "focal_mm": 1250, "aperture_mm": 90}, "extract": {},
           "stack": {"frames_contributing": 30, "frames_total": 60, "rotation": rot}}
    items = A.capture_advice(_fs(0.6, n=60), res, {"exposure_ms": 10, "n_frames": 60, "duration_s": 20}, "Saturn")
    short = next(a for a in items if a["kind"] == "rotation")
    assert "Saturn's rotation allows" in short["message"], short
    assert "the Saturn" not in short["message"]
