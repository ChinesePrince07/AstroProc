"""What astrocore shares from eclipseproc: worker pools with set-up, run folders for any
tool's stages, the camera's GPS position in EXIF, and the disc finder."""
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from astrocore import disks, frames, sessions, workers  # noqa: E402

_FLAG = "ASTROCORE_TEST_WORKER_FLAG"


def _set_flag():
    os.environ[_FLAG] = "set"


def _read_flag(_):
    return os.environ.get(_FLAG)


def _init(x):
    os.environ[_FLAG] = os.environ.get(_FLAG, "") + f"+{x}"


def test_pool_runs_setup_then_initializer():
    with workers.pool(1, initializer=_init, initargs=("init",), setup=(_set_flag,)) as p:
        assert p.submit(_read_flag, 0).result() == "set+init"


# ---- run folders ------------------------------------------------------------------------------

MARKERS = {"inventory": "manifest.csv", "hdr": ("hdr/report.json", "ring/report.json")}


def test_has_outputs_with_a_tools_markers(tmp_path):
    (tmp_path / "ring").mkdir()
    assert not sessions.has_outputs(tmp_path, "hdr", MARKERS)
    (tmp_path / "ring" / "report.json").write_text("{}")
    assert sessions.has_outputs(tmp_path, "hdr", MARKERS)        # one of several markers
    assert not sessions.has_outputs(tmp_path, "inventory", MARKERS)
    (tmp_path / "manifest.csv").write_text("")
    assert sessions.has_outputs(tmp_path, "inventory")            # the default (deepskyproc's) markers


def test_plan_run_folder_with_a_tools_stages(tmp_path):
    import datetime as dt
    import functools
    base = tmp_path / "2024-04-08"
    now = dt.datetime(2026, 11, 15, 9, 30)
    has = functools.partial(sessions.has_outputs, markers=MARKERS)
    out, src = sessions.plan_run_folder(base, ["hdr"], "1.0", now=now, outputs=has)
    assert out.name == "2024-04-08_processed-20261115-0930_v1.0" and src is None
    (out / "hdr").mkdir(parents=True)
    out2, src2 = sessions.plan_run_folder(base, ["hdr"], "1.0", now=now, outputs=has)
    assert out2 == out and src2 is None                           # no hdr results yet: same folder
    (out / "hdr" / "report.json").write_text("{}")
    out3, src3 = sessions.plan_run_folder(base, ["hdr"], "1.0", now=now, outputs=has)
    assert out3.name.endswith("-2_v1.0") and src3 == out


def test_resolve_output_follows_reuse(tmp_path):
    import json
    old, new = tmp_path / "old", tmp_path / "new"
    (old / "hdr").mkdir(parents=True)
    (old / "hdr" / "report.json").write_text("{}")
    new.mkdir()
    (new / "session.json").write_text(json.dumps({"reused": {"hdr": str(old / "hdr")}}))
    assert sessions.resolve_output(old, "hdr", "report.json", "hdr") == old / "hdr"
    assert sessions.resolve_output(new, "hdr", "report.json", "hdr") == old / "hdr"
    assert sessions.resolve_output(tmp_path, "hdr", "report.json", "hdr") is None


# ---- GPS in EXIF ------------------------------------------------------------------------------

def _r(n, d=1):
    return SimpleNamespace(num=n, den=d)


def _tag(*vals):
    return SimpleNamespace(values=list(vals))


def test_gps_from_tags():
    tags = {"GPS GPSLatitude": _tag(_r(32), _r(46), _r(3612, 100)), "GPS GPSLatitudeRef": "N",
            "GPS GPSLongitude": _tag(_r(96), _r(47), _r(4920, 100)), "GPS GPSLongitudeRef": "W",
            "GPS GPSAltitude": _tag(_r(131)), "GPS GPSAltitudeRef": _tag(0)}
    g = frames.gps_from_tags(tags)
    assert g == {"lat": pytest.approx(32.7767, abs=1e-5), "lon": pytest.approx(-96.7970, abs=1e-4), "h": 131.0}
    assert frames.gps_from_tags({}) is None
    assert frames.gps_from_tags({"GPS GPSLatitude": _tag(_r(0)), "GPS GPSLongitude": _tag(_r(0))}) is None


def test_read_exif_gps_is_opt_in(tmp_path, monkeypatch):
    """Without gps=True the metadata is as before (other tools' manifests don't change)."""
    calls = []

    def fake(path, gps=False):
        calls.append(gps)
        return {"exposure_s": 0.5} | ({"gps": {"lat": 1.0, "lon": 2.0}} if gps else {})
    monkeypatch.setattr(frames, "_read_exif_exifread", fake)
    p = tmp_path / "x.cr2"
    p.write_bytes(b"")
    assert "gps" not in frames.read_raw_exif(p)
    assert frames.read_exif(p, gps=True)["gps"] == {"lat": 1.0, "lon": 2.0}
    assert calls[-1] is True


# ---- the disc finder --------------------------------------------------------------------------

def test_fit_discs_on_a_partial_phase():
    h, w = 600, 800
    yy, xx = np.mgrid[0:h, 0:w]
    sun, moon = (400.0, 300.0, 200.0), (520.0, 260.0, 206.0)
    img = (((xx - sun[0]) ** 2 + (yy - sun[1]) ** 2) <= sun[2] ** 2).astype(np.float32)
    img[((xx - moon[0]) ** 2 + (yy - moon[1]) ** 2) <= moon[2] ** 2] = 0
    img = img * 0.8 + 0.02 + np.random.default_rng(1).normal(0, 0.005, img.shape).astype(np.float32)
    f = disks.fit_discs(img, r_sun=200.0, moon_ratio=206.0 / 200.0, smooth=1.0)
    s, m = f["sun"], f["moon"]
    assert abs(s["cx"] - sun[0]) < 1.5 and abs(s["cy"] - sun[1]) < 1.5
    assert abs(m["cx"] - moon[0]) < 3 and abs(m["cy"] - moon[1]) < 3
