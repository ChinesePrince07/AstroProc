"""astroplan: planet and small-body positions worked out locally, JPL orbit lists (stand-in),
the 'what's up' sky list, events, and a plan falling back to local positions without Horizons."""
import datetime as dt
import json
import math
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from astroplan import catalogs as C  # noqa: E402
from astroplan import events as EV  # noqa: E402
from astroplan import orbits as O  # noqa: E402
from astroplan import sky  # noqa: E402
from astroplan import targets as T  # noqa: E402
from astroplan.config import load_config  # noqa: E402

UTC = dt.timezone.utc


# --------------------------------------------------------------------------- planets

@pytest.mark.parametrize("name,date,elong,dec", [
    ("Jupiter", dt.datetime(2023, 11, 3, tzinfo=UTC), 178, 13.5),     # opposition
    ("Saturn", dt.datetime(2023, 8, 27, tzinfo=UTC), 177, -11.8),     # opposition
    ("Mars", dt.datetime(2025, 1, 16, tzinfo=UTC), 175, 25.2),        # opposition, far north
    ("Venus", dt.datetime(2023, 6, 4, tzinfo=UTC), 45.4, None),       # greatest eastern elongation 45.4 deg
])
def test_planet_events(name, date, elong, dec):
    o = O.planet(name, O.jd(date))
    assert float(o["elong"]) == pytest.approx(elong, abs=1.5) if elong < 90 else float(o["elong"]) > elong
    if dec is not None:
        assert float(o["dec"]) == pytest.approx(dec, abs=0.5)


def test_sun_from_earth_orbit_matches_sun_series():
    """The Sun seen from the Earth-Moon barycentre (J2000) against sky.sun_radec (of date): the
    difference is precession, ~50"/year since 2000."""
    t = dt.datetime(2026, 11, 4, 12, tzinfo=UTC)
    ra, dec = O.ecl_to_radec(-O.earth_helio(O.jd(t)))
    sr, sd = sky.sun_radec(t)
    prec = 50.29 / 3600 * 26.8
    assert sky.separation(float(ra), float(dec), sr, sd) == pytest.approx(prec, abs=0.06)


def test_planet_sizes_and_brightness():
    o = O.planet("Jupiter", O.jd(dt.datetime(2023, 11, 3, tzinfo=UTC)))
    assert float(o["ang_diam"]) == pytest.approx(49.5, abs=1.0) and float(o["mag"]) == pytest.approx(-2.9, abs=0.2)


# --------------------------------------------------------------------------- comets and asteroids

def test_kepler_and_conics():
    M, e = np.linspace(-3, 3, 13), np.array([0.0, 0.3, 0.9, 0.99, 0.9999] * 3)[:13]
    E = O.kepler_E(M, e)
    assert np.allclose(E - e * np.sin(E), np.remainder(M + np.pi, 2 * np.pi) - np.pi, atol=1e-10)
    tp = 2460000.5
    assert np.linalg.norm(O.conic_position(0.587, 0.967, 162.3, 58.4, 111.3, tp, tp)) == pytest.approx(0.587)
    # an ellipse, a parabola and a hyperbola of the same q agree near perihelion
    ps = [O.conic_position(1.0, e, 30, 40, 50, tp, tp + 30) for e in (0.99999, 1.0, 1.00001)]
    assert np.allclose(ps[0], ps[1], atol=1e-4) and np.allclose(ps[1], ps[2], atol=1e-4)
    # a circular orbit at 1 au has the Earth's period
    p0 = O.conic_position(1.0, 0.0, 0, 0, 0, tp, tp)
    p1 = O.conic_position(1.0, 0.0, 0, 0, 0, tp, tp + 365.2568983)
    assert np.allclose(p0, p1, atol=1e-6)


def test_magnitude_laws():
    assert float(O.comet_mag(5.0, 10.0, 1.0, 1.0)) == pytest.approx(5.0)
    assert float(O.comet_mag(5.0, 10.0, 2.0, 1.0)) == pytest.approx(5 + 10 * math.log10(2))
    assert float(O.hg_mag(3.34, 0.12, 2.0, 1.0, 0.0)) == pytest.approx(3.34 + 5 * math.log10(2), abs=1e-6)
    assert float(O.hg_mag(3.34, 0.12, 2.0, 1.0, 20.0)) > float(O.hg_mag(3.34, 0.12, 2.0, 1.0, 0.0)) + 0.5


NIGHT = dt.date(2026, 11, 4)
JD_NIGHT = O.jd(dt.datetime(2026, 11, 5, 5, tzinfo=UTC))


def fake_sbdb():
    """A stand-in for JPL's SBDB Query API: a bright comet placed opposite the Sun tonight, a faint
    one, and two asteroids (one Ceres-like, one too faint)."""
    calls = []
    # a comet at perihelion 1.3 au tonight, its perihelion direction pointing away from the Sun as seen from
    # Earth: put perihelion at the Earth's heliocentric longitude (opposition-like geometry)
    ex, ey, _ = O.earth_helio(JD_NIGHT)
    lon = math.degrees(math.atan2(ey, ex))

    def fetch(params, timeout):
        calls.append(params)
        if params["sb-kind"] == "c":
            fields = C.COMET_FIELDS
            data = [["C/2026 Z1 (Testcomet)", "2026 Z1", None, "C", "2461000.5", "0.999", "1.3", "10.0", "0.0",
                     f"{lon:.4f}", f"{JD_NIGHT:.4f}", "6.0", "10.0"],
                    ["C/2026 Z2 (Faint)", "2026 Z2", None, "C", "2461000.5", "0.5", "4.0", "10.0", "0.0",
                     f"{lon:.4f}", f"{JD_NIGHT:.4f}", "15.0", "10.0"],
                    ["999P/Brokenelements", "999P", None, "P", None, None, None, None, None, None, None, "9", "10"]]
        else:
            fields = C.ASTEROID_FIELDS
            data = [["     1 Ceres (A801 AA)", "1", "Ceres", "2461000.5", "0.0785", "2.7666", None, "10.59",
                     "80.25", "73.42", f"{(lon - 80.25 - 73.42) % 360:.3f}", "3.34", "0.12"],
                    ["99999 Dim (1999 XX1)", "99999", "Dim", "2461000.5", "0.1", "2.8", None, "5", "10", "20",
                     "30", "10.9", "0.15"]]
        return {"signature": {"version": "1.0"}, "count": str(len(data)), "fields": fields, "data": data}, None
    fetch.calls = calls
    return fetch


def test_orbit_lists_update_cache_and_parse(tmp_path):
    cs = load_config(None)["catalogs"]
    f = fake_sbdb()
    res = C.update(tmp_path, cs, fetch=f)
    assert res["comets"]["updated"] and res["asteroids"]["count"] == 2 and len(f.calls) == 2
    q = f.calls[0]
    assert q["sb-kind"] == "c" and json.loads(q["sb-cdata"]) == {"AND": ["q|LT|8.0", "M1|DF"]}
    # fresh: no second download; force: downloads
    assert not C.update(tmp_path, cs, fetch=f)["comets"]["updated"] and len(f.calls) == 2
    assert C.update(tmp_path, cs, fetch=f, force=True)["comets"]["updated"] and len(f.calls) == 4
    # offline: the old copy stays
    res = C.update(tmp_path, cs, fetch=lambda p, t: (None, "JPL SBDB not reachable (test)"), force=True)
    assert res["comets"]["error"] and C.status(tmp_path)["comets"]["count"] == 3
    cm = C.load(tmp_path, "comet")
    assert cm.designations[:2] == ["C/2026 Z1", "C/2026 Z2"] and cm.find("C/2026 Z1") == 0
    assert list(C.sanity(cm)) == [True, True, False]
    ast = C.load(tmp_path, "asteroid")
    assert ast.names[0] == "1 Ceres (A801 AA)" and ast.find("Ceres") == 0 and ast.find("1") == 0
    o = C.observe(cm, JD_NIGHT, np.array([0]))
    assert float(o["r"][0]) == pytest.approx(1.3, abs=1e-3) and float(o["elong"][0]) > 150
    assert float(o["mag"][0]) == pytest.approx(6 + 5 * math.log10(float(o["delta"][0])) + 10 * math.log10(1.3), abs=1e-6)


# --------------------------------------------------------------------------- the sky list

class Rep:
    def __init__(self):
        self.msgs = []

    def info(self, m):
        self.msgs.append(m)

    warning = say = info


def _settings(**sky_over):
    s = load_config(None)
    s["site"].update(latitude=51.48, longitude=0.0, elevation_m=0, timezone="Europe/London")
    s["sky"]["eclipse_months"] = 0          # no Horizons in these tests (test_eclipses has its own)
    s["sky"].update(sky_over)
    return s


def test_sky_night(tmp_path):
    from astroplan.whatsup import run_sky
    s = _settings()
    s["plan"]["targets"] = ["M 42", "Ceres"]
    out = tmp_path / "sky"
    res = run_sky(s, NIGHT, None, tmp_path, out, Rep(), fetch=fake_sbdb())
    assert res["status"] == "ok" and res["up"] > 50
    txt = (out / "sky.txt").read_text(encoding="utf-8")
    assert "Southern Taurids (PEAK NIGHT" in txt                    # 2026's peak is Nov 5
    assert "waning crescent" in txt and "next new Moon Nov 09" in txt
    j = json.loads((out / "sky.json").read_text(encoding="utf-8"))
    names = [t["target"]["name"] for t in j["targets"]]
    assert "C/2026 Z1" in names and "C/2026 Z2" not in names       # bright comet in, faint one out
    assert any(n.startswith("1 Ceres") for n in names) and not any("Dim" in n for n in names)
    m31 = next(t for t in j["targets"] if t["target"]["name"].startswith("M 31"))
    assert m31["best_setup"] == "200 mm lens" and m31["highest"] > 75
    m42 = next(t for t in j["targets"] if t["target"]["name"].startswith("M 42"))
    assert m42["watch"] and 30 < m42["highest"] < 36
    sat = next(t for t in j["targets"] if t["target"]["name"] == "Saturn")
    assert sat["best_setup"] == "Mak" and 34 < sat["highest"] < 46
    assert j["targets"][0]["score"] == pytest.approx(100)
    assert (out / "sky_map.png").exists() and (out / "tonight.png").exists()
    assert len((out / "sky.csv").read_text(encoding="utf-8").splitlines()) == res["up"] + 1


def test_sky_at_a_time_and_kinds(tmp_path):
    from astroplan.whatsup import run_sky
    s = _settings(kinds=["planet", "moon"])
    res = run_sky(s, NIGHT, dt.time(5, 30), tmp_path, tmp_path / "o", Rep(), offline=True)
    j = json.loads((tmp_path / "o" / "sky.json").read_text(encoding="utf-8"))
    kinds = {t["target"]["kind"] for t in j["targets"]}
    assert res["status"] == "ok" and kinds <= {"planet", "moon"}
    names = [t["target"]["name"] for t in j["targets"]]
    assert "Jupiter" in names and "Moon" in names and "Saturn" not in names     # Saturn has set by 05:30
    assert all(t["now_alt"] >= 20 for t in j["targets"])
    with pytest.raises(ValueError):
        load_config(None, {"sky": {"kinds": ["galaxies"]}})


def test_sky_without_site(tmp_path):
    from astroplan.whatsup import run_sky
    assert run_sky(load_config(None), NIGHT, None, tmp_path, tmp_path / "x", Rep(), offline=True)["status"] == "no_site"


def test_events():
    peaks = {s.name: EV.peak_time(s, dt.datetime(2026, 6, 1, tzinfo=UTC)) for s in EV.SHOWERS}
    assert peaks["Lyrids"].date() == dt.date(2026, 4, 22)
    pk = EV.peak_time(next(s for s in EV.SHOWERS if s.name == "Perseids"), dt.datetime(2026, 8, 1, tzinfo=UTC))
    assert pk.date() in (dt.date(2026, 8, 12), dt.date(2026, 8, 13))
    nx = EV.next_phases(dt.datetime(2026, 11, 4, tzinfo=UTC))
    assert abs((nx["new"] - dt.datetime(2026, 11, 9, 7, 2, tzinfo=UTC)).total_seconds()) < 3 * 3600
    pairs = EV.conjunctions([{"name": "A", "ra": 10, "dec": 0, "kind": "planet"},
                             {"name": "B", "ra": 11, "dec": 0.5, "kind": "planet"},
                             {"name": "C", "ra": 50, "dec": 0, "kind": "planet"}], 3)
    assert [(p["a"], p["b"]) for p in pairs] == [("A", "B")]


# --------------------------------------------------------------------------- commands and the plan fallback

def test_sky_and_update_commands(tmp_path, monkeypatch, capsys):
    from astroplan.cli import main
    monkeypatch.setattr(C, "_fetch", fake_sbdb())
    lib = tmp_path / "lib"
    lib.mkdir()
    assert main(["update", "--root", str(lib)]) == 0
    assert (lib / "_processed" / "_calibration" / "astroplan" / "orbits" / "comets.json").exists()
    code = main(["sky", "--root", str(lib), "--start", "2026-11-04", "--time", "23:00", "--site", "51.48,0.0",
                 "--set", "site.timezone=Europe/London", "--set", "sky.eclipse_months=0",
                 "--kind", "deep sky", "--kind", "comet", "--json"])
    assert code == 0
    ev = [json.loads(ln) for ln in capsys.readouterr().out.splitlines() if ln.strip()]
    st = next(e for e in ev if e["event"] == "session_start")
    assert Path(st["out"]).name.startswith("sky-2026-11-04_2300_")
    done = next(e for e in ev if e["event"] == "stage_done")
    assert done["summary"]["time"].startswith("2026-11-04T23:00") and done["outputs"]["images"]
    assert main(["sky", "--root", str(lib), "--time", "25:00", "--site", "51.48,0.0", "--offline"]) == 2
    monkeypatch.setattr(C, "_fetch", lambda p, t: (None, "JPL SBDB not reachable (test)"))
    assert main(["update", "--root", str(lib)]) == 4


def test_plan_falls_back_to_local_positions(tmp_path):
    from astroplan import plan
    s = _settings()
    s["plan"]["check_planets"] = False
    offline = lambda p, t: (None, "Horizons not reachable (test)")  # noqa: E731
    rep = Rep()
    res = plan.run_plan(T.resolve("Jupiter"), NIGHT, 2, s, tmp_path / "j", rep, fetch=offline)
    assert res["status"] == "ok" and any("worked out here" in m for m in rep.msgs)
    j = json.loads((tmp_path / "j" / "plan.json").read_text(encoding="utf-8"))
    assert 30 < j["nights"][0]["ang_diam"] < 40                    # Jupiter in Nov 2026: ~36"
    C.update(tmp_path, s["catalogs"], fetch=fake_sbdb())
    res = plan.run_plan(T.resolve("C/2026 Z1"), NIGHT, 2, s, tmp_path / "c", Rep(), fetch=offline, lib=tmp_path)
    assert res["status"] == "ok" and res["observable"] >= 1
    # Horizons answering "no such object" is not replaced by a guess
    res = plan.run_plan(T.resolve("Jupiter"), NIGHT, 1, s, tmp_path / "x", Rep(),
                        fetch=lambda p, t: (None, "Horizons: no such object (test)"))
    assert res["status"] == "ephemeris_failed"


def test_info_lists_extra_commands():
    from astroplan.cli import tool_info
    info = tool_info()
    assert [d["name"] for d in info["extra_commands"]] == ["sky", "frame", "eclipses", "shoot", "update"]
    assert info["interactive"] == {"command": "serve", "protocol": "astroplan/1", "title": "Planner"}
    keys = {s["key"] for s in info["settings"]}
    assert {"sky.kinds", "sky.comet_max_mag", "catalogs.refresh_hours", "frame.survey", "frame.angle_deg"} <= keys
    assert next(s for s in info["settings"] if s["key"] == "frame.survey")["choices"] == ["auto", "panstarrs", "dss", "mellinger"]


# --------------------------------------------------------------------------- precession and refraction

def test_precession_meeus_example():
    """Meeus, Astronomical Algorithms, example 21.b: theta Persei (proper motion already applied)
    from J2000 to 2028 November 13.19 TD: RA 2h46m11.331s, Dec +49 20' 54.54"."""
    from astroplan import sky
    t = dt.datetime(2028, 11, 13, 4, 33, 36, tzinfo=dt.timezone.utc)      # JD 2462088.69
    ra0 = (2 + 44 / 60 + 12.975 / 3600) * 15
    dec0 = 49 + 13 / 60 + 39.90 / 3600
    ra, dec = sky.precess(ra0, dec0, t)
    assert abs(ra - (2 + 46 / 60 + 11.331 / 3600) * 15) * 3600 < 1.5          # arcsec of RA
    assert abs(dec - (49 + 20 / 60 + 54.54 / 3600)) * 3600 < 1.0
    back = sky.precess(ra, dec, t, to_j2000=True)
    assert abs(back[0] - ra0) * 3600 < 0.01 and abs(back[1] - dec0) * 3600 < 0.01


def test_refraction():
    from astroplan import sky
    assert sky.refraction(0) == pytest.approx(0.48, abs=0.01)                 # about 29' at the horizon
    assert sky.refraction(10) * 60 == pytest.approx(5.3, abs=0.2)
    assert sky.refraction(45) * 60 == pytest.approx(1.0, abs=0.1)
    assert sky.refraction(90) == 0 and sky.refraction(-3.5) == 0
    assert abs(sky.refraction(-1.0001) - sky.refraction(-0.9999)) < 1e-3      # no jump where it tapers
    t = dt.datetime(2026, 11, 14, 3, 0, tzinfo=dt.timezone.utc)
    a_true, _ = sky.alt_az(30.0, 10.0, 51.48, 0.0, t, refract=False)
    a_seen, _ = sky.alt_az(30.0, 10.0, 51.48, 0.0, t)
    assert a_seen - a_true == pytest.approx(sky.refraction(a_true))


def test_alt_az_frames():
    """alt_az takes J2000 positions (precessed to the date) or positions of the date; the sky list's
    array version agrees with it."""
    from astroplan import sky
    from astroplan.whatsup import alt_az_arrays
    t = dt.datetime(2026, 11, 14, 4, 0, tzinfo=dt.timezone.utc)
    ra, dec = 83.82, -5.39                                                      # M 42, J2000
    pra, pdec = sky.precess(ra, dec, t)
    assert 0.2 < sky.separation(ra, dec, pra, pdec) < 0.5                       # ~0.36 deg in 2026
    assert sky.alt_az(ra, dec, 51.48, 0.0, t) == pytest.approx(
        sky.alt_az(pra, pdec, 51.48, 0.0, t, of_date=True), abs=1e-9)
    a, z = alt_az_arrays(np.array([ra]), np.array([dec]), 51.48, 0.0, [t])
    sa, sz = sky.alt_az(ra, dec, 51.48, 0.0, t)
    assert abs(a[0, 0] - sa) < 1e-6 and abs(z[0, 0] - sz) < 1e-6
    # the Moon as a target is J2000 like the rest, so it lands where moon_alt puts it
    from astroplan import orbits
    mo = orbits.moon_position(np.array([sky.jd(t)]))
    mr, md, _ = sky.moon_radec(t)
    assert sky.separation(float(mo["ra"][0]), float(mo["dec"][0]), *sky.moon_radec_j2000(t)[:2]) < 1e-6
    assert sky.alt_az(float(mo["ra"][0]), float(mo["dec"][0]), 51.48, 0.0, t, refract=False) == pytest.approx(
        sky.alt_az(mr, md, 51.48, 0.0, t, of_date=True, refract=False), abs=1e-6)
