"""Per-frame sky checks with stand-ins for ASTAP, the calibrated frames and Horizons."""
import datetime as dt
import math
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cometproc import ephem  # noqa: E402
from astrocore import platesolve as ps  # noqa: E402
from cometproc import skycheck  # noqa: E402
from cometproc.config import load_config  # noqa: E402

SHAPE = (400, 600)                      # half-resolution frames
SCALE = 1.4                             # "/px (half res)
T0 = dt.datetime(2023, 2, 1, 2, 0)      # camera clock = UTC here
SPEED = 12.0                            # comet: 12"/min towards PA 90 (east)


def comet_at(minutes):
    ra = 120.0 + SPEED * minutes / 3600 / math.cos(math.radians(20))
    return ra, 20.0


def rows():
    out = []
    for k in range(-2, 40):
        t = (T0 + dt.timedelta(minutes=5 * k)).replace(tzinfo=dt.timezone.utc)
        ra, dec = comet_at(5 * k)
        out.append({"time": t, "ra": ra, "dec": dec, "ra_rate": SPEED * 60, "dec_rate": 0.0, "tmag": 8.0,
                    "r": 1.0, "delta": 0.5, "sot": 100.0, "psang": 70.0, "psamv": 270.0})
    return out


def wcs_for(minutes, dx=0.0, dy=0.0, offset=(0.0, 0.0)):
    """A frame centred on the comet at that time (the mount follows it), drifting by (dx, dy) px;
    offset (east, north arcmin): aimed that far from the comet."""
    s = SCALE / 3600
    ra, dec = comet_at(minutes)
    ra += offset[0] / 60 / math.cos(math.radians(dec))
    return ps.WCS(ra, dec + offset[1] / 60, 301 + dx, 201 + dy, [[-s, 0], [0, -s]])


class Rep:
    def __init__(self):
        self.msgs = []

    def info(self, m, *a, **k):
        self.msgs.append(m)

    warning = info

    def progress(self, *a, **k):
        pass


@pytest.fixture
def world(monkeypatch, tmp_path):
    frames = [f"/x/IMG_{i:04d}.CR2" for i in range(6)]
    tmin = {p: 10.0 * i for i, p in enumerate(frames)}
    wcs = {Path(p).stem: wcs_for(tmin[p], 3 * i, -2 * i) for i, p in enumerate(frames)}   # drifting a little
    monkeypatch.setattr(ps, "find_astap", lambda settings, library=None: "astap")
    monkeypatch.setattr(ps, "solve", lambda exe, lum, name, workdir, **k: (wcs[name], "solved"))
    monkeypatch.setattr(skycheck._dstack, "_load_calibrated", lambda p, g, c: (None, {"cfa": [[0, 1], [1, 2]]},
                                                                               np.zeros((2 * SHAPE[0], 2 * SHAPE[1]), np.float32), None))
    monkeypatch.setattr(skycheck._frames, "superpixel", lambda img, cfa: np.zeros(SHAPE + (3,), np.float32))
    monkeypatch.setattr(ephem, "query", lambda *a, **k: {"ok": True, "rows": rows(), "target": "Test (C/2099 Z9)"})
    s = load_config(None)
    s["ephemeris"]["designation"] = "C/2099 Z9"
    s["site"].update(latitude=51.48, longitude=0.0, timezone="UTC")
    from cometproc import gearcheck
    gearcheck.write(tmp_path, {"setup": "Mak", "pixel_um": 4.3, "focal_mm": 1250, "mirrored": False})
    s["platesolve"]["frames"] = "all"
    meta = {p: {"group": "g", "camera": "", "focal_mm": "0"} for p in frames}

    def res_at(offsets=None, minutes_late=0.0):
        """The tracked object in each frame: the comet (optionally `minutes_late`, as with a wrong
        clock), shifted by offsets[p] arcmin (east, north)."""
        out = {}
        for p in frames:
            ra, dec = comet_at(tmin[p] + minutes_late)
            e, n = (offsets or {}).get(p, (0.0, 0.0))
            ra += e / 60 / math.cos(math.radians(dec))
            dec += n / 60
            x, y = wcs[Path(p).stem].world2pix([ra, dec])[0]
            out[p] = {"comet": {"x": float(x), "y": float(y)}, "shape": [2 * SHAPE[0], 2 * SHAPE[1]]}
        return out

    def star_m(bad=None, missing=()):
        """True star transforms (frame -> reference frame 0) from the WCS, one of them wrong."""
        m = {}
        for p in frames:
            if p in missing:
                continue
            m[p] = ps.transform_between(wcs[Path(p).stem], wcs[Path(frames[0]).stem], SHAPE)
            if p == bad:
                m[p] = m[p] + np.array([[0, 0, 12.0], [0, 0, -9.0]])
        return m

    def run(res, sm, remeasure=None):
        return skycheck.sky_checks(s, None, res, meta, frames, tmin, T0, sm, frames[0], tmp_path, tmp_path, None,
                                   Rep(), remeasure)
    def aim_off(offset):
        for i, p in enumerate(frames):
            wcs[Path(p).stem] = wcs_for(tmin[p], 3 * i, -2 * i, offset)
    return {"frames": frames, "wcs": wcs, "res_at": res_at, "star_m": star_m, "run": run, "tmin": tmin,
            "aim_off": aim_off}


def test_consistent_night(world):
    f = world["frames"]
    out = world["run"](world["res_at"](), world["star_m"](bad=f[4], missing=(f[3],)))
    assert out["solved"] == 6 and not out["drop"] and out["clock_offset_min"] is None
    assert set(out["sky_m"]) == {f[3], f[4]}
    assert out["sky_m"][f[3]][1] == "sky (plate solve)" and out["sky_m"][f[4]][1] == "sky (star match disagreed)"
    good = world["star_m"]()
    for p in (f[3], f[4]):
        assert np.allclose(out["sky_m"][p][0], good[p], atol=0.05)


def test_wrong_object_found_again_or_dropped(world):
    f = world["frames"]
    res = world["res_at"]({f[2]: (4.0, 1.0), f[5]: (-3.0, 3.5)})
    asked = {}

    def remeasure(p, xy_full, r_half):
        asked[p] = (xy_full, r_half)
        if p == f[2]:                    # the coma is where it should be
            x, y = (xy_full - 0.5) / 2
            return {"ok": True, "comet": {"x": float(x) + 1.0, "y": float(y)}}
        return {"ok": False, "error": "no coma near the expected position"}
    out = world["run"](res, world["star_m"](), remeasure)
    assert set(asked) == {f[2], f[5]}
    true2 = world["res_at"]()[f[2]]["comet"]
    x, y = (asked[f[2]][0] - 0.5) / 2
    assert math.hypot(x - true2["x"], y - true2["y"]) < 0.5         # searched at the right spot
    assert asked[f[2]][1] == pytest.approx(3 * 60 / SCALE, rel=1e-6)
    assert f[2] in out["remeasured"] and f[5] in out["drop"] and "no coma there" in out["drop"][f[5]]


def test_clock_error_is_not_a_wrong_object(world):
    out = world["run"](world["res_at"](minutes_late=30.0), world["star_m"]())
    assert not out["drop"]
    assert out["clock_offset_min"] == pytest.approx(30.0, abs=0.5)
    assert any("clock_offset_s to +1800" in n for n in out["notes"])


def test_bright_star_framed_by_mistake(world):
    # every frame shows an object 1.5 deg from the comet, across its path: nothing to do with the clock
    f = world["frames"]
    world["aim_off"]((10.0, 89.0))
    out = world["run"](world["res_at"]({p: (10.0, 89.0) for p in f}), world["star_m"]())
    assert set(out["drop"]) == set(f)
    assert all("outside this frame" in why for why in out["drop"].values())


def test_pick_frames():
    order = [f"f{i}" for i in range(20)]
    pick = skycheck.pick_frames(order, "f5", {f"f{i}" for i in range(20) if i not in (7, 8)}, 4)
    assert pick[:3] == ["f5", "f7", "f8"] and len(pick) == 7 and len(set(pick)) == 7
