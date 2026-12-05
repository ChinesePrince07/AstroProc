"""Which partial-phase frames the composite stacks into each phase (composite._target_groups).

A photographer who shoots a short burst every few minutes, or a single frame, leaves most of the
composite's phase times with no frame within stack_window_s. Each phase then takes the nearest few
frames within twice that window of the nearest one (its burst, or that frame alone): never frames
minutes apart, whose Moons are in different places (stacked,
the crescent smears and the Moon's edge isn't found), and never the same burst twice.

Run from the repository root:  python tests/phase_groups_check.py
"""
from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import eclipseproc  # noqa: E402,F401  (finds astrocore)
from eclipseproc.composite import _target_groups  # noqa: E402
from eclipseproc.config import load_config  # noqa: E402


class Rep:
    def info(self, *_a, **_k):
        pass


def rows_at(times: list[dt.datetime]) -> list[dict]:
    return [{"path": f"IMG_{i:04d}.CR2", "_cam": t, "peak_snr": "500"} for i, t in enumerate(times)]


def spread_s(group: list[dict]) -> float:
    ts = [r["_cam"] for r in group]
    return (max(ts) - min(ts)).total_seconds() if ts else 0.0


def main() -> int:
    cs = load_config()["composite"]
    t0 = dt.datetime(2026, 8, 12, 16, 50)
    c2, c3 = t0 + dt.timedelta(minutes=60), t0 + dt.timedelta(minutes=62)
    seg_before, seg_after = (t0, c2), (c3, c3 + dt.timedelta(minutes=60))
    cases = {
        "a burst of two every 10 minutes": [t0 + dt.timedelta(minutes=10 * k, seconds=s)
                                            for k in range(13) if k != 6 for s in (0, 4)],
        "a single frame every 8 minutes": [t0 + dt.timedelta(minutes=8 * k) for k in range(16) if not 7 <= k <= 8],
        "a frame every 20 s": [t0 + dt.timedelta(seconds=20 * k) for k in range(366) if not 179 <= k <= 186],
    }
    # a frame every 20 s: as before the fix, at least two frames in every phase (the three nearest
    # when the window holds one)
    win = float(cs["stack_window_s"])
    for name, times in cases.items():
        partial = rows_at(sorted(times))
        groups, _n, _nb = _target_groups(cs, "total", partial, Rep(), seg_after, seg_before)
        used = [g for g in groups if g]
        worst = max(spread_s(g) for g in used)
        sets = [frozenset(r["path"] for r in g) for g in used]
        print(f"{name}: {len(used)} phases, frames per phase {sorted({len(g) for g in used})}, "
              f"widest {worst:.0f} s")
        assert worst <= 2 * win, f"{name}: a phase stacks frames {worst:.0f} s apart (window {win:.0f} s)"
        assert len(sets) == len(set(sets)), f"{name}: the same frames make two phases"
        assert len(used) >= 6, f"{name}: only {len(used)} phases"
        if "20 s" in name:
            assert min(len(g) for g in used) >= 2, f"{name}: a phase of one frame"
    print("phase groups check passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
