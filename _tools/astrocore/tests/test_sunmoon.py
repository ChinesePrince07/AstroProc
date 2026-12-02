"""astrocore.sunmoon: ΔT, and the Sun's and the Moon's discs against Meeus's worked examples
(Astronomical Algorithms, 2nd ed.), the Moon's phases in January 2024, and Horizons as a
cross-check (a stand-in answer)."""
import datetime as dt
import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from astrocore import sunmoon as S  # noqa: E402

UTC = dt.timezone.utc


def _jc(jde):
    return (jde - 2451545.0) / 36525


# ---- ΔT -------------------------------------------------------------------------------------

def test_delta_t_measured_values():
    assert S.delta_t(1900) == pytest.approx(-2.72)
    assert S.delta_t(2000) == pytest.approx(63.83)
    assert S.delta_t(2024.27) == pytest.approx(69.16, abs=0.02)   # eclipseproc used 69.2
    assert S.delta_t(2017.5) == pytest.approx((68.59 + 68.97) / 2)


def test_delta_t_outside_the_table():
    assert S.delta_t(1850) == pytest.approx(7.1, abs=0.5)           # Espenak & Meeus
    assert S.delta_t(1000) == pytest.approx(1574.2, abs=0.1)
    end = S._DT_TABLE[-1][0]
    assert S.delta_t(end + 1e-6) == pytest.approx(S.delta_t(end), abs=0.01)   # joined
    assert S.delta_t(2050) > S.delta_t(2030) > S.delta_t(end)
    t = end + 150 - 2015                                               # the gap has faded out
    assert S.delta_t(end + 150) == pytest.approx(67.62 + 0.3645 * t + 0.0039755 * t ** 2)


def test_delta_t_fixed_for_checks(monkeypatch):
    monkeypatch.setattr(S, "DELTA_T_FIXED", 69.2)
    assert S.delta_t(1850) == 69.2
    t = dt.datetime(2024, 4, 8, 19, tzinfo=UTC)
    jd, T = S._jd_T(t)
    assert T == (jd + 69.2 / 86400 - 2451545.0) / 36525          # exactly eclipseproc's old arithmetic


# ---- positions --------------------------------------------------------------------------------

def test_moon_position_example_47a():
    lon, lat, dist = S.moon_ecliptic(_jc(2448724.5))                  # 1992 April 12, 0h TD
    assert lon == pytest.approx(133.162655, abs=2e-6)
    assert lat == pytest.approx(-3.229126, abs=2e-6)
    assert dist == pytest.approx(368409.7, abs=0.5)
    ra, dec, _ = S.geocentric(S.TT(2448724.5))["moon"]
    assert ra == pytest.approx(134.688470, abs=1 / 3600)
    assert dec == pytest.approx(13.768368, abs=1 / 3600)


def test_sun_position_example_25b():
    ra, dec, _ = S.geocentric(S.TT(2448908.5))["sun"]                 # 1992 October 13, 0h TD
    assert ra == pytest.approx(198.378121, abs=2 / 3600)              # the series' main terms: ~1"
    assert dec == pytest.approx(-7.783817, abs=2 / 3600)


# ---- the Sun's disc ---------------------------------------------------------------------------

def test_sun_disc_example_29a():
    d = S.sun_disc(S.TT(2448908.50068))                               # 1992 October 13, 0h UT
    assert d["P_deg"] == pytest.approx(26.27, abs=0.01)
    assert d["B0_deg"] == pytest.approx(5.99, abs=0.01)
    assert d["L0_deg"] == pytest.approx(238.63, abs=0.01)
    assert d["carrington_rotation"] == 1861
    assert d["sd_deg"] * 60 == pytest.approx(16.05, abs=0.02)         # the Sun's radius in October


def test_carrington_rotation_begins_at_L0_360():
    """Two independent formulas: the start of a rotation (its own series) and L0 from the Sun's
    rotation (Meeus ch. 29) agree that L0 passes 360 then."""
    for c in (1861, 2000, 2283, 2300):
        jde = S.carrington_start(c)
        assert abs(S._wrap180(S.sun_disc(S.TT(jde))["L0_deg"])) < 0.01
        assert S.sun_disc(S.TT(jde + 0.01))["carrington_rotation"] == c
        assert S.sun_disc(S.TT(jde - 0.01))["carrington_rotation"] == c - 1


def test_sun_disc_through_a_year():
    """P stays within +-26.3 deg, B0 within +-7.25 deg; B0 is near 0 in early June and early
    December and largest in early March (south) and early September (north)."""
    ps, b0 = [], {}                                                   # the extreme B0 of each month
    for day in range(0, 366, 5):
        t = dt.datetime(2024, 1, 1, tzinfo=UTC) + dt.timedelta(days=day)
        d = S.sun_disc(t)
        ps.append(d["P_deg"])
        b0[t.month] = max(b0.get(t.month, 0.0), d["B0_deg"], key=abs)
        assert abs(d["P_deg"]) < 26.4 and abs(d["B0_deg"]) < 7.26
    assert max(ps) > 26 and min(ps) < -26
    assert b0[3] < -7 and b0[9] > 7


# ---- the Moon's disc --------------------------------------------------------------------------

def test_moon_disc_examples_48a_53a():
    d = S.moon_disc(S.TT(2448724.5))                                  # 1992 April 12, 0h TD
    assert d["illuminated"] == pytest.approx(0.6786, abs=1e-4)        # 48.a
    assert d["phase_angle_deg"] == pytest.approx(69.0756, abs=1e-3)
    assert d["bright_limb_pa_deg"] == pytest.approx(285.0, abs=0.1)
    assert d["waxing"]
    assert d["optical_libration_lon_deg"] == pytest.approx(-1.206, abs=0.001)   # 53.a
    assert d["optical_libration_lat_deg"] == pytest.approx(4.194, abs=0.001)
    assert d["libration_lon_deg"] == pytest.approx(-1.23, abs=0.005)
    assert d["libration_lat_deg"] == pytest.approx(4.20, abs=0.005)
    assert d["P_deg"] == pytest.approx(15.08, abs=0.01)
    assert d["colongitude_deg"] == pytest.approx(22.11, abs=0.01)
    assert d["subsolar_lat_deg"] == pytest.approx(1.46, abs=0.01)


@pytest.mark.parametrize("when, lit, colong, waxing", [
    ((2024, 1, 11, 11, 57), 0.0, 270, None),     # new Moon
    ((2024, 1, 18, 3, 53), 0.5, 0, True),        # first quarter
    ((2024, 1, 25, 17, 54), 1.0, 90, None),      # full Moon
    ((2024, 2, 2, 23, 18), 0.5, 180, False),     # last quarter
])
def test_moon_phases_january_2024(when, lit, colong, waxing):
    d = S.moon_disc(dt.datetime(*when, tzinfo=UTC))
    assert d["illuminated"] == pytest.approx(lit, abs=0.01)
    assert abs(S._wrap180(d["colongitude_deg"] - colong)) < 8         # libration moves it a few degrees
    if waxing is not None:
        assert d["waxing"] is waxing
    assert abs(d["libration_lon_deg"]) < 8.2 and abs(d["libration_lat_deg"]) < 7
    assert abs(d["P_deg"]) < 25


def test_radius_from_a_site():
    t = dt.datetime(2024, 1, 25, 6, tzinfo=UTC)
    site = {"lat": 51.48, "lon": 0.0, "h": 0.0}
    geo, top = S.moon_disc(t), S.moon_disc(t, site)
    assert geo["sd_how"].startswith("geocentric") and top["sd_how"] == "from the site"
    assert 0.98 < top["sd_deg"] / geo["sd_deg"] < 1.02                 # the Moon's parallax
    assert S.sun_disc(t, site)["sd_deg"] == pytest.approx(S.sun_disc(t)["sd_deg"], rel=1e-4)


# ---- Horizons as a cross-check --------------------------------------------------------------

HEADER = (" Date__(UT)__HR:MN:SC.fff, , , R.A._(ICRF), DEC_(ICRF), Illu%, Ang-diam, ObsSub-LON, "
          "ObsSub-LAT, SunSub-LON, SunSub-LAT, NP.ang, NP.dist, S-T-O, /r,")


def _answer(t, rows):
    lines = ["*******", HEADER, "*******", "$$SOE"]
    for k in (-1, 0, 1, 2):
        tt = t + dt.timedelta(minutes=k)
        lines.append(f" {tt:%Y-%b-%d %H:%M:%S}.000, , , " + ", ".join(f"{v:.6f}" for v in rows) + ", /T,")
    lines.append("$$EOE")
    return "Target body name: Moon (301)      {source: x}\n" + "\n".join(lines)


def test_disc_from_horizons_with_differences(tmp_path):
    t = dt.datetime(2024, 1, 18, 3, 53, tzinfo=UTC)
    b = S.moon_disc(t)
    # a stand-in answer: the built-in values plus known offsets (Horizons' own columns)
    cols = [b["ra"], b["dec"], b["illuminated"] * 100 + 0.1, b["sd_deg"] * 7200 + 1.0,
            b["libration_lon_deg"] + 0.2, b["libration_lat_deg"] - 0.1, 90 - b["colongitude_deg"] - 0.3,
            b["subsolar_lat_deg"], b["P_deg"] + 0.05, 100.0, b["phase_angle_deg"] - 0.02]
    asked = []

    def fetch(params, timeout_s):
        asked.append(params)
        return _answer(t, cols), None

    d = S.disc("moon", t, cache_dir=tmp_path, fetch=fetch)
    assert d["source"] == "horizons" and asked[0]["COMMAND"] == "'301'" and asked[0]["CENTER"] == "'500@399'"
    assert "14" in asked[0]["QUANTITIES"] and "15" in asked[0]["QUANTITIES"] and "17" in asked[0]["QUANTITIES"]
    df = d["differences"]
    assert df["libration_lon_deg"] == pytest.approx(0.2, abs=1e-5)
    assert df["libration_lat_deg"] == pytest.approx(-0.1, abs=1e-5)
    assert df["colongitude_deg"] == pytest.approx(0.3, abs=1e-5)
    assert df["P_deg"] == pytest.approx(0.05, abs=1e-5)
    assert df["illuminated"] == pytest.approx(0.001, abs=1e-7)
    assert df["sd_deg"] * 3600 == pytest.approx(0.5, abs=1e-3)
    assert df["phase_angle_deg"] == pytest.approx(-0.02, abs=1e-5)
    assert d["libration_lon_deg"] == pytest.approx(b["libration_lon_deg"] + 0.2, abs=1e-5)
    assert d["built_in"]["libration_lon_deg"] == b["libration_lon_deg"]
    again = S.disc("moon", t, cache_dir=tmp_path, fetch=lambda *a: (None, "offline"))
    assert again["source"].startswith("cache ") and again["differences"] == pytest.approx(df)


def test_sun_disc_from_horizons():
    t = dt.datetime(2024, 4, 8, 19, tzinfo=UTC)
    b = S.sun_disc(t)
    cols = [b["ra"], b["dec"], 100.0, b["sd_deg"] * 7200, (b["L0_deg"] + 0.01) % 360, b["B0_deg"] + 0.005,
            0.0, 0.0, b["P_deg"] - 0.01, 0.0, 0.0]
    d = S.disc("sun", t, fetch=lambda p, s: (_answer(t, cols), None))
    assert d["differences"]["L0_deg"] == pytest.approx(0.01, abs=1e-5)
    assert d["differences"]["B0_deg"] == pytest.approx(0.005, abs=1e-5)
    assert d["differences"]["P_deg"] == pytest.approx(-0.01, abs=1e-5)


def test_disc_without_horizons():
    t = dt.datetime(2024, 1, 18, tzinfo=UTC)
    d = S.disc("moon", t, fetch=lambda p, s: (None, "Horizons not reachable (URLError: offline)"))
    assert d["source"] == "built-in" and "not reachable" in d["horizons_error"]
    assert d["colongitude_deg"] == S.moon_disc(t)["colongitude_deg"]
    assert S.disc("sun", t, horizons=False)["source"] == "built-in"


def test_disc_site_keeps_its_radius():
    t = dt.datetime(2024, 1, 25, 6, tzinfo=UTC)
    site = {"lat": 51.48, "lon": 0.0, "h": 0.0}
    g = S.moon_disc(t)
    cols = [g["ra"], g["dec"], g["illuminated"] * 100, g["sd_deg"] * 7200, g["libration_lon_deg"],
            g["libration_lat_deg"], 90 - g["colongitude_deg"], g["subsolar_lat_deg"], g["P_deg"], 0, g["phase_angle_deg"]]
    d = S.disc("moon", t, site=site, fetch=lambda p, s: (_answer(t, cols), None))
    assert d["sd_deg"] == S.moon_disc(t, site)["sd_deg"] and d["sd_how"] == "from the site"
    assert abs(d["differences"]["sd_deg"]) < 1e-9 and math.isclose(d["differences"]["libration_lon_deg"], 0, abs_tol=1e-5)
