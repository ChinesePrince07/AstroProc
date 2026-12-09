"""astroplan shoot: eclipse shooting plans, checked against F. Espenak's exposure tables and the
eclipses of 2023-10-14 (annular), 2024-04-08 (total and partial) and 2025-03-14 (total lunar)."""
import datetime as dt
import json
import math
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import astroplan  # noqa: E402,F401  (finds astrocore)
from astroplan import cli, shoot as SH  # noqa: E402
from astroplan.config import DEFAULTS  # noqa: E402
from astrocore import sunmoon as SM  # noqa: E402

NY = ZoneInfo("America/New_York")
CT = ZoneInfo("America/Chicago")
DALLAS = {"lat": 32.7767, "lon": -96.7970, "h": 131.0}
OPT = dict(DEFAULTS["shoot"])


def _stops(a: float, b: float) -> float:
    return abs(math.log2(a / b))


# ---- exposures --------------------------------------------------------------------------------

@pytest.mark.parametrize("q, table", [
    (8, 1 / 125),       # partial phase, ND 5.0
    (11, 1 / 1000),     # partial phase, ND 4.0; Baily's beads
    (10, 1 / 500),      # chromosphere
    (9, 1 / 250),       # prominences
    (7, 1 / 60),        # corona 0.1 R
    (1, 1),             # corona 1 R
    (-3, 15),           # corona 8 R
])
def test_espenak_solar_table_iso100_f16(q, table):
    """Espenak's table prints full-stop shutter speeds: within half a stop of the formula."""
    assert _stops(SH.exposure_s(16, 100, q), table) < 0.5


@pytest.mark.parametrize("q, table", [(7, 1 / 1000), (6, 1 / 500), (5, 1 / 250), (4, 1 / 125)])
def test_espenak_lunar_partial_iso400_f8(q, table):
    """ISO 400, f/8: 1/1000 s at umbral contact, then 1/500, 1/250, 1/125 as the shadow deepens."""
    assert _stops(SH.exposure_s(8, 400, q), table) < 0.5


def test_brightness_values():
    assert SH.partial_q(5.0) == 8
    assert SH.partial_q(4.0) == pytest.approx(11.3, abs=0.05)       # Espenak rounds to 11
    assert SH.lunar_q(0.25) == 6 and SH.lunar_q(0.5) == 5 and SH.lunar_q(0.75) == 4
    assert SH.lunar_q(0) == 8
    assert SH.DANJON_Q == {4: -3, 3: -5, 2: -7, 1: -9, 0: -11}


def test_shutter_speeds():
    assert SH.shutter(1 / 133) == "1/125"
    assert SH.shutter(1 / 1000) == "1/1000"
    assert SH.shutter(0.26) == "1/4"
    assert SH.shutter(1.9) == "2 s"
    assert SH.shutter(62) == "62 s (bulb)"
    assert SH.shutter(246) == "4.1 min (bulb)"


def test_bracket_flags_limits():
    b = SH.bracket("x", 13, 4, 400, 1, 1 / 4000)
    assert [e.label for e in b] == ["x -1 EV", "x", "x +1 EV"]
    assert "faster than the shutter" in b[0].note
    b = SH.bracket("t", -7, 13.9, 100, 0, 1 / 4000, longest_sharp_s=2.0)
    assert "will trail" in b[0].note


@pytest.mark.parametrize("text, sec", [(None, 0), ("", 0), (377, 377), ("+377", 377), ("+6m17s", 377),
                                       ("-45s", -45), ("+0:06:17", 377), ("6:17", 377), ("-1h2m", -3720),
                                       ("1.5s", 1.5)])
def test_clock_offset(text, sec):
    assert SH.parse_offset(text) == pytest.approx(sec)


def test_clock_offset_bad():
    with pytest.raises(ValueError):
        SH.parse_offset("six minutes")


# ---- plans ------------------------------------------------------------------------------------

def _plan(day, site, **kw):
    return SH.make_plan(day, site, kw.pop("f", 13.9), kw.pop("iso", 100), "test", dict(OPT, **kw.pop("opt", {})),
                        CT, **kw)


def test_total_2024_dallas():
    p = _plan(dt.date(2024, 4, 8), DALLAS, clock_offset_s=377)
    lc = SM.local_circumstances(dt.datetime(2024, 4, 8, tzinfo=CT), 32.7767, -96.7970, 131.0)
    assert p.kind == "solar" and p.eclipse_type == "total"
    assert p.contacts["C2"] == lc["C2"] and p.contacts["C3"] == lc["C3"]
    # published (NASA, via nationaleclipse.com): totality 13:40:43 - 13:44:34 CDT, 3 min 51 s
    assert p.contacts["C2"].astimezone(CT).strftime("%H:%M") == "13:40"
    assert 228 < (p.contacts["C3"] - p.contacts["C2"]).total_seconds() < 238
    assert any("3 min 5" in f for f in p.facts)
    off = [s for s in p.steps if s.filter == "OFF"]
    assert off[0].t == p.contacts["C2"] - dt.timedelta(seconds=60) and "FILTER OFF" in off[0].action
    back_on = next(s for s in p.steps if "FILTER BACK ON" in s.action)
    assert back_on.t == p.contacts["C3"] + dt.timedelta(seconds=15)
    for s in p.steps:                            # the filter is off only around totality
        if s.filter == "OFF":
            assert off[0].t <= s.t <= p.contacts["C3"]
        elif p.contacts["C2"] <= s.t <= p.contacts["C3"]:
            pytest.fail(f"filter on in totality: {s}")
    brackets = [s for s in p.steps if s.action.startswith("corona bracket")]
    assert len(brackets) >= 3
    last = brackets[-1]
    assert last.t + dt.timedelta(seconds=sum(e.seconds + 1 for e in last.exposures)) \
        <= p.contacts["C3"] - dt.timedelta(seconds=OPT["edge_s"]) + dt.timedelta(seconds=1)
    assert [s.t for s in p.steps] == sorted(s.t for s in p.steps)
    r = SH.rows(p, CT)
    assert r[0]["camera"] != r[0]["time"]
    c2 = next(x for x, s in zip(r, p.steps, strict=True) if s.t == p.contacts["C2"])
    assert dt.datetime.strptime(c2["camera"], "%H:%M:%S") - dt.datetime.strptime(c2["time"], "%H:%M:%S") \
        == dt.timedelta(seconds=377)


def test_annular_2023_albuquerque_keeps_the_filter_on():
    p = _plan(dt.date(2023, 10, 14), {"lat": 35.0844, "lon": -106.6504, "h": 1500.0})
    assert p.eclipse_type == "annular"
    assert all(s.filter == "on" for s in p.steps)
    assert any("FILTER STAYS ON" in s.action for s in p.steps)
    d = (p.contacts["C3"] - p.contacts["C2"]).total_seconds()
    assert 280 < d < 295                          # published: about 4 min 48 s


def test_partial_2024_new_york():
    p = _plan(dt.date(2024, 4, 8), {"lat": 40.7128, "lon": -74.0060, "h": 10.0})
    assert p.eclipse_type == "partial" and "C2" not in p.contacts
    assert all(s.filter == "on" for s in p.steps)
    mx = next(s for s in p.steps if s.action.startswith("maximum"))
    assert mx.t.astimezone(NY).strftime("%H:%M") == "15:25"     # published: 3:25 pm EDT, about 90 %


def test_total_lunar_2025_march():
    p = _plan(dt.date(2025, 3, 14), DALLAS, f=6.0, iso=800, opt={"danjon": 3},
              scale_arcsec_px=2.0, setup_fixed=False)
    assert p.kind == "lunar" and p.eclipse_type == "total"
    u2, u3 = p.contacts["U2"], p.contacts["U3"]
    assert u2.astimezone(CT).strftime("%H:%M") in ("01:25", "01:26")    # NASA: 06:26 UT
    assert 60 < (u3 - u2).total_seconds() / 60 < 70                     # about 65 min
    for s in p.steps:
        assert s.filter == "-"
        if u2 <= s.t <= u3:
            assert s.phase == "total" and [e.label for e in s.exposures] == ["totality L=4", "totality L=3",
                                                                                  "totality L=2"]
    u1 = next(s for s in p.steps if s.action.startswith("U1"))
    assert u1.exposures[1].label == "umbral contact"
    deeper = [s.exposures[1].seconds for s in p.steps if s.phase == "partial" and s.t < u2]
    assert deeper == sorted(deeper)                                     # longer as the shadow deepens
    assert any("longest sharp exposure" in f for f in p.facts)


def test_lunar_trail_warning_suggests_an_iso():
    p = _plan(dt.date(2025, 3, 14), DALLAS, f=13.9, iso=100, opt={"danjon": 2}, scale_arcsec_px=0.61)
    w = " ".join(p.warnings)
    assert "longer than" in w and "ISO" in w
    tot = next(s for s in p.steps if s.phase == "total")
    assert any("will trail" in e.note for e in tot.exposures)


def test_no_eclipse():
    with pytest.raises(SH.NoEclipse):
        _plan(dt.date(2026, 11, 15), DALLAS)


def test_eclipse_not_seen_from_the_site():
    with pytest.raises(SH.NoEclipse, match="can't be seen"):
        _plan(dt.date(2024, 4, 8), {"lat": -33.9, "lon": 151.2, "h": 0.0})   # Sydney


# ---- the command ------------------------------------------------------------------------------

def test_command_with_the_gear_file(tmp_path, capsys):
    out = tmp_path / "plan"
    rc = cli.main(["shoot", "--date", "2024-04-08", "--site", "32.7767,-96.7970,131", "--gear", "Mak",
                   "--set", "site.timezone=America/Chicago", "--clock-offset", "+6m17s", "--out", str(out)])
    assert rc == 0
    txt = (out / "shoot.txt").read_text(encoding="utf-8")
    assert "total solar eclipse" in txt and "f/13.9" in txt and "camera 13:47:03" in txt
    assert "corona fits out to" in txt                 # the Mak's field (4000D at 1250 mm)
    js = json.loads((out / "shoot.json").read_text(encoding="utf-8"))
    assert js["type"] == "total" and js["clock_offset_s"] == 377 and js["setup"] == "Mak"
    assert (out / "shoot.csv").read_text(encoding="utf-8").startswith("time,camera,utc,phase,action,filter")


def test_command_lens_needs_an_f_ratio(tmp_path):
    args = ["shoot", "--date", "2024-04-08", "--site", "32.78,-96.80", "--set", "site.timezone=America/Chicago",
            "--gear", "200 mm lens", "--out", str(tmp_path)]
    assert cli.main(args) == 2                         # no aperture in the gear file
    assert cli.main(args + ["--f-ratio", "8"]) == 0


def test_command_no_eclipse(tmp_path):
    assert cli.main(["shoot", "--date", "2026-11-15", "--site", "32.78,-96.80", "--gear", "Mak",
                     "--out", str(tmp_path)]) == 1


def test_info_lists_shoot():
    info = cli.tool_info()
    assert "shoot" in info["commands"] and any(c["name"] == "shoot" for c in info["extra_commands"])
    assert any(s["key"] == "shoot.danjon" for s in info["settings"])
