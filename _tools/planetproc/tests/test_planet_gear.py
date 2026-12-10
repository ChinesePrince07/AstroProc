"""Unit tests of the gear check: ephemeris, disc measurement, matching captures to setups, the
legacy-settings rule. `python -m pytest tests` (or `python tests/test_planet_gear.py` without pytest)."""
from __future__ import annotations

import datetime as dt
import json
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from planetproc import config, ephem, gearcheck  # noqa: E402

UTC = dt.timezone.utc

GEAR = {
    "version": 1,
    "cameras": [{"name": "ZWO ASI224MC", "kind": "astro", "exif": ["ZWO ASI224MC"], "pixel_um": 3.75},
                {"name": "Canon EOS 4000D", "kind": "dslr", "exif": ["Canon EOS 4000D"], "pixel_um": 4.3}],
    "optics": [{"name": "Mak 1250", "kind": "telescope", "aperture_mm": 90, "focal_mm": 1250},
               {"name": "200 mm lens", "kind": "lens", "focal_mm": 200}],
    "accessories": [{"name": "Barlow 2x", "kind": "barlow", "factor": 2.0},
                    {"name": "Diagonal", "kind": "diagonal", "factor": 1.0, "mirrors": True}],
    "mounts": [],
    "setups": [{"name": "Mak + Barlow", "camera": "ZWO ASI224MC", "optic": "Mak 1250",
                "accessories": ["Barlow 2x", "Diagonal"], "locked": True},
               {"name": "Mak", "camera": "ZWO ASI224MC", "optic": "Mak 1250"},
               {"name": "4000D lens", "camera": "Canon EOS 4000D", "optic": "200 mm lens"}],
    "folders": {},
}


def _gear(tmp_path, monkeypatch, data=GEAR):
    p = tmp_path / "astro_gear.json"
    p.write_text(json.dumps(data))
    monkeypatch.setenv("ASTRO_GEAR", str(p))
    return gearcheck.load_gear()


# --------------------------------------------------------------------------- ephemeris
def test_builtin_ephemeris_matches_horizons():
    # JPL Horizons Ang-diam (arcsec), geocentric
    for planet, when, horizons in (("Jupiter", "2022-10-21 02:12", 48.728), ("Mars", "2022-10-22 03:20", 14.038),
                                   ("Saturn", "2022-10-22 03:28", 17.549), ("Venus", "2023-08-01 12:00", 53.840),
                                   ("Jupiter", "2026-11-05 06:00", 36.274), ("Neptune", "2023-09-19 00:00", 2.3628)):
        t = dt.datetime.strptime(when, "%Y-%m-%d %H:%M").replace(tzinfo=UTC)
        got = ephem.builtin(planet, t)["ang_diam"]
        assert abs(got / horizons - 1) < 0.005, (planet, when, got, horizons)


def test_saturn_ring_tilt():
    assert abs(ephem.saturn_ring_tilt(dt.datetime(2025, 3, 23, tzinfo=UTC))) < 0.5      # ring-plane crossing
    assert 13 < abs(ephem.saturn_ring_tilt(dt.datetime(2022, 10, 22, tzinfo=UTC))) < 17


def test_angular_diameter_offline_uses_builtin():
    r = ephem.angular_diameter("Jupiter", dt.datetime(2022, 10, 21, 2, 12, tzinfo=UTC))
    assert r["source"] == "built-in ephemeris" and abs(r["ang_diam"] - 48.73) < 0.2
    assert ephem.angular_diameter("Pluto", dt.datetime(2022, 10, 21, tzinfo=UTC)) is None
    assert "ring_tilt" in ephem.angular_diameter("Saturn", dt.datetime(2022, 10, 21, tzinfo=UTC))


def test_angular_diameter_from_horizons_table(monkeypatch, tmp_path):
    monkeypatch.delenv("PLANETPROC_OFFLINE")
    monkeypatch.setattr(ephem, "_HORIZONS_DOWN", False)
    text = ("Date__(UT)__HR:MN, , , Ang-diam, delta, deldot,\n$$SOE\n"
            " 2022-Oct-21 02:00, , , 48.70, 4.04600, 1.0,\n 2022-Oct-21 02:30, , , 48.80, 4.04500, 1.0,\n$$EOE\n")
    r = ephem.angular_diameter("Jupiter", dt.datetime(2022, 10, 21, 2, 15, tzinfo=UTC), cache_dir=tmp_path,
                               fetch=lambda params, timeout: (text, None))
    assert r["source"] == "JPL Horizons" and abs(r["ang_diam"] - 48.75) < 0.01
    # offline afterwards: the cache answers
    r = ephem.angular_diameter("Jupiter", dt.datetime(2022, 10, 21, 2, 15, tzinfo=UTC), cache_dir=tmp_path,
                               fetch=lambda params, timeout: (None, "offline"))
    assert r["source"] == "JPL Horizons (cached)"
    # unreachable and no cache: the built-in ephemeris, with the reason
    r = ephem.angular_diameter("Mars", dt.datetime(2022, 10, 22, tzinfo=UTC), cache_dir=tmp_path,
                               fetch=lambda params, timeout: (None, "Horizons not reachable"))
    assert r["source"] == "built-in ephemeris" and "not reachable" in r["horizons_error"]
    monkeypatch.setattr(ephem, "_HORIZONS_DOWN", False)


# --------------------------------------------------------------------------- measuring the disc
def _disc(size, d, k=0.7, ratio=0.935, blur=2.0, ang=25.0, seed=1):
    import cv2
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:size, 0:size] - size / 2 + 0.3
    a = math.radians(ang)
    u, v = x * math.cos(a) + y * math.sin(a), -x * math.sin(a) + y * math.cos(a)
    r2 = (u / (d / 2)) ** 2 + (v / (d / 2 * ratio)) ** 2
    img = np.where(r2 < 1, np.sqrt(np.clip(1 - r2, 0, 1)) ** k, 0).astype(np.float32)
    return cv2.GaussianBlur(img, (0, 0), blur) + rng.normal(0, 0.01, img.shape).astype(np.float32) + 0.02


def test_measure_disc_limb_darkened_and_blurred():
    for d in (40, 90, 200):
        for k in (0.4, 0.9):
            m = gearcheck.measure_disc(_disc(int(d * 1.8) + 40, d, k=k, blur=d / 40 + 1))
            assert abs(m["major_px"] / d - 1) < 0.06, (d, k, m)
            assert not m["touches_edge"]


def test_fit_disc_small_soft_discs():
    # where a brightness threshold overestimates (Mars: small disc, seeing blur a sixth of it)
    for d, blur, k in ((20, 1.7, 0.8), (30, 5.0, 0.8), (45, 3.8, 1.2), (90, 7.5, 0.3), (200, 16.7, 0.8)):
        r = gearcheck.fit_disc(_disc(int(d * 2) + 40, d, k=k, blur=blur, ratio=0.935), 0.935)
        assert abs(r["diameter_px"] / d - 1) < 0.04, (d, blur, k, r)
    img = _disc(100, 30, k=0.8, blur=5.0, ratio=1.0)
    assert gearcheck.measure_disc(img)["major_px"] / 30 > 1.08          # the threshold alone: too big
    assert abs(gearcheck.fit_disc(img, 1.0)["diameter_px"] / 30 - 1) < 0.04


def test_measure_disc_touching_the_edge():
    img = _disc(120, 100)[:, :70]
    assert gearcheck.measure_disc(img)["touches_edge"]


# --------------------------------------------------------------------------- matching and header checks
def _rec(**kw):
    r = {"id": "Jupiter/2022-10-20/x", "planet": "Jupiter", "kind": "ser", "files": ["/lib/Jupiter/2022-10-20/x.ser"],
         "camera": "ZWO ASI224MC", "camera_model": "ZWO ASI224MC", "start_utc": "2022-10-21T02:12:07Z",
         "duration_s": 60}
    r.update(kw)
    return r


def test_auto_uses_the_cameras_locked_setup(tmp_path, monkeypatch):
    g, err, path = _gear(tmp_path, monkeypatch)
    info = gearcheck.check_capture(g, _rec(), "auto", False, err, path)
    assert info["setup"] == "Mak + Barlow" and info["how"] == "camera locked" and not info["mismatches"]
    assert info["focal_mm"] == 2500 and info["mirrored"] is True
    assert abs(info["expected_scale_arcsec_px"] - 206.265 * 3.75 / 2500) < 1e-3


def test_auto_flags_a_capture_no_setup_matches(tmp_path, monkeypatch):
    g, err, path = _gear(tmp_path, monkeypatch)
    info = gearcheck.check_capture(g, _rec(camera="samsung SM-G960U", camera_model="SM-G960U", kind="mp4"),
                                   "auto", False, err, path)
    assert info["setup"] is None and "no gear setup matches it (camera SM-G960U)" in info["mismatches"][0]
    info = gearcheck.check_capture(g, _rec(camera="video 3840x2160", camera_model=None, kind="mp4"),
                                   "auto", False, err, path)
    assert "camera unknown" in info["mismatches"][0]


def test_folder_override(tmp_path, monkeypatch):
    data = json.loads(json.dumps(GEAR))
    data["folders"] = {"/lib/Jupiter/2022-10-20": "Mak"}
    g, err, path = _gear(tmp_path, monkeypatch, data)
    info = gearcheck.check_capture(g, _rec(), "auto", False, err, path)
    assert info["setup"] == "Mak" and info["how"] == "folder"


def test_named_setup_disagreements(tmp_path, monkeypatch):
    g, err, path = _gear(tmp_path, monkeypatch)
    info = gearcheck.check_capture(g, _rec(camera="Canon EOS 4000D", camera_model="Canon EOS 4000D"),
                                   "Mak", True, err, path)
    assert info["confirmed"] and "taken with a Canon EOS 4000D, but 'Mak' uses the ZWO ASI224MC" in info["mismatches"][0]
    burst = _rec(kind="burst", camera="Canon Canon EOS 4000D", camera_model="Canon EOS 4000D", lens_focal_mm=300)
    info = gearcheck.check_capture(g, burst, "4000D lens", False, err, path)
    assert any("taken at 300 mm" in m for m in info["mismatches"])
    info = gearcheck.check_capture(g, dict(burst, lens_focal_mm=None), "4000D lens", False, err, path)
    assert any("no lens focal length" in m for m in info["mismatches"])
    info = gearcheck.check_capture(g, dict(burst, lens_focal_mm=200), "4000D lens", False, err, path)
    assert not info["mismatches"]
    info = gearcheck.check_capture(g, _rec(), "Nope", False, err, path)
    assert "there is no gear setup called 'Nope'" in info["mismatches"][0]


def test_no_gear_file_carries_on(tmp_path, monkeypatch):
    g, err, path = gearcheck.load_gear()
    assert err is None and not gearcheck.has_setups(g)
    info = gearcheck.check_capture(g, _rec(), "auto", False, err, path)
    assert info["how"] == "no gear setups yet" and not info["mismatches"] and info["pixel_um"] == 3.75


def test_unreadable_gear_file(tmp_path, monkeypatch):
    p = tmp_path / "astro_gear.json"
    p.write_text("{ nope")
    monkeypatch.setenv("ASTRO_GEAR", str(p))
    g, err, path = gearcheck.load_gear()
    info = gearcheck.check_capture(g, _rec(), "auto", False, err, path)
    assert "can't be read" in info["mismatches"][0]


# --------------------------------------------------------------------------- the scale check
def test_disc_check_ok_and_missing_barlow(tmp_path, monkeypatch):
    g, err, path = _gear(tmp_path, monkeypatch)
    rec = _rec()
    ang = ephem.builtin("Jupiter", dt.datetime(2022, 10, 21, 2, 12, 37, tzinfo=UTC))["ang_diam"]
    true_scale = 206.265 * 3.75 / 2500                      # the Barlow was in
    d = ang / true_scale
    img = _disc(int(d * 1.6) + 30, d, k=0.8, blur=2.5)
    info = gearcheck.check_capture(g, rec, "auto", False, err, path)
    assert gearcheck.disc_check(info, rec, img) is None
    assert info["disc_check"] == "ok" and abs(info["implied_focal_mm"] / 2500 - 1) < 0.06
    info = gearcheck.check_capture(g, rec, "Mak", False, err, path)         # setup without the Barlow
    msg = gearcheck.disc_check(info, rec, img)
    assert msg and "effective focal length is about" in msg and info["disc_check"] == "mismatch"
    assert 2300 < info["implied_focal_mm"] < 2700 and info["scale_off"] < -0.4
    assert gearcheck.status(info).startswith("held:") is False                  # disc_check doesn't add it itself
    info["mismatches"].append(msg)
    assert gearcheck.status(info).startswith("held:")


def test_a_locked_setup_is_never_overruled_by_the_scale(tmp_path, monkeypatch):
    """The camera's locked setup (Mak + Barlow) stays even when the planet fits another setup (Mak, no
    Barlow) better: the capture is held, and the message says how to let the scale choose."""
    g, err, path = _gear(tmp_path, monkeypatch)
    rec = _rec()
    ang = ephem.builtin("Jupiter", dt.datetime(2022, 10, 21, 2, 12, 37, tzinfo=UTC))["ang_diam"]
    d = ang / (206.265 * 3.75 / (1250 * 0.88))
    img = _disc(int(d * 1.6) + 30, d, k=0.8, blur=2.5)
    info = gearcheck.check_capture(g, rec, "auto", False, err, path)
    assert info["setup"] == "Mak + Barlow" and "alternatives" not in info and not gearcheck.is_pending(info)
    msg = gearcheck.disc_check(info, rec, img)
    assert msg and info["setup"] == "Mak + Barlow" and info["how"] == "camera locked"
    assert info["disc_check"] == "mismatch" and "unlock it in AstroProc" in msg
    # a setup named for the run is never overruled: the mismatch stands
    info = gearcheck.check_capture(g, rec, "Mak + Barlow", False, err, path)
    assert gearcheck.disc_check(info, rec, img) and info["setup"] == "Mak + Barlow"
    # nothing within reach: the locked setup stays and the mismatch is reported
    d = ang / (206.265 * 3.75 / 5000)
    img = _disc(int(d * 1.3) + 30, d, k=0.8, blur=2.5)
    info = gearcheck.check_capture(g, rec, "auto", False, err, path)
    assert gearcheck.disc_check(info, rec, img) and info["setup"] == "Mak + Barlow"


def test_disc_check_skips_what_it_cannot_measure(tmp_path, monkeypatch):
    g, err, path = _gear(tmp_path, monkeypatch)
    info = gearcheck.check_capture(g, _rec(), "auto", False, err, path)
    assert gearcheck.disc_check(info, _rec(), _disc(40, 10)) is None and "only" in info["disc_check"]
    info = gearcheck.check_capture(g, _rec(), "auto", False, err, path)
    assert gearcheck.disc_check(info, _rec(), _disc(140, 90), saturated=0.3) is None
    assert "overexposed" in info["disc_check"]
    info = gearcheck.check_capture(g, _rec(planet="Unknown"), "auto", False, err, path)
    assert gearcheck.disc_check(info, _rec(planet="Unknown"), _disc(140, 90)) is None


def test_group_mismatches():
    lines = gearcheck.group_mismatches([("a", ["x"]), ("b", ["x"]), ("c", ["y"])])
    assert lines == ["2 captures (a, b): x", "1 capture (c): y"]


# --------------------------------------------------------------------------- settings
def test_old_gear_settings_are_ignored(tmp_path):
    p = tmp_path / "old.json"
    p.write_text(json.dumps({"cameras": {"ZWO ASI224MC": {"pixel_um": 3.75}, "Mine": {"match": ["M"], "bayer": None,
                                                                                    "pixel_um": 2.9}},
                             "stack": {"focal_mm": 1250}}))
    config.IGNORED.clear()
    cfg = config.load_config(p)
    assert "pixel_um" not in cfg["cameras"]["ZWO ASI224MC"] and cfg["cameras"]["Mine"]["match"] == ["M"]
    assert set(config.IGNORED) == {"old.json: cameras.ZWO ASI224MC.pixel_um", "old.json: cameras.Mine.pixel_um",
                                   "old.json: stack.focal_mm"}
    assert all("pixel_um" not in c for c in config.DEFAULTS["cameras"].values())


if __name__ == "__main__":                       # without pytest
    import inspect
    import os
    import tempfile
    import traceback

    class _MP:
        def __init__(self):
            self.undo = []

        def setenv(self, k, v):
            self.undo.append(("env", k, os.environ.get(k)))
            os.environ[k] = v

        def delenv(self, k):
            self.undo.append(("env", k, os.environ.get(k)))
            os.environ.pop(k, None)

        def setattr(self, obj, name, val):
            self.undo.append(("attr", (obj, name), getattr(obj, name)))
            setattr(obj, name, val)

        def close(self):
            for kind, k, old in reversed(self.undo):
                if kind == "env":
                    os.environ.pop(k, None) if old is None else os.environ.__setitem__(k, old)
                else:
                    setattr(k[0], k[1], old)

    bad = 0
    for name, fn in sorted(globals().items()):
        if not name.startswith("test_") or not callable(fn):
            continue
        mp, tmp = _MP(), Path(tempfile.mkdtemp(prefix="pp_test_"))
        mp.setenv("ASTRO_GEAR", str(tmp / "no_astro_gear.json"))
        mp.setenv("PLANETPROC_OFFLINE", "1")
        kw = {k: v for k, v in (("tmp_path", tmp), ("monkeypatch", mp)) if k in inspect.signature(fn).parameters}
        try:
            fn(**kw)
            print("ok  ", name)
        except Exception:  # noqa: BLE001
            bad += 1
            print("FAIL", name)
            traceback.print_exc()
        finally:
            mp.close()
    print("ALL OK" if not bad else f"{bad} FAILED")
    sys.exit(1 if bad else 0)


def test_the_measured_scale_chooses_when_no_setup_is_locked(tmp_path, monkeypatch):
    """Two telescope setups for the camera and none locked: the capture isn't held at the
    header check; the planet's disc chooses the setup, or the capture is held listing both."""
    data = json.loads(json.dumps(GEAR))
    data["setups"][0].pop("locked")
    g, err, path = _gear(tmp_path, monkeypatch, data)
    rec = _rec()
    ang = ephem.builtin("Jupiter", dt.datetime(2022, 10, 21, 2, 12, 37, tzinfo=UTC))["ang_diam"]
    for focal, want in ((2500, "Mak + Barlow"), (1250, "Mak")):
        d = ang / (206.265 * 3.75 / focal)
        img = _disc(int(d * 1.6) + 30, d, k=0.8, blur=2.5)
        info = gearcheck.check_capture(g, rec, "auto", False, err, path)
        assert info["setup"] is None and info["mismatches"] == [] and gearcheck.is_pending(info)
        assert gearcheck.disc_check(info, rec, img) is None, info.get("disc_check")
        assert info["setup"] == want and info["how"] == "camera, then the image scale"
        assert info["scale_pick"]["runner_up"] and info["disc_check"].startswith("ok")
        assert info["mirrored"] is (want == "Mak + Barlow")                 # the chosen setup's diagonal
    d = ang / (206.265 * 3.75 / (1250 * 2 ** 0.5))                           # between the two
    img = _disc(int(d * 1.6) + 30, d, k=0.8, blur=2.5)
    info = gearcheck.check_capture(g, rec, "auto", False, err, path)
    msg = gearcheck.disc_check(info, rec, img)
    assert msg and "within 35%" in msg and info["setup"] is None and "Gear tab" in msg   # 41 % from both
    info = gearcheck.check_capture(g, rec, "auto", False, err, path)
    assert gearcheck.disc_check(info, rec, None) is None                     # nothing to measure:
    assert not gearcheck.is_pending(info) and info["setup"] == "Mak + Barlow"      # the first listed, no hold
    assert info["scale_pick"]["first_listed"] and "could not be measured" in info["scale_pick_note"]


def test_resume_command_keeps_every_option():
    """The command to continue after a pause repeats the run's options, --set too."""
    import argparse
    from planetproc.cli import _resume_command
    a = argparse.Namespace(planet=["Jupiter"], kind=["video"], only=["Jupiter/2026-01-01"], match="0300",
                           limit=2, out=None, output_dir=None, config=None, sets=["post.strength=0.5"],
                           overwrite=False, skip_done=True, gear_setup="Scope A")
    from astrocore import clitools
    cmd = _resume_command(a, Path("D:/lib"), gear_confirmed=True)
    assert cmd == (f'{clitools.command("planetproc")} run --root "{Path("D:/lib")}" --planet Jupiter --kind video --only Jupiter/2026-01-01 '
                   '--match 0300 --limit 2 --set "post.strength=0.5" --skip-done --from process '
                   '--gear-setup "Scope A" --gear-confirmed')
