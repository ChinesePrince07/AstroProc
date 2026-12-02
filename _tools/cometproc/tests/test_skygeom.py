"""Orientation from a plate solve and the comet-outside-the-field check."""
import math
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from astrocore import platesolve as ps  # noqa: E402
from cometproc.skygeom import _orient  # noqa: E402

S = 1.0 / 3600  # 1"/px in degrees


def _wcs(mirror=False, rot_deg=0.0, dec=40.0):
    th = math.radians(rot_deg)
    r = np.array([[math.cos(th), -math.sin(th)], [math.sin(th), math.cos(th)]])
    base = np.array([[S if mirror else -S, 0], [0, -S]])
    return ps.WCS(150.0, dec, 1001, 801, base @ r)


def test_orientation_conventions():
    w = _wcs()                                   # sky as seen: north up, east left
    assert not w.mirrored
    assert w.north_deg([1000, 800]) == pytest.approx(90, abs=0.05)
    assert w.east_deg([1000, 800]) == pytest.approx(180, abs=0.05)
    d = {}
    _orient(d, 90, False, None)
    assert d["east_deg"] == pytest.approx(180)
    m = _wcs(mirror=True)                        # mirror image: east right
    assert m.mirrored
    assert m.east_deg([1000, 800]) == pytest.approx(0, abs=0.05) or m.east_deg([1000, 800]) == pytest.approx(360, abs=0.05)
    _orient(d, 90, True, {"psang": 90.0, "psamv": float("nan")})
    assert d["east_deg"] == pytest.approx(0)
    assert d["antisolar_deg"] == pytest.approx(0)            # PA 90 = east
    r = _wcs(rot_deg=30)
    assert r.north_deg([1000, 800]) == pytest.approx((90 + 30) % 360, abs=0.1) or \
        r.north_deg([1000, 800]) == pytest.approx(90 - 30, abs=0.1)
    _orient(d, r.north_deg([1000, 800]), False, None)
    assert d["east_deg"] == pytest.approx(r.east_deg([1000, 800]), abs=0.1)


def test_sky_geometry_flags_comet_outside_field(tmp_path, monkeypatch):
    """With a plate solve and an ephemeris, a tracked object far from the comet's position is flagged."""
    import datetime as dt
    from cometproc import config, skygeom
    from cometproc import ephem as E
    t0 = dt.datetime(2023, 2, 15, 19, 0)
    rows = [{"time": dt.datetime(2023, 2, 16, 0, 0, tzinfo=dt.timezone.utc), "ra": 150.0, "dec": 40.0,
             "ra_rate": 60.0, "dec_rate": 0.0, "psang": 90.0, "psamv": 270.0, "tmag": 6.0, "r": 1.2, "delta": 0.4},
            {"time": dt.datetime(2023, 2, 16, 1, 0, tzinfo=dt.timezone.utc), "ra": 150.01, "dec": 40.0,
             "ra_rate": 60.0, "dec_rate": 0.0, "psang": 90.0, "psamv": 270.0, "tmag": 6.0, "r": 1.2, "delta": 0.4}]
    monkeypatch.setattr(E, "query", lambda *a, **k: {"ok": True, "rows": rows, "target": "Test comet",
                                                     "source": "test", "center": "500"})
    w_full = ps.WCS(150.5, 40.0, 1001, 801, [[-S, 0], [0, -S]])        # field 0.5 deg away
    monkeypatch.setattr(skygeom, "plate_solve", lambda *a, **k: (w_full, "solved", (1600, 2000)))

    class Rep:
        def __init__(self):
            self.w = []

        def info(self, m):
            pass

        def warning(self, m):
            self.w.append(m)
    settings = config.load_config(None)
    settings["ephemeris"]["designation"] = "C/2099 Z9"
    settings["site"].update(latitude=51.48, longitude=0.0, timezone="UTC")
    rep = Rep()
    meta = {"ref": {"camera": "", "focal_mm": None, "group": "g"}}
    out = skygeom.sky_geometry(settings, None, meta, "ref", {"ref": 300.0}, t0, None, ["ref"], tmp_path, None,
                               rep, cal_dir=None, comet_xy=np.array([1000.0, 800.0]))
    assert out["orientation_from"] == "plate solve"
    assert "outside this frame" in out["warning"]
    assert out["sun_deg"] == pytest.approx(0.0, abs=0.1)              # PA 90 = east = left; Sun opposite
