"""Combined results (combine.py, stack.Pool): a night's captures of one planet stacked together.
`python -m pytest tests/test_combine.py` (or `python tests/test_combine.py` without pytest)."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from planetproc import combine, combine_scales, config, stack  # noqa: E402
from astrocore.lucky import sources  # noqa: E402
from astrocore.lucky.disctool import release  # noqa: E402

TOOL_DIR = Path(__file__).resolve().parents[1]
rng = np.random.default_rng(11)
SETTINGS = """[ZWO ASI224MC]
FrameType=Light
Colour Space=RAW16
Gain=300
Exposure=5.0000ms
StartCapture={start}
FrameCount={n}
"""


def _frames(n, r, h=240, w=320, noise=0.03):
    import cv2
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    for _ in range(n):
        cx, cy = w / 2 + rng.normal(0, 3), h / 2 + rng.normal(0, 3)
        rr = np.hypot(xx - cx, yy - cy)
        bands = 0.75 + 0.2 * np.sin((yy - cy) / (r / 4.0))
        limb = np.sqrt(np.clip(1 - (rr / r) ** 2, 0, 1)) ** 0.4
        img = np.zeros((h, w, 3), np.float32)
        for c, b in enumerate((0.62, 0.72, 0.85)):
            img[..., c] = np.where(rr < r, b * bands * limb, 0)
        img = cv2.GaussianBlur(img, (0, 0), float(rng.uniform(0.8, 2.2)))
        img = np.clip(img + rng.normal(0, noise, img.shape), 0, 1)
        raw = np.zeros((h, w), np.float32)
        raw[0::2, 0::2], raw[0::2, 1::2] = img[0::2, 0::2, 2], img[0::2, 1::2, 1]
        raw[1::2, 0::2], raw[1::2, 1::2] = img[1::2, 0::2, 1], img[1::2, 1::2, 0]
        yield (raw * 60000).astype(np.uint16)


def _capture(folder: Path, hhmm: str, n=50, r=26, timestamps=True):
    """A SER capture of Jupiter starting at 03:hh:mm UTC on 2026-01-10 (15 frames a second)."""
    name = f"2026-01-10-{hhmm}_0_.ser"
    t0 = sources.parse_iso_utc(f"2026-01-10T{hhmm[:2]}:{hhmm[2:]}:00")
    times = t0 + np.arange(n) / 15.0 if timestamps else None
    sources.write_ser(folder / name, _frames(n, r), bayer="RGGB", instrument="ZWO ASI224MC", times=times)
    (folder / name.replace(".ser", ".CameraSettings.txt")).write_text(
        SETTINGS.format(start=f"2026-01-10T{hhmm[:2]}:{hhmm[2:]}:00.0000000Z", n=n))


def _run(*args, gear=None):
    env = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8", PLANETPROC_OFFLINE="1")
    env.setdefault("ASTRO_GEAR", str(Path(tempfile.gettempdir()) / "planetproc_no_gear.json"))
    if gear:
        env["ASTRO_GEAR"] = str(gear)
    r = subprocess.run([sys.executable, "-m", "planetproc", *map(str, args)], cwd=str(TOOL_DIR),
                       capture_output=True, text=True, encoding="utf-8", env=env, timeout=900)
    ev = [json.loads(x) for x in r.stdout.splitlines() if x.strip().startswith("{")]
    return r, ev


def test_candidates_group_by_night_camera_and_gap():
    cfg = config.load_config()

    def rec(i, start, dur=60, planet="Jupiter", cam="ZWO ASI224MC", night="2026-01-10"):
        return {"id": f"{planet}/{night}/c{i}", "planet": planet, "camera": cam, "start_utc": start,
                "duration_s": dur, "output": f"/out/{planet}/{night}/c{i}", "files": [f"c{i}.ser"]}
    recs = [rec(1, "2026-01-10T03:00:00Z"), rec(2, "2026-01-10T03:05:00Z"), rec(3, "2026-01-10T03:15:00Z"),
            rec(4, "2026-01-10T05:00:00Z"),                                      # 1h44 later: on its own
            rec(5, "2026-01-10T03:02:00Z", cam="phone"),                          # another camera
            rec(6, "2026-01-10T03:03:00Z", planet="Saturn")]
    groups = combine.candidates(recs, cfg)
    assert [[r["id"].split("/")[-1] for r in g] for g in groups] == [["c1", "c2", "c3"]], groups
    off = config.load_config(None, {"combine": {"enabled": False}})
    assert combine.candidates(recs, off) == []


def test_split_by_scale_and_exposure():
    cfg = config.load_config()

    def m(i, d, over=False, status="ok"):
        return ({"id": f"c{i}", "start_utc": f"2026-01-10T03:0{i}:00Z", "duration_s": 30, "output": f"/o/c{i}"},
                {"status": status, "_combine": {"diameter": d, "overexposed": over, "saturated": 0.0,
                                                "frames": ("RGGB", 1, 65535), "psf_sigma_native": 2.0,
                                                "lossy": False, "work": ""}})
    sets, left = combine.split([m(1, 70), m(2, 71), m(3, 140), m(4, 70.5, over=True), m(5, 70, status="failed")], cfg)
    assert [[r["id"] for r, _ in s] for s in sets] == [["c1", "c2"]], sets
    why = dict(left)
    assert "overexposed" in why["c4"] and "not processed" in why["c5"] and "image scale" in why["c3"], why
    base, rid = combine.base_folder(sets[0])
    assert base.name == "combined_0301-0302" and rid == "combined_0301-0302", (base, rid)


def test_pool_pads_and_keeps_the_bayer_phase():
    tmp = Path(tempfile.mkdtemp(prefix="planetproc_pool_"))
    try:
        sets = []
        for k, size in enumerate((40, 44)):
            n = 3
            d = tmp / f"w{k}"
            d.mkdir()
            mm = np.memmap(d / "crops.u16", dtype=np.uint16, mode="w+", shape=(n, size, size))
            pat = np.zeros((size, size), np.uint16)
            pat[0::2, 0::2], pat[0::2, 1::2], pat[1::2, 0::2], pat[1::2, 1::2] = 400, 300, 200, 100
            mm[:] = pat
            mm.flush()
            fs = stack.FrameSet(path=f"c{k}", n=n, size=size, bayer="RGGB", channels=1, max_value=65535, crops=mm,
                                x0=np.zeros(n, np.int32), y0=np.zeros(n, np.int32), ok=np.ones(n, bool),
                                quality=np.ones(n, np.float32), level=np.ones(n, np.float32) * 100,
                                saturated=np.zeros(n, np.float32), diam_frames=np.full(n, 20.0, np.float32),
                                diameter=20.0, extent=22.0, times=np.arange(n) + 100.0 * k, frame_shape=(100, 100))
            stack.save_frameset(fs, d)
            del mm
            fs.crops = None
            sets.append(stack.load_frameset(d))
        pool = stack.Pool(sets)
        assert pool.n == 6 and pool.size == 44 and list(pool.times[:3]) == [0, 1, 2]
        raw = pool.crops[1]                                   # from the 40 px capture, padded to 44
        assert raw.shape == (44, 44)
        assert raw[0, 0] == 400 and raw[0, 1] == 300 and raw[1, 0] == 200 and raw[1, 1] == 100, raw[:2, :2]
        assert raw[-1, -1] == 100 and raw[43, 0] == 200
        img = stack.prepare(pool, 1)
        assert img.shape == (44, 44, 3)
        for f in sets:
            release(f)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_run_writes_a_combined_result():
    tmp = Path(tempfile.mkdtemp(prefix="planetproc_combine_"))
    try:
        lib = tmp / "Astrophotography"
        night = lib / "Jupiter" / "2026-01-10"
        _capture(night, "0300")
        _capture(night, "0302", timestamps=False)                 # a capture without frame times (raw AVI-like)
        _capture(night, "0304")
        _capture(night, "0306", r=40)                             # through a Barlow: kept apart
        work = tmp / "work"                                       # not the system temp: other runs may use it
        work.mkdir()
        r, ev = _run("run", "--root", lib, "--json", "--set", f"general.work_dir={json.dumps(str(work))}")
        assert r.returncode == 0, r.stderr[-2000:]
        out = lib / "_processed" / "Jupiter" / "2026-01-10"
        comb = sorted(out.glob("combined_0300-0304_processed-*"))
        assert len(comb) == 1, sorted(p.name for p in out.iterdir())
        rep = json.loads((comb[0] / "report.json").read_text())
        assert rep["status"] == "ok" and rep["kind"] == "combined"
        assert rep["members"] == [f"Jupiter/2026-01-10/2026-01-10-{t}_0_" for t in ("0300", "0302", "0304")]
        used = [c["frames_used"] for c in rep["combined"]["captures"]]
        assert len(used) == 3 and all(u > 0 for u in used), used
        assert (comb[0] / "final.png").exists() and (comb[0] / "session.json").exists()
        singles = [json.loads(p.read_text()) for p in out.glob("2026-01-10-0*_processed-*/report.json")]
        assert len(singles) == 4 and all(s["status"] == "ok" and "_combine" not in s for s in singles)
        assert all(s["stack"]["drizzle"] == 1.0 for s in singles), [s["stack"]["drizzle"] for s in singles]
        best_single = max(s["stack"]["frames_contributing"] for s in singles)
        assert rep["stack"]["frames_contributing"] > best_single, (rep["stack"], best_single)
        ss = [e["session"] for e in ev if e["event"] == "session_start"]
        assert "Jupiter/2026-01-10/combined_0300-0304" in ss, ss
        # the Barlow capture joins the one-scale combined result across image scales
        assert ss[-1] == "Jupiter/2026-01-10/combined_0300-0306_scales", ss
        assert any("0306" in e.get("message", "") and "image scale" in e.get("message", "") for e in ev
                   if e["event"] == "message")
        done = [e for e in ev if e["event"] == "run_done"][0]
        assert done["status"] == "ok"
        assert not list(work.iterdir()), f"frames left behind: {list(work.rglob('*'))}"
        assert "combined_0300-0304" in (lib / "_processed" / "index.html").read_text(encoding="utf-8")
        # switched off: no combined result
        r, ev = _run("process", "--root", lib, "--json", "--set", "combine.enabled=false", "--planet", "Jupiter")
        assert r.returncode == 0 and len(sorted(out.glob("combined_0300-0304_processed-*"))) == 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _stack(id_, mid_min, diameter, sigma=2.0, channels=3, rel=0.01):
    return {"rec": {"id": id_, "planet": "Jupiter"}, "res": {}, "disc": {"diameter": diameter}, "sigma": sigma,
            "rel_noise": rel, "channels": channels, "mid": 1.7e9 + 60 * mid_min}


def test_choose_across_scales():
    """The finest image scale's least noisy stack is the target; stacks that turned too far from it, or
    are mono against colour, are left out; one image scale alone is not combined across scales."""
    cfg = config.load_config()
    st = [_stack("a", 0, 50), _stack("b", 2, 100, rel=0.02), _stack("c", 3, 101, rel=0.01),
          _stack("d", 40, 50), _stack("e", 1, 50, channels=1)]
    tgt, used, left = combine_scales.choose(st, cfg)
    assert tgt["rec"]["id"] == "c" and [s["rec"]["id"] for s in used] == ["a", "b", "c"], [s["rec"]["id"] for s in used]
    why = dict(left)
    assert "turned too far" in why["d"] and "mono" in why["e"], why
    assert used[0]["offset_px"] > 0 and tgt["offset_px"] == 0
    tgt, used, _ = combine_scales.choose([_stack("a", 0, 100), _stack("b", 1, 101)], cfg)
    assert tgt is None and used == []


def test_run_combines_across_image_scales():
    """Captures through no Barlow and a 2x one: the stacks are put on the 2x one's grid and combined;
    the coarse stack adds nothing finer than its pixels. Switched off: no such result."""
    tmp = Path(tempfile.mkdtemp(prefix="planetproc_scales_"))
    try:
        lib = tmp / "Astrophotography"
        night = lib / "Jupiter" / "2026-01-10"
        _capture(night, "0300", n=60, r=26)
        _capture(night, "0301", n=60, r=26)
        _capture(night, "0302", n=60, r=52)
        r, ev = _run("run", "--root", lib, "--json")
        assert r.returncode == 0, r.stderr[-2000:]
        out = lib / "_processed" / "Jupiter" / "2026-01-10"
        found = sorted(out.glob("combined_0300-0302_scales_processed-*"))
        assert len(found) == 1, sorted(p.name for p in out.iterdir())
        rep = json.loads((found[0] / "report.json").read_text())
        assert rep["status"] == "ok" and rep["kind"] == "combined", rep.get("reason")
        cs = rep["combined_scales"]
        assert cs["target"] == "Jupiter/2026-01-10/2026-01-10-0302_0_", cs["target"]
        ids = [s["id"] for s in cs["stacks"]]
        assert ids == ["Jupiter/2026-01-10/combined_0300-0301", "Jupiter/2026-01-10/2026-01-10-0302_0_"], ids
        coarse, fine = cs["stacks"]
        assert abs(coarse["factor"] - 2.0) < 0.1 and fine["factor"] == 1.0, coarse
        assert coarse["share_fine"] < 0.05 and fine["share_fine"] > 0.95, cs["stacks"]
        assert 0.8 < coarse["gain"][0] < 1.25 and coarse["registered"]
        for f in ("final.png", "stack_linear.tif", "noise_linear.tif", "session.json"):
            assert (found[0] / f).exists(), f
        assert rep["members"] == ids
        a = sources._imread(str(found[0] / "stack_linear.tif"))
        t = sources._imread(str(Path(fine["output"]) / "stack_linear.tif"))
        assert a.shape == t.shape
        assert [e for e in ev if e["event"] == "run_done"][0]["status"] == "ok"
        r, ev = _run("process", "--root", lib, "--json", "--set", "combine.across_scales=false")
        assert r.returncode == 0 and len(sorted(out.glob("combined_0300-0302_scales_processed-*"))) == 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _synthetic_check():
    """This folder's synthetic_check.py under a name of its own: other tools' tests have a
    synthetic_check too, and a pytest run from the tools folder (_tools) imports them all."""
    import importlib.util
    here = Path(__file__).resolve().parent
    if str(here) not in sys.path:
        sys.path.insert(0, str(here))
    spec = importlib.util.spec_from_file_location("planetproc_synthetic_check", here / "synthetic_check.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod

def test_run_with_a_gear_setup():
    """With a gear file the captures match a setup; the combined result carries their gear record
    (the run once failed on it: KeyError 'how' when reporting the combined result's gear)."""
    GEAR = _synthetic_check().GEAR
    tmp = Path(tempfile.mkdtemp(prefix="planetproc_combine_gear_"))
    try:
        lib = tmp / "Astrophotography"
        night = lib / "Jupiter" / "2026-01-10"
        _capture(night, "0300")
        _capture(night, "0302")
        gfile = tmp / "gear.json"
        gfile.write_text(json.dumps(GEAR))
        r, ev = _run("run", "--root", lib, "--json", "--gear-confirmed", gear=gfile)
        assert r.returncode == 0, (r.returncode, r.stderr[-2000:])
        comb = sorted((lib / "_processed" / "Jupiter" / "2026-01-10").glob("combined_0300-0302_processed-*"))
        assert len(comb) == 1
        rep = json.loads((comb[0] / "report.json").read_text())
        assert rep["status"] == "ok" and rep["gear"]["setup"] and "how" in rep["gear"], rep.get("gear")
        sess = json.loads((comb[0] / "session.json").read_text())
        assert sess["gear"]["setup"] == rep["gear"]["setup"]
        msgs = [e.get("message", "") for e in ev if e["event"] == "message"]
        assert any(m.startswith("Jupiter/2026-01-10/combined_0300-0302: gear: '") for m in msgs), msgs[-5:]
        assert [e for e in ev if e["event"] == "run_done"][0]["status"] == "ok"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    import traceback
    bad = 0
    for name, fn in sorted(globals().items()):
        if not name.startswith("test_") or not callable(fn):
            continue
        try:
            fn()
            print("ok  ", name)
        except Exception:  # noqa: BLE001
            bad += 1
            print("FAIL", name)
            traceback.print_exc()
    print("ALL OK" if not bad else f"{bad} FAILED")
    sys.exit(1 if bad else 0)
