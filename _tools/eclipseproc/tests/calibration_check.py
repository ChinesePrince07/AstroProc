"""Calibration stage check with a known ground truth, plus the run/review flow.

Synthetic Bayer mosaics (small, for speed):
  bias  = 2048 + per-channel offset + fixed pattern (sigma 3) + read noise (sigma 4)
  dark  = bias + dark current * t   (0.4 ADU/s, 60 hot pixels at 300 ADU/s)
  flat  = bias + 3000 * F           F = per-channel gain x soft image circle (the second
                                    green's gain 2 % above the first's)
  light = dark(t) + F * scene
Some frames carry cosmic-ray hits, which sigma clipping must reject.

Run from the repository root:  python tests/calibration_check.py
"""
from __future__ import annotations

import csv
import io
import json
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _testenv  # noqa: E402,F401  (no shared gear file)
import _spawn  # noqa: E402  (stand-in readers in every worker)
from eclipseproc import frames as F  # noqa: E402
from eclipseproc.calibrate import Calibrator, run_calibrate  # noqa: E402
from eclipseproc.config import load_config  # noqa: E402

H, W = 240, 360
CFA = [[0, 1], [3, 2]]                       # RGGB
rng0 = np.random.default_rng(1)
yy, xx = np.mgrid[0:H, 0:W]
chan = np.zeros((H, W), int)
for dy in (0, 1):
    for dx in (0, 1):
        chan[dy::2, dx::2] = CFA[dy][dx]
BIAS = (2048 + np.array([0.0, 3.0, -2.0, 3.0])[chan] + rng0.normal(0, 3, (H, W))).astype(np.float32)
DARK_RATE = np.full((H, W), 0.4, np.float32)
hot = (rng0.integers(0, H, 60), rng0.integers(0, W, 60))
DARK_RATE[hot] = 300.0
r = np.hypot(xx - W / 2, yy - H / 2)
CIRCLE = np.clip((0.45 * W - r) / (0.08 * W), 0, 1) ** 2      # soft image circle, dark corners
GAIN = np.array([0.8, 1.0, 0.6, 1.02])[chan]     # the second green 2 % above the first
FLAT_TRUE = (GAIN * CIRCLE * (1 - 0.1 * (r / (0.45 * W)) ** 2)).astype(np.float32)

FRAMES: dict[str, tuple] = {}                # name -> (kind, iso, t, seed)


def make(kind, iso, t, seed):
    rng = np.random.default_rng(seed)
    img = BIAS + rng.normal(0, 4, (H, W))
    if kind in ("dark", "light"):
        img = img + DARK_RATE * t
    if kind == "flat":
        img = img + 3000 * FLAT_TRUE + rng.normal(0, np.sqrt(3000 * FLAT_TRUE + 1))
    if kind == "light":
        img = img + 500 * FLAT_TRUE
    if seed % 5 == 0:                         # cosmic rays in every 5th frame
        img[rng.integers(0, H, 20), rng.integers(0, W, 20)] += 4000
    return img.astype(np.float32)


def fake_read_mosaic(path):
    kind, iso, t, seed = FRAMES[Path(path).name]
    return make(kind, iso, t, seed), {"black": [2048.0] * 4, "white": 16383.0, "cfa": CFA, "shape": (H, W)}


def write_manifest(path: Path, rows):
    keys = ["path", "cls", "auto_class", "iso", "exposure_s", "timestamp"]
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=keys)
        w.writeheader()
        for row in rows:
            w.writerow({k: row.get(k, "") for k in keys})


def check_masters(tmp: Path) -> None:
    rows, seed = [], 0
    def add(kind, cls, n, iso, t):
        nonlocal seed
        for _ in range(n):
            seed += 1
            name = f"{kind}_{seed:04d}.CR2"
            FRAMES[name] = (kind, iso, t, seed)
            rows.append({"path": str(tmp / name), "cls": cls, "iso": iso, "exposure_s": t})
    add("bias", "bias", 30, 100, 1 / 4000)
    add("dark", "dark", 20, 100, 0.1)
    add("dark", "dark", 20, 100, 1.0)
    add("flat", "flat", 20, 100, 1 / 640)
    add("light", "totality", 3, 100, 1.0)      # matched dark
    add("light", "totality", 3, 100, 0.5)      # scaled dark
    add("light", "totality", 3, 800, 1.0)      # no bias/dark at ISO 800
    write_manifest(tmp / "manifest.csv", rows)
    _spawn.share((sys.modules[__name__], "FRAMES"))

    settings = load_config(overrides={"calibrate": {"workers": 2}})
    s = run_calibrate(tmp / "manifest.csv", tmp, settings,
                      reporter=__import__("astrocore.events", fromlist=["Reporter"]).Reporter("t", stream_human=io.StringIO()))
    cal = tmp / "calibration"
    idx = json.loads((cal / "calibration.json").read_text())
    names = sorted(m["file"] for m in idx["masters"])
    print("masters:", names)
    assert s["by_kind"] == {"bias": 1, "dark": 2, "flat": 1}, s["by_kind"]
    # the calibration check: this flat has no dust, and its soft image circle isn't taken for any
    kinds = [f["kind"] for f in s["calibration_check"]]
    print("calibration check:", [f["message"] for f in s["calibration_check"]])
    assert kinds == ["flat_clean"], kinds

    bias = np.load(cal / "bias_ISO100.npy")
    err_b = float(np.sqrt(np.mean((bias - BIAS) ** 2)))
    print(f"bias rms error {err_b:.2f} ADU (read noise 4/sqrt(30) = {4 / np.sqrt(30):.2f})")
    assert err_b < 1.2

    dark1 = np.load(cal / "dark_ISO100_1s.npy") - bias
    err_d = float(np.sqrt(np.mean((dark1 - DARK_RATE * 1.0) ** 2)))
    print(f"1 s dark current rms error {err_d:.2f} ADU; hot pixels recovered "
          f"{np.mean(np.abs(dark1[hot] - 300) < 5) * 100:.0f}%")
    assert err_d < 1.5

    mask = np.load(cal / "flat_ISO100_mask.npy").astype(bool)
    inside = CIRCLE > 0.5
    print(f"flat usable area {mask.mean() * 100:.0f}% (true circle with >50% light: {inside.mean() * 100:.0f}%)")
    print("hot pixels found:", next(m.get("hot_pixels") for m in idx["masters"] if m["file"] == "dark_ISO100_1s.npy"))

    calib = Calibrator(cal)
    for t, iso, expect in ((1.0, 100, "matched dark"), (0.5, 100, "scaled"), (1.0, 800, "camera black level")):
        img, meta = fake_read_mosaic(next(n for n, v in FRAMES.items() if v[0] == "light" and v[2] == t and v[1] == iso))
        out, m, plan = calib.apply(img, iso, t, meta)
        assert expect in plan["dark"], plan["dark"]
        sel = m & inside & (DARK_RATE < 1)
        cvs = []
        for c in range(4):
            v = out[sel & (chan == c)]
            cvs.append(v.std() / v.mean())
        # hot pixels inside the image circle should now match their neighbours
        hm = np.zeros((H, W), bool); hm[hot] = True; hm &= m & inside
        ref = np.array([np.median(out[sel & (chan == c)]) for c in range(4)])
        hot_resid = float(np.median(np.abs(out[hm] - ref[chan[hm]]))) if iso == 100 else float("nan")
        greens = float(np.median(out[sel & (chan == 3)]) / np.median(out[sel & (chan == 1)]))
        print(f"light {t:g}s ISO{iso}: {plan['dark']}; flatness (CV per channel) "
              f"{', '.join(f'{c * 100:.1f}%' for c in cvs)}; hot pixel residual {hot_resid:.0f} ADU; "
              f"second green over first {greens:.4f}")
        assert max(cvs) < 0.03, cvs                # vignetting removed: field is flat
        # one scale for both greens: the sensor's 2 % difference between them is divided out
        # (with a scale for each it stayed: 1.02)
        assert abs(greens - 1) < 0.004, greens
        if iso == 100:
            assert hot_resid < 60, hot_resid       # hot pixels mostly removed (300 ADU/s before)


def small_mosaic(path):
    """check_run_flow's frames: the synthetic session's names, small calibration-test pixels."""
    import synthetic_check as S
    gen = S.SESSION[Path(path).name][0]
    kind = {"flat": "flat", "dark": "dark", "bias": "bias"}.get(gen[0], "light")
    return make(kind, 100, 1 / 30, _spawn.seed_of(Path(path).name, 1000) + 1), \
        {"black": [2048.0] * 4, "white": 16383.0, "cfa": CFA, "shape": (H, W)}


def flow_frames(session: dict, every: dict | None = None) -> list[str]:
    """The run flow's frames: some of each kind from the synthetic session (the flow checks pausing,
    resuming, run folders, list and --only, which don't need all 87 frames; a fifth of them keeps
    the check quick). Every kind stays, so the inventory and calibration have their usual work."""
    every = every or {"partial": 10, "totality": 11, "flat": 3, "dark": 3, "bias": 3}
    seen: dict[str, int] = {}
    out = []
    for name, (gen, _exif) in session.items():
        k = gen[0]
        i = seen.get(k, 0)
        seen[k] = i + 1
        if i % every.get(k, 1) == 0:
            out.append(name)
    return out


def check_run_flow(tmp: Path) -> None:
    """run --review pauses after the inventory; --from calibrate resumes."""
    import synthetic_check as S
    from eclipseproc import cli

    F.read_exif = S.fake_exif
    F.load_superpixel = S.fake_load

    F.read_mosaic = small_mosaic
    _spawn.share((S, "SESSION"))
    lib = tmp / "Astrophotography"                     # a photo library like the real one
    src = lib / "Total Eclipse 2024-04-08"
    src.mkdir(parents=True)
    for name in flow_frames(S.SESSION):
        (src / name).write_bytes(b"")
    (lib / "Jupiter" / "2026-01-10").mkdir(parents=True)
    lunar = lib / "Lunar Eclipse 2025"                  # must be ignored (session_exclude)
    lunar.mkdir()
    for i in range(12):
        (lunar / f"L_{i:03d}.CR2").write_bytes(b"")
    from eclipseproc.sessions import date_from_name
    assert date_from_name("15JAN26 Moon") == "2026-01-15"
    assert date_from_name("Eclipse 2017-08-21") == "2017-08-21"

    def run(argv):
        buf = io.StringIO()
        old = sys.stdout
        sys.stdout = buf
        try:
            code = cli.main(argv)
        finally:
            sys.stdout = old
        events = [json.loads(l) for l in buf.getvalue().splitlines() if l.strip()]
        return code, events

    code, ev = run(["run", "--root", str(lib), "--review", "--json", "--workers", "2"])
    kinds = [e["event"] for e in ev]
    print("first run exit", code, "events:", sorted(set(kinds)))
    assert code == 3 and "review_needed" in kinds and ev[-1]["status"] == "paused"
    msg = next(e for e in ev if e["event"] == "review_needed")["message"]
    assert msg.rstrip().endswith("--from calibrate"), msg          # a GUI's Continue reads --from from it
    print("resume command:", msg[msg.index("eclipseproc run"):])
    rs = next(e for e in ev if e["event"] == "run_start")
    print("sessions found:", [x["name"] for x in rs["sessions"]])
    assert [x["name"] for x in rs["sessions"]] == ["Total Eclipse 2024-04-08"]
    from eclipseproc import __version__
    base = lib / "_processed" / "Solar Eclipse" / "2024-04-08"
    stamped = lambda: sorted(p for p in base.parent.iterdir() if p.name.startswith("2024-04-08_processed-"))  # noqa: E731
    # every run gets its own folder stamped with the date and version, the first one too
    assert not base.exists() and len(stamped()) == 1 and stamped()[0].name.endswith(f"_v{__version__}"), stamped()
    out = stamped()[0]
    ss = next(e for e in ev if e["event"] == "session_start")
    assert ss["out"] == str(out), ss
    assert (out / "manifest.csv").exists() and (out / "session.json").exists()
    assert not (src / "_processed").exists()             # nothing written into the source

    code, ev = run(["calibrate", "--root", str(lib), "--json", "--workers", "2"])   # resume one stage
    print("resume exit", code, "last event:", ev[-1]["event"], ev[-1]["status"])
    assert code == 0 and ev[-1]["status"] == "ok"
    assert (out / "calibration" / "calibration.json").exists() and len(stamped()) == 1   # same folder
    # pointing --root at the eclipse folder itself gives the same output folder
    code, ev = run(["calibrate", "--root", str(src), "--json", "--workers", "2"])
    rs = next(e for e in ev if e["event"] == "run_start")
    assert code == 0 and rs["sessions"][0]["out"] == str(base), rs["sessions"]
    print("output folder:", out.relative_to(tmp))

    # --- archival: that re-run must not have touched the first results
    from eclipseproc.sessions import resolve_calibration
    reruns = [p for p in stamped() if p != out]
    print("re-run folders:", [p.name for p in reruns])
    assert len(reruns) == 1 and reruns[0].name.endswith(f"_v{__version__}"), reruns
    new = reruns[0]
    ss = next(e for e in ev if e["event"] == "session_start")
    assert ss.get("out", str(new)) == str(new), ss
    assert (new / "calibration" / "calibration.json").exists() and (new / "manifest.csv").exists()
    info = json.loads((new / "session.json").read_text())
    assert info["reused"].get("inventory") == str(out), info
    assert resolve_calibration(new) == new / "calibration"
    # a later stage in a fresh folder borrows the newest calibration by reference
    from eclipseproc.sessions import reuse_earlier_stages, plan_run_folder
    folder, source = plan_run_folder(base, ["calibrate"], __version__)
    assert folder != new and source == new, (folder, source)   # same minute: "-2" suffix
    reused = reuse_earlier_stages(folder, source, ["hdr"], ["inventory", "calibrate", "hdr"])
    (folder / "session.json").write_text(json.dumps({"reused": reused}))
    assert resolve_calibration(folder) == new / "calibration", resolve_calibration(folder)
    # --overwrite writes into the newest folder again
    folder2, _ = plan_run_folder(base, ["calibrate"], __version__, overwrite=True)
    assert folder2 == folder, folder2
    # --out names the folder: the first run writes there, unstamped
    named = tmp / "named_out"
    assert plan_run_folder(named, ["inventory"], __version__, stamp_first=False) == (named, None)
    print("archival run folders ok:", folder.name)

    # --- choosing what to process: list and --only (AstroProc's Choose... dialog)
    code, ev = run(["list", "--root", str(lib), "--json"])
    its = {i["id"]: i for e in ev if e["event"] == "items" for i in e["items"]}
    assert code == 0 and "Solar Eclipse" in its and "Solar Eclipse/2024-04-08" in its, its
    assert its["Solar Eclipse/2024-04-08"]["parent"] == "Solar Eclipse"
    assert (its["Solar Eclipse/2024-04-08"]["done"] or "").startswith("2024-04-08_processed-"), its
    code, ev = run(["inventory", "--root", str(lib), "--json", "--only", "Solar Eclipse/2024-04-08"])
    picked = next(e for e in ev if e["event"] == "run_start")["sessions"]
    assert code == 0 and len(picked) == 1 and picked[0]["date"] == "2024-04-08", (code, picked)
    code, ev = run(["inventory", "--root", str(lib), "--json", "--only", "Solar Eclipse/1999-08-11"])
    assert code == 2 and any("no eclipse called 'Solar Eclipse/1999-08-11'" in e.get("message", "") for e in ev), ev
    print("list and --only ok:", sorted(its))


def main() -> int:
    F.read_mosaic = fake_read_mosaic
    with tempfile.TemporaryDirectory() as td:
        check_masters(Path(td))
    with tempfile.TemporaryDirectory() as td:
        check_run_flow(Path(td))
    print("calibration check passed")
    return 0


if __name__ == "__main__":
    _spawn.start_method()
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    raise SystemExit(main())
