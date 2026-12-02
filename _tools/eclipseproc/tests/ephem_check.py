"""Ephemeris check: contact times against published local circumstances.

Dallas TX, 2024-04-08 (nationaleclipse.com, from Espenak's NASA predictions):
C1 12:23:18, C2 13:40:43, C3 13:44:34, C4 15:02:41 CDT; totality 3 min 51 s.
Albuquerque NM (35.0917, -106.6557), 2023-10-14 annular (nationaleclipse.com):
C1 09:13:16, C2 10:34:34, max 10:36:59, C3 10:39:23, C4 12:09:28 MDT.
Partial only, 2024-04-08 (EclipseWise local circumstances, EDT): New York
C1 14:10:37, max 15:25:36, C4 16:36:25, magnitude 0.911, obscuration 0.899;
Miami C1 13:47:45, max 15:01:56, C4 16:13:23, magnitude 0.557, obscuration 0.462.
Published city times refer to a nominal point and a smooth lunar limb, so a
few seconds of difference are expected.

Lunar eclipses (EclipseWise, Herald/Sinnott shadow rule), UT1:
2022-05-16 total: P1 01:31:43.9, U1 02:27:30.8, U2 03:28:39.5, max 04:11:31.2,
  U3 04:54:11.5, U4 05:55:27.4, P4 06:51:11.4; umbral mag 1.41545; radii 0.7617/1.2891.
2025-03-14 total: P1 03:57:09.4, U1 05:09:22.6, U2 06:25:57.5, max 06:58:44.5,
  U3 07:32:01.5, U4 08:48:18.5, P4 10:00:31.9; umbral mag 1.18038; radii 0.6570/1.1932.
2023-10-28 partial: P1 18:01:16.6, U1 19:34:41.4, max 20:14:05.9, U4 20:52:50.3,
  P4 22:26:33.0; umbral mag 0.12393; radii 0.7362/1.2728.
(The truncated lunar series is good to ~10 arcsec: contacts within a minute,
magnitudes within 0.01; the shadow's edge on the Moon is far more diffuse.)

Run from the repository root:  python tests/ephem_check.py
"""
from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _testenv  # noqa: E402,F401  (no shared gear file)
import _spawn  # noqa: E402,F401  (stand-in readers in every worker)
import eclipseproc  # noqa: E402,F401  (finds astrocore)
from astrocore import sunmoon as ephem  # noqa: E402

EDT = dt.timezone(dt.timedelta(hours=-4))
CDT = dt.timezone(dt.timedelta(hours=-5))
PUBLISHED = {"C1": "12:23:18", "C2": "13:40:43", "C3": "13:44:34", "C4": "15:02:41"}


def main() -> int:
    c = ephem.contacts(dt.datetime(2024, 4, 8, 11, 0, tzinfo=CDT), 32.7767, -96.7970, 131, hours=5)
    worst = 0.0
    for k, v in PUBLISHED.items():
        pub = dt.datetime.combine(dt.date(2024, 4, 8), dt.time.fromisoformat(v), CDT)
        d = (c[k] - pub).total_seconds()
        worst = max(worst, abs(d))
        print(f"{k}: computed {c[k].astimezone(CDT):%H:%M:%S}, published {v}, difference {d:+.1f} s")
    dur = (c["C3"] - c["C2"]).total_seconds()
    print(f"totality {dur:.1f} s (published 231 s)")
    assert worst < 10, worst
    assert abs(dur - 231) < 5, dur
    assert ephem.local_circumstances(dt.datetime(2024, 4, 8, 11, 0, tzinfo=CDT), 32.7767, -96.7970, 131,
                                     hours=5)["type"] == "total"

    MDT = dt.timezone(dt.timedelta(hours=-6))
    cases = [("Albuquerque 2023 annular", dt.datetime(2023, 10, 14, 8, 0, tzinfo=MDT), 35.09168, -106.65566, 1520,
              "annular", MDT, {"C1": "09:13:16", "C2": "10:34:34", "max": "10:36:59", "C3": "10:39:23",
                               "C4": "12:09:28"}, None),
             ("New York 2024 partial", dt.datetime(2024, 4, 8, 13, 0, tzinfo=EDT), 40.7128, -74.0060, 10,
              "partial", EDT, {"C1": "14:10:37", "max": "15:25:36", "C4": "16:36:25"}, (0.911, 0.899)),
             ("Miami 2024 partial", dt.datetime(2024, 4, 8, 12, 0, tzinfo=EDT), 25.7617, -80.1918, 2,
              "partial", EDT, {"C1": "13:47:45", "max": "15:01:56", "C4": "16:13:23"}, (0.557, 0.462))]
    for name, start, lat, lon, h, typ, tz, pub, mo in cases:
        lc = ephem.local_circumstances(start, lat, lon, h, hours=6)
        diffs = {k: (lc[k] - dt.datetime.combine(start.date(), dt.time.fromisoformat(v), tz)).total_seconds()
                 for k, v in pub.items()}
        print(f"{name}: type {lc['type']}, magnitude {lc['magnitude']:.3f}, obscuration {lc['obscuration']:.3f}, "
              + ", ".join(f"{k} {d:+.0f} s" for k, d in diffs.items()))
        assert lc["type"] == typ, lc["type"]
        assert max(abs(d) for d in diffs.values()) < 10, diffs
        if typ == "partial":
            assert lc["C2"] is None and lc["C3"] is None
        if mo:
            assert abs(lc["magnitude"] - mo[0]) < 0.005 and abs(lc["obscuration"] - mo[1]) < 0.005, lc
    U = dt.timezone.utc
    lunar = [("2022-05-16 total", dt.datetime(2022, 5, 15, 12, tzinfo=U), "total", 1.41545, (0.7617, 1.2891),
              {"P1": "01:31:43.9", "U1": "02:27:30.8", "U2": "03:28:39.5", "max": "04:11:31.2",
               "U3": "04:54:11.5", "U4": "05:55:27.4", "P4": "06:51:11.4"}),
             ("2025-03-14 total", dt.datetime(2025, 3, 13, 12, tzinfo=U), "total", 1.18038, (0.6570, 1.1932),
              {"P1": "03:57:09.4", "U1": "05:09:22.6", "U2": "06:25:57.5", "max": "06:58:44.5",
               "U3": "07:32:01.5", "U4": "08:48:18.5", "P4": "10:00:31.9"}),
             ("2023-10-28 partial", dt.datetime(2023, 10, 28, 0, tzinfo=U), "partial", 0.12393, (0.7362, 1.2728),
              {"P1": "18:01:16.6", "U1": "19:34:41.4", "max": "20:14:05.9", "U4": "20:52:50.3",
               "P4": "22:26:33.0"})]
    for name, start, typ, umag, radii, pub in lunar:
        e = ephem.lunar_eclipse(start)
        diffs = {k: (e[k] - dt.datetime.combine(e[k].date(), dt.datetime.strptime(v, "%H:%M:%S.%f").time(), U)).total_seconds()
                 for k, v in pub.items()}
        sh = ephem.shadow(e["max"])
        print(f"lunar {name}: type {e['type']}, umbral mag {e['umbral_magnitude']:.4f} (pub {umag}), radii "
              f"{sh['r_umbra']:.4f}/{sh['r_penumbra']:.4f}, " + ", ".join(f"{k} {d:+.0f} s" for k, d in diffs.items()))
        assert e["type"] == typ
        assert max(abs(d) for d in diffs.values()) < 60, diffs
        assert abs(e["umbral_magnitude"] - umag) < 0.01
        assert abs(sh["r_umbra"] - radii[0]) < 0.0005 and abs(sh["r_penumbra"] - radii[1]) < 0.0005
        if typ != "total":
            assert e["U2"] is None and e["U3"] is None
    assert ephem.lunar_eclipse(dt.datetime(2022, 6, 1, tzinfo=U))["type"] is None      # no eclipse
    print("ephemeris check passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
