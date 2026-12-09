"""Optics and sky history across nights (astrocore.history): rows from synthetic run folders, the CSV, drift."""
from __future__ import annotations

import csv
import datetime as dt
import json
import math

import pytest

from astrocore import history

FIELDS = ["path", "timestamp", "cls", "group", "camera", "focal_mm", "iso", "exposure_s", "stars", "fwhm_px",
          "elong", "sky"]
SITE = {"name": "Royal Observatory, Greenwich", "latitude": 51.5, "longitude": -0.1, "elevation_m": 40.0,
        "timezone": "Europe/London"}


def _night_folder(root, target, night, fwhm=3.0, elong=1.12, stars=400, n=20, setup="Mak / 20D", scale=1.2,
                  group="1250mm_ISO800_30s", exposure=30, start_hour=21):
    out = root / "_processed" / target / f"{night}_processed-20261127-1000_v0.23.0"
    out.mkdir(parents=True)
    t0 = dt.datetime.fromisoformat(f"{night}T{start_hour:02d}:00:00")
    with open(out / "manifest.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS)
        w.writeheader()
        for i in range(n):
            w.writerow({"path": f"C:/x/IMG_{i:04d}.CR2", "timestamp": (t0 + dt.timedelta(minutes=i)).isoformat(),
                        "cls": "light", "group": group, "camera": "Canon EOS 20D", "focal_mm": "", "iso": "800",
                        "exposure_s": str(exposure), "stars": str(stars + i % 3), "fwhm_px": f"{fwhm + 0.01 * (i % 3):.3f}",
                        "elong": f"{elong:.3f}", "sky": "0.03"})
        w.writerow({"path": "C:/x/IMG_9999.CR2", "timestamp": t0.isoformat(), "cls": "reject", "group": group,
                    "camera": "Canon EOS 20D", "exposure_s": str(exposure), "stars": "10", "fwhm_px": "9",
                    "elong": "2.5", "sky": "0.2"})
    (out / "gear.json").write_text(json.dumps({"groups": {group: {"setup": setup, "focal_mm": 1250.0,
                                                                  "measured_scale_arcsec_px": scale}}}),
                                   encoding="utf-8")
    return out


def test_rows_from_a_night(tmp_path):
    out = _night_folder(tmp_path, "M42 - Orion Nebula", "2026-01-10")
    rows = history.night_rows(out, "deepskyproc", "0.23.0", "M42 - Orion Nebula", "2026-01-10", SITE,
                              tmp_path / "_processed")
    assert len(rows) == 1
    r = rows[0]
    assert r["setup"] == "Mak / 20D" and r["frames"] == 20 and r["group"] == "1250mm_ISO800_30s"
    assert r["fwhm_px"] == pytest.approx(3.01, abs=0.01)          # the reject is left out
    assert r["fwhm_arcsec"] == pytest.approx(3.01 * 1.2, abs=0.02)
    assert r["elongation"] == pytest.approx(1.12)
    assert r["run"].startswith("M42 - Orion Nebula\\2026-01-10_processed")
    # M 42 from 51.5 N on a January evening: up in the south-east, tens of degrees high
    assert 10 < r["altitude_deg"] < 45
    assert 0 <= r["moon_illumination"] <= 1 and math.isfinite(r["moon_separation_deg"])


def test_no_site_leaves_the_sky_blank(tmp_path):
    out = _night_folder(tmp_path, "M42", "2026-01-10")
    r = history.night_rows(out, "deepskyproc", "0.23.0", "M42", "2026-01-10", None)[0]
    assert "altitude_deg" not in r and "moon_illumination" not in r


def test_few_lights_get_no_row(tmp_path):
    out = _night_folder(tmp_path, "M42", "2026-01-10", n=2)
    assert history.night_rows(out, "deepskyproc", "0.23.0", "M42", "2026-01-10", None) == []


def test_csv_round_trip_and_rerun_replaces(tmp_path):
    cp = history.path(tmp_path / "_processed")
    a = _night_folder(tmp_path, "M42", "2026-01-10", fwhm=3.0)
    history.upsert(cp, history.night_rows(a, "deepskyproc", "0.23.0", "M42", "2026-01-10", None))
    b = _night_folder(tmp_path, "M42", "2026-01-12", fwhm=3.1)
    history.upsert(cp, history.night_rows(b, "deepskyproc", "0.23.0", "M42", "2026-01-12", None))
    assert len(history.read(cp)) == 2
    # a re-run of the first night replaces its row, nothing else
    c = tmp_path / "rerun"
    c.mkdir()
    for name in ("manifest.csv", "gear.json"):
        (c / name).write_bytes((a / name).read_bytes())
    history.upsert(cp, history.night_rows(c, "deepskyproc", "0.24.0", "M42", "2026-01-10", None))
    rows = history.read(cp)
    assert len(rows) == 2 and {r["version"] for r in rows if r["night"] == "2026-01-10"} == {"0.24.0"}
    assert isinstance(rows[0]["fwhm_px"], float) and rows[0]["night"] <= rows[1]["night"]
    # columns this version doesn't know are kept
    with open(cp, newline="", encoding="utf-8") as fh:
        raw = list(csv.DictReader(fh))
    for r in raw:
        r["future_column"] = "x"
    history.write(cp, raw)
    history.upsert(cp, history.night_rows(b, "deepskyproc", "0.23.0", "M42", "2026-01-12", None))
    assert any(r.get("future_column") == "x" for r in history.read(cp))


def _row(night, fwhm, elong=1.12, stars=400, setup="S", alt=50.0, arcsec=True, exposure=30.0):
    return {"night": night, "start": night + "T21:00:00", "tool": "deepskyproc", "target": "M42", "group": "g",
            "setup": setup, "fwhm_px": fwhm, "fwhm_arcsec": fwhm * 1.2 if arcsec else float("nan"),
            "elongation": elong, "stars": stars, "altitude_deg": alt, "exposure_s": exposure}


def test_steady_setup():
    rows = [_row(f"2026-10-{d:02d}", 3.0 + 0.05 * (d % 2)) for d in (1, 5, 9, 13, 17)]
    f = history.drift(rows, "S")
    assert [x["kind"] for x in f] == ["steady"] and f[0]["level"] == "info"


def test_star_size_drift_flagged():
    rows = [_row(f"2026-10-{d:02d}", 3.0) for d in (1, 5, 9, 13)] + [_row("2026-11-20", 3.9), _row("2026-11-22", 3.8)]
    f = {x["kind"]: x for x in history.drift(rows, "S")}
    assert f["star_size"]["level"] == "warning"
    assert "since October 2026" in f["star_size"]["message"] and "focus, collimation and spacing" in f["star_size"]["message"]
    assert f["star_size"]["ratio"] == pytest.approx(3.85 / 3.0, abs=0.01) and f["star_size"]["metric"] == "fwhm_arcsec"
    assert '"' in f["star_size"]["message"]


def test_lower_targets_noted_and_pixels_without_scale():
    rows = ([_row(f"2026-10-{d:02d}", 3.0, alt=60, arcsec=False) for d in (1, 5, 9)]
            + [_row("2026-11-20", 4.0, alt=30, arcsec=False), _row("2026-11-21", 4.0, alt=28, arcsec=False)])
    f = {x["kind"]: x for x in history.drift(rows, "S")}
    assert f["star_size"]["metric"] == "fwhm_px" and " px" in f["star_size"]["message"]
    assert "targets were lower than before" in f["star_size"]["message"]


def test_elongation_and_fewer_stars():
    rows = [_row(f"2026-10-{d:02d}", 3.0) for d in (1, 5, 9)] + [_row("2026-11-20", 3.1, elong=1.45, stars=150),
                                                               _row("2026-11-21", 3.0, elong=1.5, stars=160)]
    kinds = {x["kind"]: x for x in history.drift(rows, "S")}
    assert kinds["elongation"]["level"] == "warning" and "tilt and collimation" in kinds["elongation"]["message"]
    assert kinds["stars"]["level"] == "info" and "star_size" not in kinds


def test_other_exposures_are_not_compared_for_star_count():
    rows = [_row(f"2026-10-{d:02d}", 3.0, stars=800, exposure=120) for d in (1, 5, 9)] + \
           [_row("2026-11-20", 3.0, stars=150, exposure=10), _row("2026-11-21", 3.0, stars=160, exposure=10)]
    assert "stars" not in {x["kind"] for x in history.drift(rows, "S")}


def test_a_nights_groups_count_once():
    """Two exposures on one night are one night: the newest two nights are not one night's groups."""
    rows = [_row(f"2026-10-{d:02d}", 3.0) for d in (1, 5)]
    rows += [dict(_row("2026-11-20", 4.0), group="g2", frames=10.0), dict(_row("2026-11-20", 4.0), frames=30.0)]
    assert history.drift(rows, "S") == []                 # 4 rows, but 3 nights
    rows.append(_row("2026-11-21", 3.0))
    ns = history.nights(rows)
    assert len(ns) == 4 and ns[2]["groups"] == 2 and ns[2]["frames"] == 40
    f = history.drift(rows, "S")
    assert f and f[0]["size_recent"] == pytest.approx(1.2 * 3.5)       # the median of 4.0 and 3.0, in "


def test_too_few_sessions_and_setups_kept_apart():
    assert history.drift([_row("2026-10-01", 3), _row("2026-10-02", 3), _row("2026-10-03", 5)], "S") == []
    rows = [_row(f"2026-10-{d:02d}", 3.0, setup="A") for d in (1, 2, 3, 4)] + \
           [_row(f"2026-10-{d:02d}", 6.0, setup="B") for d in (5, 6)]
    s = history.summary(rows)
    assert set(s) == {"A", "B"} and s["B"]["findings"] == [] and s["A"]["findings"][0]["kind"] == "steady"
    assert history.setup_of({"camera": "Canon EOS 20D", "focal_mm": 200.0}) == "Canon EOS 20D at 200 mm (no setup)"


def test_night_writes_and_flags(tmp_path):
    proc = tmp_path / "_processed"
    for d, fw in (("2026-10-01", 3.0), ("2026-10-08", 3.05), ("2026-10-15", 2.95), ("2026-11-20", 3.9)):
        history.night(_night_folder(tmp_path, "M42", d, fwhm=fw), "deepskyproc", "0.23.0", proc, None, "", "M42", d,
                      site=None)

    class Rep:
        def __init__(self):
            self.lines, self.warnings = [], []

        def info(self, t):
            self.lines.append(t)

        def warning(self, t, items=None):
            self.warnings.append(t)
    rep = Rep()
    out = _night_folder(tmp_path, "M42", "2026-11-22", fwhm=3.8)
    h = history.night(out, "deepskyproc", "0.23.0", proc, rep, "M42 2026-11-22", "M42", "2026-11-22", site=None)
    assert len(history.read(history.path(proc))) == 5
    assert (out / "optics_history.json").is_file() and (out / "optics_history.md").is_file()
    j = json.loads((out / "optics_history.json").read_text(encoding="utf-8"))
    assert j["findings"][0]["kind"] == "star_size" and j["rows"][0]["night"] == "2026-11-22"
    assert h["outputs"]["optics_history_csv"].endswith("optics_history.csv")
    assert rep.warnings and "star size up" in rep.warnings[0] and "5 nights" in rep.lines[0]


def test_night_never_fails(tmp_path):
    assert history.night(tmp_path / "missing", "deepskyproc", "0.23.0", tmp_path, None) == {}


def test_loads_standalone_with_the_standard_library(tmp_path):
    """AstroProc loads history.py straight from the file: its top level must need nothing else."""
    import importlib.util
    import sys
    spec = importlib.util.spec_from_file_location("history_standalone", history.__file__)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.drift is not None and "history_standalone" not in sys.modules
    rows = [_row(f"2026-10-{d:02d}", 3.0) for d in (1, 5, 9, 13)]
    history.write(tmp_path / "h.csv", rows)
    assert mod.summary(mod.read(tmp_path / "h.csv"))["S"]["findings"][0]["kind"] == "steady"
