"""eclipse_type(): strong evidence in the frames beats the observing site.

A total eclipse run whose settings' site was a partial-only spot while 103 frames showed the corona:
the site used to override them, every totality frame became 'partial' and the totality stage
was skipped. Now:

* 103 corona frames + a partial-only site -> total, with a warning naming the mismatch
  ("but at the observing site") and saying the site is probably wrong;
* 2 stray corona-looking frames + a partial-only site -> still partial (a misread, the site wins);
* total-path site + corona frames -> total, no warning;
* general.eclipse_type set by hand always wins.

Run from the eclipseproc folder:  python tests/eclipse_type_check.py
"""
from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _testenv  # noqa: E402,F401
from eclipseproc.frames import Frame  # noqa: E402
from eclipseproc.inventory import InventoryConfig, MIN_RING_FRAMES, eclipse_type  # noqa: E402

HOME = (25.7617, -80.1918, 0.0)       # Miami: partial only on 2024-04-08
TOTAL = (32.7767, -96.7970, 0.0)      # Dallas: inside the path of totality
T0 = dt.datetime(2024, 4, 8, 19, 0, 0)


def frames(n_ring: int) -> list[Frame]:
    out = []
    for i in range(60):
        f = Frame(path=f"p{i}.cr2", timestamp=(T0 + dt.timedelta(minutes=i)).isoformat())
        f.auto_class = "partial"
        out.append(f)
    for i in range(n_ring):
        f = Frame(path=f"t{i}.cr2", timestamp=(T0 + dt.timedelta(minutes=70, seconds=i)).isoformat())
        f.auto_class = "totality"
        out.append(f)
    return out


def run(n_ring: int, site, setting="auto"):
    notes: list[str] = []
    cfg = InventoryConfig(source=Path("."), out=Path("."), site=site, eclipse_type=setting)
    return eclipse_type(frames(n_ring), cfg, notes), notes


def main() -> None:
    t, notes = run(103, HOME)
    assert t == "total", (t, notes)
    assert any("but at the observing site" in n and "probably not where" in n for n in notes), notes

    t, notes = run(2, HOME)
    assert t == "partial", (t, notes)
    assert 2 < MIN_RING_FRAMES

    t, notes = run(103, TOTAL)
    assert t == "total" and not any("but at the observing site" in n for n in notes), (t, notes)

    t, notes = run(103, HOME, "partial")
    assert t == "partial", (t, notes)
    print("eclipse type check passed")


main()
