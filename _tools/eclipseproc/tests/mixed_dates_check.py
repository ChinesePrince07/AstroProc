"""Frames from another day in an eclipse's folder: set aside, and the darks still darks.

A synthetic annular eclipse (2023-10-14, Albuquerque, eclipse_sim.py) with its flats, darks and bias
shot after it, at the partial frames' exposure, inventoried as it is and with Sun frames from other
days added to the same folder:

  A. the eclipse alone (calibration in darks\\, flats\\, bias\\)           the reference counts
  B. + 12 Sun frames 6 days later, in the eclipse's folder             set aside as "other", with a
                                                                        note and a warning; every
                                                                        other count as in A
  C. + 12 more 20 days before                                          24 set aside
  D. as B, but the calibration frames loose in the eclipse's folder    the darks still darks (before
     (no folder names to go by)                                         0.16.6 they became partial
                                                                        frames: the eclipse seemed to
                                                                        last until the week-later
                                                                        frames)
  E. as D without the week-later frames                                the same counts as A

Also `inventory.set_aside_other_days` on its own: a lunar eclipse night with a full Moon a month
before (the eclipse kept), two outings neither at an eclipse (the bigger kept), the corona's outing
kept over a bigger one, and a single outing (nothing set aside).

Run from the repository root:  python tests/mixed_dates_check.py
"""
from __future__ import annotations

import contextlib
import datetime as dt
import io
import json
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _testenv  # noqa: E402,F401  (no shared gear file)
import _spawn  # noqa: E402  (stand-in readers in every worker)
from eclipse_sim import Sim  # noqa: E402
from eclipseproc import cli  # noqa: E402
from eclipseproc.frames import Frame  # noqa: E402
from eclipseproc.inventory import set_aside_other_days  # noqa: E402

ALBQ = (35.09168, -106.65566, 1520.0)
SITE = ["--set", f"general.site_lat={ALBQ[0]}", "--set", f"general.site_lon={ALBQ[1]}",
        "--set", f"general.site_height_m={ALBQ[2]}"]


def inventory(folder: Path) -> tuple[dict, list[dict]]:
    """Inventory one eclipse folder; its summary and manifest rows."""
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = cli.main(["inventory", "--root", str(folder.parent), "--session", str(folder), "--json",
                         "--workers", "2"] + SITE)
    ev = [json.loads(x) for x in buf.getvalue().splitlines() if x.strip()]
    assert code == 0, [e for e in ev if e["event"] == "error"]
    out = Path(next(e for e in ev if e["event"] == "session_start")["out"])
    import csv
    with open(out / "manifest.csv", newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    return json.loads((out / "summary.json").read_text()), rows


def place(names, folder: Path, sim: Sim, loose: bool) -> None:
    """Empty files named like the sim's frames (pixels come from the sim): calibration frames in
    darks\\, flats\\, bias\\, or loose in the folder."""
    for name in names:
        kind = sim.files[name]["kind"]
        sub = "" if loose else {"flat": "flats", "dark": "darks", "bias": "bias"}.get(kind, "")
        (folder / sub).mkdir(parents=True, exist_ok=True)
        (folder / sub / name).write_bytes(b"")


def check_folders(td: Path) -> None:
    sim = Sim(dt.date(2023, 10, 14), *ALBQ, utc_offset_h=-6.0)
    shoot = td / "shoot"
    sim.shoot(shoot, burst_every_s=900, contact_span_s=6.0, centre_every_s=40.0)
    eclipse = list(sim.files)
    later = [sim.add(shoot, "light", sim.lc["max"] + dt.timedelta(days=6, seconds=30 * i), 1 / 1000)
             for i in range(12)]
    before = [sim.add(shoot, "light", sim.lc["max"] - dt.timedelta(days=20, seconds=-30 * i), 1 / 1000)
              for i in range(12)]
    shutil.rmtree(shoot)
    sim.install()
    n_dark = sum(sim.files[n]["kind"] == "dark" for n in eclipse)
    lib = td / "Astrophotography"
    cases = {"A": (eclipse, False), "B": (eclipse + later, False), "C": (eclipse + later + before, False),
             "D": (eclipse + later, True), "E": (eclipse, True)}
    got = {}
    for k, (names, loose) in cases.items():
        folder = lib / f"Annular Eclipse 2023-10-14 {k}"
        place(names, folder, sim, loose)
        got[k] = inventory(folder)
        print(f"{k}: {got[k][0]['counts']}")
    ref = got["A"][0]["counts"]
    assert ref.get("dark") == n_dark and "other" not in ref, ref
    for k, n_other in (("B", 12), ("C", 24), ("D", 12), ("E", 0)):
        summ, rows = got[k]
        c = dict(summ["counts"])
        assert c.pop("other", 0) == n_other, (k, summ["counts"])
        assert c == ref, (k, c, ref)
        assert summ["eclipse_type"] == "annular", (k, summ["eclipse_type"])
        if n_other:
            assert any("other outing" in w for w in summ["warnings"]), (k, summ["warnings"])
            other = [r for r in rows if r["cls"] == "other"]
            assert all("set aside" in r["notes"] and "days" in r["notes"] for r in other), other[:2]
            assert {Path(r["path"]).name for r in other} == set(later + (before if k == "C" else [])), k
    print(f"other days set aside (12, 24), the {n_dark} darks still darks with or without darks\\ folders")


def frame(t: dt.datetime, cls: str) -> Frame:
    f = Frame(path=f"{cls}_{t:%Y%m%d_%H%M%S}.CR2", timestamp=t.isoformat())
    f.auto_class = cls
    return f


def check_outings() -> None:
    def run(frames):
        notes: list[str] = []
        n = set_aside_other_days(frames, notes)
        return n, {f.auto_class for f in frames if f.timestamp.startswith(frames[-1].timestamp[:7])}, notes

    t = dt.datetime(2022, 5, 15, 22, 0)                     # the lunar eclipse of 2022-05-16 (EDT camera)
    full = [frame(dt.datetime(2022, 4, 16, 23, 0) + dt.timedelta(minutes=10 * i), "lunar") for i in range(30)]
    night = [frame(t + dt.timedelta(minutes=5 * i), "lunar") for i in range(20)]
    frames = full + night
    n, _, notes = run(frames)
    assert n == 30 and all(f.auto_class == "other" for f in full) and all(f.auto_class == "lunar" for f in night), notes
    print("lunar: the full Moon a month before set aside, the eclipse kept although it has fewer frames")

    a = [frame(dt.datetime(2025, 6, 1, 12, 0) + dt.timedelta(minutes=i), "partial") for i in range(10)]
    b = [frame(dt.datetime(2025, 6, 9, 12, 0) + dt.timedelta(minutes=i), "partial") for i in range(25)]
    n, _, _ = run(a + b)
    assert n == 10 and all(f.auto_class == "other" for f in a), [f.auto_class for f in a]
    ecl = [frame(dt.datetime(2024, 4, 8, 14, 0) + dt.timedelta(minutes=i), "partial") for i in range(8)]
    ecl[4].auto_class = "totality"
    big = [frame(dt.datetime(2024, 4, 9, 14, 0) + dt.timedelta(minutes=i), "partial") for i in range(40)]
    n, _, _ = run(ecl + big)                              # both within a day of an eclipse: the corona wins
    assert n == 40 and ecl[4].auto_class == "totality", n
    one = [frame(dt.datetime(2024, 4, 8, 14, 0) + dt.timedelta(minutes=20 * i), "partial") for i in range(12)]
    assert run(one)[0] == 0
    print("no eclipse in either: the bigger outing kept; the corona's outing kept over a bigger one; "
          "one outing: nothing set aside")


def main() -> None:
    check_outings()
    with tempfile.TemporaryDirectory() as td:
        check_folders(Path(td))
    print("mixed dates check passed")


if __name__ == "__main__":
    _spawn.start_method()
    main()
