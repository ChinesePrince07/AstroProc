"""What astrocore shares from planetproc, astroplan and cometproc: the planets' built-in positions
and sizes, fixed time zones and camera clocks in UTC, and the camera's GPS position as recorded."""
import datetime as dt
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from astrocore import frames, planets, site  # noqa: E402


def test_builtin_jupiter_size():
    """Jupiter at the 2022-09-26 opposition: about 49.9 arcsec, 3.95 au."""
    b = planets.builtin("Jupiter", dt.datetime(2022, 9, 26, 20, tzinfo=dt.timezone.utc))
    assert b["delta_au"] == pytest.approx(3.95, abs=0.01)
    assert b["ang_diam"] == pytest.approx(49.9, abs=0.3)
    assert planets.builtin("Pluto", dt.datetime(2022, 9, 26)) is None


def test_saturn_ring_tilt_near_crossing():
    """The rings were edge-on in March 2025: the tilt is within a few degrees of zero."""
    assert abs(planets.saturn_ring_tilt(dt.datetime(2025, 3, 23, tzinfo=dt.timezone.utc))) < 2.5


def test_every_planet_has_its_numbers():
    for name in planets.EQ_DIAMETER_KM:
        assert name in planets.POLES and name in planets.HORIZONS_ID and name in planets.ELEMENTS


def test_fixed_zone():
    assert site.fixed_zone("UTC") is dt.timezone.utc
    assert site.fixed_zone("utc-5") == dt.timezone(dt.timedelta(hours=-5))
    assert site.fixed_zone("+5:30") == dt.timezone(dt.timedelta(hours=5, minutes=30))
    assert site.fixed_zone("local") is None and site.fixed_zone(None) is None
    assert site.fixed_zone("America/New_York") is None


def test_to_utc():
    t = dt.datetime(2023, 1, 20, 21, 0)
    assert site.to_utc(t, "America/New_York") == dt.datetime(2023, 1, 21, 2, 0, tzinfo=dt.timezone.utc)
    assert site.to_utc(t, "UTC-5") == dt.datetime(2023, 1, 21, 2, 0, tzinfo=dt.timezone.utc)
    assert site.to_utc(t, "Z") == t.replace(tzinfo=dt.timezone.utc)
    assert site.to_utc(t, "local").tzinfo == dt.timezone.utc


def _tag(*vals):
    return SimpleNamespace(values=list(vals))


def _r(n, d=1):
    return SimpleNamespace(num=n, den=d)


def test_gps_as_recorded_and_below_sea_level():
    tags = {"GPS GPSLatitude": _tag(_r(51), _r(28), _r(4801, 100)), "GPS GPSLatitudeRef": "N",
            "GPS GPSLongitude": _tag(_r(0), _r(0), _r(1, 1000)), "GPS GPSLongitudeRef": "W",
            "GPS GPSAltitude": _tag(_r(2834, 100)), "GPS GPSAltitudeRef": _tag(1)}
    g = frames.gps_from_tags(tags, rounded=False)
    assert g["lat"] == 51 + 28 / 60 + 48.01 / 3600 and g["lon"] == -0.001 / 3600 and g["h"] == -28.34
    r = frames.gps_from_tags(tags)
    assert r["lat"] == round(g["lat"], 6) and r["h"] == -28.3
