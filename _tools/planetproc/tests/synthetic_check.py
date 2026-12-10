"""End-to-end check of planetproc's command-line interface on a small synthetic library.

    python tests/synthetic_check.py [ASTROGUI_DIR]

Builds a temporary library (Jupiter and Saturn SER videos, a Mars image burst, a matching dark),
then checks: info, --help, bad config, run --review --json (pause), editing catalog.csv, resuming
with --from process, --skip-done ("nothing to do"), a plain re-run (new stamped folder, old result
untouched), leftover files of an unfinished run left alone, --overwrite (newest folder), --workers 2, --out with several captures, the file and post commands,
and that every event is strict JSON with event/tool/time (+ stage/session where they belong).
Then the gear check against a test gear file (ASTRO_GEAR; a real gear file on this computer is never
used): a capture no setup matches pauses after the scan; the planet's measured size against the
setup's image scale (a setup missing its Barlow) holds a capture back and pauses at the end of
the process stage; continuing with the command in the pause message (--gear-confirmed) does only
the held captures, also when every capture is processed again; old gear keys in a settings file are reported once.
With ASTROGUI_DIR it also probes planetproc the way AstroProc does.
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

TOOL_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOL_DIR))
# never the real gear file or the internet (Horizons): the tests decide both
NO_GEAR = Path(tempfile.gettempdir()) / "planetproc_test_no_astro_gear.json"
os.environ["ASTRO_GEAR"] = str(NO_GEAR)
os.environ["PLANETPROC_OFFLINE"] = "1"
from planetproc import __version__  # noqa: E402
from astrocore.lucky import sources  # noqa: E402

fails: list[str] = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what, flush=True)
    if not cond:
        fails.append(what)


# --------------------------------------------------------------------------- synthetic data
rng = np.random.default_rng(7)


def planet_rgb(h, w, cx, cy, r, kind):
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    dx, dy = xx - cx, yy - cy
    rr = np.hypot(dx, dy)
    img = np.zeros((h, w, 3), np.float32)
    if kind == "saturn":
        ring = (np.hypot(dx / 2.3, dy / 0.8) < r * 1.0) & (np.hypot(dx / 2.3, dy / 0.8) > r * 0.62)
        img[ring] = (0.55, 0.6, 0.65)
    disc = rr < r
    bands = 0.75 + 0.2 * np.sin(dy / (r / 4.0))
    limb = np.sqrt(np.clip(1 - (rr / r) ** 2, 0, 1)) ** 0.4
    base = {"jupiter": (0.62, 0.72, 0.85), "saturn": (0.5, 0.7, 0.85), "mars": (0.35, 0.55, 0.9)}[kind]
    for c in range(3):
        img[..., c] = np.where(disc, base[c] * bands * limb, img[..., c])
    return img


def frames(kind, n, h=240, w=320, r=26):
    import cv2
    for _i in range(n):
        cx, cy = w / 2 + rng.normal(0, 3), h / 2 + rng.normal(0, 3)
        im = planet_rgb(h, w, cx, cy, r, kind)
        im = cv2.GaussianBlur(im, (0, 0), float(rng.uniform(0.8, 2.5)))
        yield np.clip(im + rng.normal(0, 0.02, im.shape), 0, 1)


def mosaic_rggb(bgr):
    h, w = bgr.shape[:2]
    raw = np.zeros((h, w), np.float32)
    raw[0::2, 0::2] = bgr[0::2, 0::2, 2]
    raw[0::2, 1::2] = bgr[0::2, 1::2, 1]
    raw[1::2, 0::2] = bgr[1::2, 0::2, 1]
    raw[1::2, 1::2] = bgr[1::2, 1::2, 0]
    return raw


SETTINGS = """[ZWO ASI224MC]
FrameType={ft}
Colour Space=RAW16
Gain=300
Exposure=5.0000ms
StartCapture={start}
FrameCount={n}
"""


def write_capture(path: Path, kind: str, n=60, start="2026-01-10T03:00:00.0000000Z", ft="Light", r=26):
    path.parent.mkdir(parents=True, exist_ok=True)
    if kind == "dark":
        fr = (np.full((240, 320), 0.01, np.float32) + rng.normal(0, 0.003, (n, 240, 320)).astype(np.float32))
        it = ((np.clip(f, 0, 1) * 65535).astype(np.uint16) for f in fr)
    else:
        it = ((mosaic_rggb(f) * 60000).astype(np.uint16) for f in frames(kind, n, r=r))
    sources.write_ser(path, it, bayer="RGGB", instrument="ZWO ASI224MC")
    (path.parent / (path.stem + ".CameraSettings.txt")).write_text(SETTINGS.format(ft=ft, start=start, n=n))


def write_burst(folder: Path, n=10):
    import cv2
    folder.mkdir(parents=True, exist_ok=True)
    for i, f in enumerate(frames("mars", n, 300, 400, 30)):
        cv2.imwrite(str(folder / f"20260112_0101{i:02d}.png"), (f * 255).astype(np.uint8))


def build_library(root: Path):
    write_capture(root / "Jupiter" / "2026-01-10" / "2026-01-10-0300_0_.ser", "jupiter")
    write_capture(root / "Saturn" / "2026-01-11" / "2026-01-11-0400_0_.ser", "saturn",
                  start="2026-01-11T04:00:00.0000000Z")
    write_burst(root / "Mars" / "2026-01-12")
    write_capture(root / "Cameras" / "ZWO ASI 224MC" / "Darks" / "2026-01-09-2200_0_.ser", "dark", n=20,
                  ft="Dark")


# --------------------------------------------------------------------------- running the tool
def tool(*args, check_json=True, gear=None):
    """Run `python -m planetproc ...` from the tool folder (as AstroProc does)."""
    env = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
    if gear:
        env["ASTRO_GEAR"] = str(gear)
    r = subprocess.run([sys.executable, "-m", "planetproc", *map(str, args)], cwd=str(TOOL_DIR),
                       capture_output=True, text=True, encoding="utf-8", env=env, timeout=900)
    events = []
    if "--json" in args and check_json:
        for line in r.stdout.splitlines():
            if not line.strip():
                continue
            try:
                ev = json.loads(line, parse_constant=lambda c: (_ for _ in ()).throw(ValueError(c)))
            except ValueError as e:
                check(False, f"stdout line is strict JSON: {line[:120]} ({e})")
                continue
            events.append(ev)
    return r, events


def check_events(events, what):
    ok = all({"event", "tool", "time"} <= ev.keys() and ev["tool"] == "planetproc" for ev in events)
    check(ok, f"{what}: every event has event/tool/time")
    stage = session = None
    bad_stage = bad_session = 0
    for ev in events:
        k = ev["event"]
        if k == "session_start":
            session = ev.get("session")
        if k == "stage_start":
            stage = ev.get("stage")
        if k in ("progress", "message", "stage_done") and stage and ev.get("stage") != stage:
            bad_stage += 1
        if k in ("stage_start", "progress", "stage_done", "capture_done") and session and ev.get("session") != session:
            bad_session += 1
        if k == "stage_done":
            stage = None
        if k == "session_done":
            session = None
    check(bad_stage == 0, f"{what}: events inside a stage carry it")
    check(bad_session == 0, f"{what}: events inside a capture carry its session")
    kinds = [e["event"] for e in events]
    check(kinds[:1] == ["run_start"] and kinds[-1:] == ["run_done"], f"{what}: starts with run_start, ends with run_done")
    return kinds


def sha(p: Path) -> str:
    return hashlib.sha1(p.read_bytes()).hexdigest()


def read_catalog_csv(out: Path):
    with open(out / "catalog.csv", newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


# Jupiter on 2026-01-10 03:00 UTC is 46.6" across; the synthetic disc is 52 px, i.e. 0.90"/px:
# a 3.75 um camera at 860 mm (430 mm with a 2x Barlow). Without the Barlow the setup says 1.80"/px.
GEAR = {
    "version": 1,
    "cameras": [{"name": "ZWO ASI224MC", "kind": "astro", "exif": ["ZWO ASI224MC"], "pixel_um": 3.75,
                 "sensor_mm": [4.9, 3.7], "pixels": [1304, 976]}],
    "optics": [{"name": "Test Mak", "kind": "telescope", "aperture_mm": 90, "focal_mm": 430}],
    "accessories": [{"name": "Barlow 2x", "kind": "barlow", "factor": 2.0}],
    "mounts": [],
    "setups": [{"name": "Mak + Barlow", "camera": "ZWO ASI224MC", "optic": "Test Mak", "accessories": ["Barlow 2x"],
                "locked": True},
               {"name": "Mak bare", "camera": "ZWO ASI224MC", "optic": "Test Mak"}],
    "folders": {},
}


def stamped(base: Path) -> list[Path]:
    """The stamped run folders of a capture (every run gets one), oldest first."""
    from planetproc.runs import run_folders
    return [p for p in run_folders(base) if p != base]


def newest(base: Path) -> Path:
    found = stamped(base)
    return found[-1] if found else base


def resume_cmd(msg: str) -> list[str]:
    """The arguments of the command a pause message says to continue with."""
    import shlex
    cmd = msg.split("continue with: ", 1)[1].split("  --", 1)[0]
    parts = shlex.split(cmd, posix=False)                 # posix=False keeps a Windows path's backslashes
    assert parts[1:3] == ["-m", "planetproc"], parts      # <the Python running now> -m planetproc (#122)
    return [p.strip('"') for p in parts[3:]]


def gear_checks(tmp: Path) -> None:
    lib = tmp / "GearLib"
    write_capture(lib / "Jupiter" / "2026-01-10" / "2026-01-10-0300_0_.ser", "jupiter")
    bare = lib / "Jupiter" / "2026-01-10-bare"
    write_capture(bare / "2026-01-10-0310_0_.ser", "jupiter", start="2026-01-10T03:10:00.0000000Z")
    write_burst(lib / "Mars" / "2026-01-12")                      # PNG burst: no camera in it
    out = lib / "_processed"
    gfile = tmp / "test_gear.json"
    g = json.loads(json.dumps(GEAR))
    g["folders"] = {str(bare): "Mak bare"}                       # this folder's captures: no Barlow
    gfile.write_text(json.dumps(g, indent=2))
    jup_ok, jup_bare, mars = ("Jupiter/2026-01-10/2026-01-10-0300_0_", "Jupiter/2026-01-10-bare/2026-01-10-0310_0_",
                              "Mars/2026-01-12/20260112_010100_burst10")

    # 1. after the scan: the Mars burst (no camera) matches no setup -> pause before processing
    r, ev = tool("run", "--root", lib, "--json", gear=gfile)
    check_events(ev, "gear run")
    rv = [e for e in ev if e["event"] == "review_needed"]
    check(r.returncode == 3 and len(rv) == 1, f"gear: unmatched capture pauses after the scan ({r.returncode}) "
                                               f"{r.stderr[-300:]}")
    msg = rv[0]["message"] if rv else ""
    check(msg.startswith("Gear check:") and "no gear setup matches it" in msg and mars in msg,
          f"gear: the pause says what disagrees ({msg[:160]})")
    check("--from process" in msg and "--gear-confirmed" in msg and "--review" not in msg,
          "gear: the pause gives the resume command with --from process --gear-confirmed")
    check(not [e for e in ev if e["event"] == "stage_start" and e.get("stage") == "process"],
          "gear: nothing processed before the pause")
    rows = {r_["id"]: r_ for r_ in read_catalog_csv(out)}
    check(rows[mars]["gear_check"].startswith("held:") and rows[jup_ok]["gear_setup"] == "Mak + Barlow" and
          rows[jup_bare]["gear_setup"] == "Mak bare",
          f"gear: catalog.csv has gear_setup / gear_check ({[(k, v['gear_setup']) for k, v in rows.items()]})")

    # 2. process without confirming: the bare-Mak capture is held after measuring Jupiter
    r, ev = tool("run", "--root", lib, "--from", "process", "--json", gear=gfile)
    check_events(ev, "gear process")
    rv = [e for e in ev if e["event"] == "review_needed"]
    msg = rv[0]["message"] if rv else ""
    check(r.returncode == 3 and ev[-1]["status"] == "paused", f"gear: scale mismatch pauses ({r.returncode}) "
                                                             f"{r.stderr[-300:]}")
    check(jup_bare in msg and "effective focal length is about" in msg and mars in msg,
          f"gear: the pause names the held captures and the implied focal length ({msg[:300]})")
    import re
    m = re.search(r"effective focal length is about (\d+) mm", msg)
    check(m is not None and 780 <= int(m.group(1)) <= 950, f"gear: implied focal length ~860 mm ({m and m.group(1)})")
    sess = json.loads((newest(out / jup_ok) / "session.json").read_text()) \
        if (newest(out / jup_ok) / "session.json").exists() else {}
    gj = sess.get("gear") or {}
    check(gj.get("setup") == "Mak + Barlow" and gj.get("how") == "camera locked" and gj.get("disc_check") == "ok"
          and abs(gj.get("scale_off", 1)) < 0.06 and not gj.get("mismatches"),
          f"gear: the matching capture ran, session.json records the check "
          f"({ {k: gj.get(k) for k in ('setup', 'how', 'disc_check', 'scale_off', 'implied_focal_mm')} })")
    check(not (out / jup_bare).exists() and not stamped(out / jup_bare), "gear: nothing written for the held capture")
    pause = out / "_calibration" / "planetproc" / "gear_pause.json"
    check(pause.exists() and set(json.loads(pause.read_text())["held"]) == {jup_bare, mars},
          "gear: the held captures are remembered")

    # 3. continue as the message says: only the held ones run, the gear is recorded as confirmed
    r, ev = tool(*resume_cmd(msg), "--json", gear=gfile)
    check_events(ev, "gear resume")
    ss = [e["session"] for e in ev if e["event"] == "session_start"]
    check(r.returncode == 0 and sorted(ss) == sorted([jup_bare, mars]),
          f"gear: --gear-confirmed processes only the held captures ({r.returncode}, {ss}) {r.stderr[-300:]}")
    gb = json.loads((newest(out / jup_bare) / "session.json").read_text()).get("gear", {}) \
        if (newest(out / jup_bare) / "session.json").exists() else {}
    check(gb.get("confirmed") is True and gb.get("setup") == "Mak bare" and gb.get("how") == "folder" and
          any("effective focal length" in x for x in gb.get("mismatches", [])),
          f"gear: confirmed check recorded ({ {k: gb.get(k) for k in ('setup', 'how', 'confirmed')} })")
    check(not pause.exists(), "gear: the pause note is cleared once continued")

    # 4. again, now that every capture has a result: continuing must not redo the capture that finished
    r, ev = tool("run", "--root", lib, "--from", "process", "--json", gear=gfile)
    rv = [e for e in ev if e["event"] == "review_needed"]
    check(r.returncode == 3 and rv and "--skip-done" not in rv[0]["message"], f"gear: second pause ({r.returncode})")
    r, ev = tool(*resume_cmd(rv[0]["message"] if rv else "continue with: python -m planetproc x  --"), "--json", gear=gfile)
    ss = [e["session"] for e in ev if e["event"] == "session_start"]
    runs_ok = [p for p in (out / "Jupiter" / "2026-01-10").iterdir() if p.name.startswith("2026-01-10-0300_0_")]
    check(r.returncode == 0 and sorted(ss) == sorted([jup_bare, mars]) and len(runs_ok) == 2,
          f"gear: continuing skips what finished in the paused run ({ss}, {[p.name for p in runs_ok]})")

    # 5. a named setup that doesn't exist; an unreadable gear file
    r, ev = tool("scan", "--root", lib, "--reprocess", "--gear-setup", "Nope", "--json", gear=gfile)
    rv = [e for e in ev if e["event"] == "review_needed"]
    check(r.returncode == 3 and rv and "there is no gear setup called 'Nope'" in rv[0]["message"] and
          '--gear-setup "Nope"' in rv[0]["message"], f"gear: unknown setup pauses ({r.returncode})")
    broken = tmp / "broken_gear.json"
    broken.write_text("{ not json")
    r, ev = tool("run", "--root", lib, "--reprocess", "--json", gear=broken)
    rv = [e for e in ev if e["event"] == "review_needed"]
    check(r.returncode == 3 and rv and "can't be read" in rv[0]["message"], "gear: unreadable gear file pauses")


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="planetproc_check_"))
    lib = tmp / "Astrophotography"
    build_library(lib)
    out = lib / "_processed"
    try:
        # ---- info / help
        r, _ = tool("info")
        info = json.loads(r.stdout)
        check(r.returncode == 0 and info["tool"] == "planetproc" and info["category"] == "planetary", "info is JSON")
        check(info["version"] == __version__, "info version")
        need = {"tool", "version", "title", "category", "description", "input", "default_out", "rerun_out",
                "stages", "review_points", "commands", "events", "exit_codes", "settings"}
        check(need <= info.keys(), f"info has every field ({sorted(need - info.keys())} missing)")
        check(set(info["stages"]) <= set(info["commands"]), "stages are commands")
        keys = [s["key"] for s in info["settings"]]
        check(len(keys) == len(set(keys)) and all(k.count(".") >= 1 for k in keys), "settings keys unique section.name")
        check(not list(out.glob("*")) if out.exists() else True, "info has no side effects")
        top, _ = tool("--help")
        check("{info,init-config,scan,process,run,list,file,post,fit}" in top.stdout.replace(" ", ""), "all commands listed")
        r, _ = tool("run", "--help")
        for flag in ("--root", "--out", "--config", "--json", "--workers", "--set", "--review", "--from",
                     "--overwrite", "--skip-done", "--planet", "--match", "--kind", "--limit", "--backend",
                     "--sharpen", "--strength", "--drizzle", "--keep", "--keep-work", "--output-dir",
                     "--only"):
            check(flag in r.stdout, f"run --help lists {flag}")
        check("{scan,process}" in r.stdout, "--from has the stages as choices")
        for st in info["stages"]:
            r, _ = tool(st, "--help")
            check(r.returncode == 0 and "--root" in r.stdout and "--json" in r.stdout, f"{st} --help")

        # ---- config errors
        bad = tmp / "bad.json"
        bad.write_text(json.dumps({"stack": {"nope": 1}}))
        r, ev = tool("scan", "--root", lib, "--config", bad, "--json")
        check(r.returncode == 2 and any(e["event"] == "error" and "nope" in e["message"] for e in ev),
              "unknown config key -> exit 2")
        good = tmp / "good.json"
        good.write_text(json.dumps({"_comment": "hi", "post": {"_note": "x", "sharpen_strength": 1.1},
                                    "planets": {"Jupiter": {"wb_target": [1.05, 1.0, 0.9]}},
                                    "cameras": {"My Cam": {"match": ["MYCAM"], "bayer": "RGGB", "pixel_um": 2.9}}}))
        r, _ = tool("init-config", tmp / "defaults.json")
        check(r.returncode == 0 and json.loads((tmp / "defaults.json").read_text())["general"]["output_dir"] ==
              "_processed", "init-config writes the defaults")
        r, ev = tool("scan", "--root", lib, "--set", "nonsense", "--json")
        check(r.returncode == 2, "bad --set -> exit 2")
        r, ev = tool("scan", "--root", tmp / "missing", "--json")
        check(r.returncode == 2, "missing --root folder -> exit 2")

        # ---- run --review: pause after the scan
        r, ev = tool("run", "--root", lib, "--review", "--json", "--config", good)
        kinds = check_events(ev, "review run")
        old = [e for e in ev if e["event"] == "message" and "settings no longer used" in e.get("message", "")]
        check(len(old) == 1 and any("cameras.My Cam.pixel_um" in i for i in old[0].get("items", [])) and
              "the gear comes only from AstroProc's Gear tab" in old[0]["message"],
              f"old gear settings ignored with one warning, listed as its items ({[(e['message'], e.get('items')) for e in old]})")
        check(any("no gear setups yet" in e.get("message", "") for e in ev), "no gear file: said, no pause")
        check(r.returncode == 3, f"run --review exits 3 ({r.returncode}) {r.stderr[-300:]}")
        rv = [e for e in ev if e["event"] == "review_needed"]
        check(len(rv) == 1 and rv[0]["message"].rstrip().endswith("--from process"),
              f"review message ends with the resume command: {rv[0]['message'][-90:] if rv else ''}")
        check(ev[-1]["event"] == "run_done" and ev[-1]["status"] == "paused", "run_done paused")
        check("stage_start" in kinds and "stage_done" in kinds and "process" not in
              [e.get("stage") for e in ev if e["event"] == "stage_start"], "only the scan ran")
        rows = read_catalog_csv(out)
        check(len(rows) == 3 and {r_["planet"] for r_ in rows} == {"Jupiter", "Saturn", "Mars"},
              f"catalog.csv has the 3 captures ({[r_['id'] for r_ in rows]})")
        check(all(r_["process"] == "yes" for r_ in rows), "process column defaults to yes")

        # ---- edit the catalogue: leave the Mars burst out
        for r_ in rows:
            if r_["planet"] == "Mars":
                r_["process"] = "no"
        with open(out / "catalog.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)

        # ---- resume
        r, ev = tool("run", "--root", lib, "--from", "process", "--json", "--config", good)
        kinds = check_events(ev, "resumed run")
        check(r.returncode == 0, f"resume exits 0 ({r.returncode}) {r.stderr[-400:]}")
        ss = [e for e in ev if e["event"] == "session_start"]
        check(sorted(e["session"] for e in ss) == sorted(["Jupiter/2026-01-10/2026-01-10-0300_0_",
                                                          "Saturn/2026-01-11/2026-01-11-0400_0_"]),
              f"Jupiter and Saturn processed, Mars left out ({[e['session'] for e in ss]})")
        check(all({"source", "out", "date"} <= e.keys() for e in ss), "session_start has source/out/date")
        check(ss and ss[0]["date"] == "2026-01-10", "date from the folder name")
        sd = [e for e in ev if e["event"] == "session_done"]
        check(len(sd) == 2 and all(e["status"] == "ok" for e in sd), "session_done ok x2")
        stage_dones = [e for e in ev if e["event"] == "stage_done" and e.get("stage") == "process"]
        imgs = [p for e in stage_dones for p in e["outputs"].get("images", [])]
        check(len(stage_dones) == 2 and imgs and all(Path(p).exists() for p in imgs) and
              any(p.endswith("final.png") for p in imgs), "stage_done lists existing images")
        check("capture_done" in kinds, "capture_done kept")
        check(ev[-1]["status"] == "ok", "run_done ok")
        jup = out / "Jupiter" / "2026-01-10" / "2026-01-10-0300_0_"
        first = stamped(jup)
        check(not jup.exists() and len(first) == 1 and first[0].name.endswith(f"_v{__version__}"),
              f"the first run is stamped with the date and version ({[p.name for p in first]})")
        jup1 = first[0] if first else jup
        check(ss and ss[0]["out"] == str(jup1), "session_start.out is the stamped folder")
        sess = json.loads((jup1 / "session.json").read_text())
        check(sess["version"] == __version__ and sess["stages_run"] == ["process"] and "catalog" in sess["reused"],
              "session.json written")
        check("calibration" in sess["reused"], f"Jupiter used the matching dark ({sess['reused']})")
        check(sess["settings"].get("post", {}).get("sharpen_strength") == 1.1, "session.json records the settings")
        nz = sources._imread(str(jup1 / "noise_linear.tif")) if (jup1 / "noise_linear.tif").exists() else None
        sl = sources._imread(str(jup1 / "stack_linear.tif"))
        check(nz is not None and nz.dtype == np.float32 and nz.shape == sl.shape and 0 < float(np.abs(nz).mean()) < 0.05,
              f"noise_linear.tif: the half-stacks' difference, float, in the stack's units "
              f"({None if nz is None else (nz.dtype, nz.shape, float(np.abs(nz).mean()))})")
        rj = json.loads((jup1 / "report.json").read_text())
        check((rj.get("linear") or {}).get("noise") == "noise_linear.tif" and rj["linear"].get("scale"),
              f"report.json says which files to finish again from ({rj.get('linear')})")
        rep = json.loads((jup1 / "report.json").read_text())
        check(rep.get("calibration", {}).get("type") == "dark", "dark subtracted")
        sh = rep.get("session_health") or {}
        check("findings" in sh and (jup1 / "session_health.md").exists() and (jup1 / "session_health.json").exists(),
              f"the capture's session health report is written ({sh.get('summary') or sh})")
        ca = rep.get("capture_advice") or {}
        check("advice" in ca and (jup1 / "capture_advice.md").exists() and (jup1 / "capture_advice.json").exists(),
              f"the capture's advice is written ({ca.get('summary') or ca})")
        first_final = sha(jup1 / "final.png")

        # ---- --skip-done: nothing to do now
        r, ev = tool("run", "--root", lib, "--skip-done", "--json")
        check_events(ev, "repeat run")
        check(r.returncode == 1 and ev[-1]["status"] == "nothing",
              f"--skip-done: nothing to process ({r.returncode})")
        check(len(stamped(jup)) == 1, "--skip-done made no folder")
        rows = {r_["id"]: r_ for r_ in read_catalog_csv(out)}
        mars = next(v for k, v in rows.items() if k.startswith("Mars"))
        check(mars["process"] == "no", "a re-scan keeps catalog.csv edits")
        check(rows["Jupiter/2026-01-10/2026-01-10-0300_0_"]["results"] == "1", "results column counts runs")

        # ---- a plain re-run: processed again into a new stamped folder (the default)
        r, ev = tool("process", "--root", lib, "--match", "Jupiter", "--json")
        check(r.returncode == 0, f"re-run exits 0 ({r.returncode}) {r.stderr[-300:]}")
        sibs = [p.name for p in stamped(jup)]
        check(len(sibs) == 2 and sibs[-1].endswith(f"_v{__version__}"), f"new run folder {sibs}")
        check(sha(jup1 / "final.png") == first_final, "earlier result untouched")
        ss = [e for e in ev if e["event"] == "session_start"]
        check(ss and ss[0]["out"].endswith(sibs[-1]) if sibs else False, "session_start.out is the new folder")

        # ---- --overwrite: the newest folder, no new one
        r, ev = tool("process", "--root", lib, "--overwrite", "--match", "Jupiter", "--json")
        sibs2 = [p.name for p in stamped(jup)]
        check(r.returncode == 0 and sibs2 == sibs, f"overwrite reuses the newest folder ({sibs2})")
        ss = [e for e in ev if e["event"] == "session_start"]
        check(ss and sibs and ss[0]["out"].endswith(sibs[-1]), "overwrite wrote the newest folder")
        check(sha(jup1 / "final.png") == first_final, "first result still untouched")
        page = (out / "index.html").read_text(encoding="utf-8")
        check("result 2 of 2" in page and page.count('class="card') == 2,
              "gallery: one card per capture, versions listed")
        rows = {r_["id"]: r_ for r_ in read_catalog_csv(out)}
        check(rows["Jupiter/2026-01-10/2026-01-10-0300_0_"]["results"] == "2" and
              rows["Jupiter/2026-01-10/2026-01-10-0300_0_"]["latest"].endswith(sibs[-1]), "catalogue knows both versions")

        # ---- leftover files of an unfinished run (no report.json) are never written over
        left = jup.parent / f"{jup.name}_processed-29991231-2359_v0.0.1"
        left.mkdir()
        (left / "stack_linear.tif").write_bytes(b"partial")
        r, ev = tool("process", "--root", lib, "--match", "Jupiter", "--json")
        ss = [e for e in ev if e["event"] == "session_start"]
        check(r.returncode == 0 and ss and ss[0]["out"] != str(left) and Path(ss[0]["out"]).is_dir() and
              (left / "stack_linear.tif").read_bytes() == b"partial" and sorted(p.name for p in left.iterdir())
              == ["stack_linear.tif"], f"an unfinished run's leftover files are left alone ({ss and ss[0]['out']})")
        shutil.rmtree(left)
        # an empty folder (an interrupted run that wrote nothing) is used
        empty = jup.parent / f"{jup.name}_processed-29991231-2359_v0.0.1"
        empty.mkdir()
        r, ev = tool("process", "--root", lib, "--match", "Jupiter", "--json")
        ss = [e for e in ev if e["event"] == "session_start"]
        check(r.returncode == 0 and ss and ss[0]["out"] == str(empty) and (empty / "report.json").exists(),
              "an empty run folder is continued")
        shutil.rmtree(empty)

        # ---- workers (--reprocess: an older name for the default, still accepted)
        r, ev = tool("process", "--root", lib, "--reprocess", "--workers", "2", "--json")
        check_events(ev, "parallel run")
        sd = [e for e in ev if e["event"] == "session_done"]
        check(r.returncode == 0 and len(sd) == 2 and all(e["status"] == "ok" for e in sd),
              f"--workers 2 processes both captures ({r.returncode}) {r.stderr[-300:]}")

        # ---- --out needs a single capture
        r, ev = tool("process", "--root", lib, "--out", tmp / "one", "--json")
        check(r.returncode == 2, "--out with several captures -> exit 2")
        r, ev = tool("process", "--root", lib, "--out", tmp / "one", "--match", "Saturn", "--json")
        check(r.returncode == 0 and (tmp / "one" / "final.png").exists(), "--out with one capture: written as named")

        # ---- --root may be one folder inside the library
        r, ev = tool("run", "--root", lib / "Saturn", "--json")
        ss = [e for e in ev if e["event"] == "session_start"]
        check(r.returncode == 0 and [e["session"] for e in ss] == ["Saturn/2026-01-11/2026-01-11-0400_0_"] and
              ss[0]["out"].startswith(str(out)), f"--root <library>/Saturn: only Saturn, results in the library "
                                                 f"({r.returncode}, {[e['out'] for e in ss]})")
        check(len(read_catalog_csv(out)) == 3 and not (lib / "Saturn" / "_processed").exists(),
              "scanning one folder keeps the rest of the catalogue")

        # ---- human mode: text on stderr only
        r, _ = tool("scan", "--root", lib)
        check(r.returncode == 0 and r.stdout.strip() == "" and "Found" in r.stderr, "human text goes to stderr")

        # ---- file and post
        sat = lib / "Saturn" / "2026-01-11" / "2026-01-11-0400_0_.ser"
        r, ev = tool("file", sat, "--out", tmp / "file_out", "--json")
        check(r.returncode == 0 and (tmp / "file_out" / "final.png").exists(), f"file command ({r.returncode})")
        r, ev = tool("file", sat, "--out", tmp / "file_out", "--json")
        check(r.returncode == 0 and any(p.name.startswith("file_out_processed-") for p in tmp.iterdir()),
              "file command again -> new run folder")
        r, ev = tool("post", jup1 / "stack_linear.tif", "--planet", "jupiter", "--out", tmp / "post_out", "--json")
        check(r.returncode == 0 and any(e["event"] == "stage_done" and e["outputs"]["images"] for e in ev),
              f"post command ({r.returncode}) {r.stderr[-200:]}")
        check(any(e["event"] == "stage_done" and e["summary"].get("noise_image") for e in ev),
              "post on a result's stack_linear.tif uses its noise_linear.tif")
        r, ev = tool("post", jup1 / "stack_linear.tif", "--planet", "jupiter", "--strength", "0.5",
                     "--out", tmp / "post_out", "--json")
        check(r.returncode == 0 and len(list((tmp / "post_out").glob("*_planetproc*.png"))) == 2,
              f"post again: a second result beside the first ({r.returncode})")
        r, ev = tool("post", jup1 / "stack_linear.tif", "--set", "post.white_balance=vivid", "--json")
        check(r.returncode == 2 and any(e["event"] == "error" and "post.white_balance" in e["message"] for e in ev),
              "post.white_balance=vivid -> exit 2 naming the setting")
        st = {x["key"]: x for x in info["settings"]}
        check(st.get("post.sharpen", {}).get("choices") == ["auto", "none"] and st["post.sharpen"].get("help"),
              "info: post.sharpen has choices and help")

        # ---- choosing what to process: list and --only (AstroProc's Choose... dialog)
        r, ev = tool("list", "--root", lib, "--json")
        check_events(ev, "list")
        its = next((e["items"] for e in ev if e["event"] == "items"), [])
        ids = {i["id"]: i for i in its}
        caps = [i for i in its if i["kind"] == "capture"]
        mars_id = next((i["id"] for i in caps if i["id"].startswith("Mars/")), "")
        check(r.returncode == 0 and {"Jupiter", "Jupiter/2026-01-10", "Jupiter/2026-01-10/2026-01-10-0300_0_",
                                     "Saturn", "Mars"} <= set(ids) and len(caps) == 3,
              f"list: planets, date folders and captures ({sorted(ids)})")
        check(ids.get("Jupiter/2026-01-10/2026-01-10-0300_0_", {}).get("done", "").startswith("2026-01-10-0300_0__processed-")
              and ids.get("Jupiter/2026-01-10", {}).get("parent") == "Jupiter",
              "list: parents and the newest result per capture")
        check(ids.get(mars_id, {}).get("unticked") is True and "process = no" in ids.get(mars_id, {}).get("detail", ""),
              "list: a capture set to process = no comes unticked")
        r2, _ = tool("list", "--root", lib, check_json=False)
        check(r2.returncode == 0 and "Pick some with --only" in r2.stdout, "list without --json prints a tree")
        r, ev = tool("process", "--root", lib, "--only", "Saturn", "--json")
        ss = [e["session"] for e in ev if e["event"] == "session_start"]
        check(r.returncode == 0 and ss == ["Saturn/2026-01-11/2026-01-11-0400_0_"], f"--only a planet ({ss})")
        r, ev = tool("process", "--root", lib, "--only", mars_id, "--json")
        ss = [e["session"] for e in ev if e["event"] == "session_start"]
        check(r.returncode == 0 and ss == [mars_id], f"--only a capture set to process = no: processed ({ss})")
        r, ev = tool("process", "--root", lib, "--only", "Saturn; Jupiter/2026-01-10/2026-01-10-0300_0_",
                     "--skip-done", "--json")
        check(r.returncode == 1, f"--only with ';' and --skip-done: nothing left ({r.returncode})")
        r, ev = tool("process", "--root", lib, "--only", "Pluto/2026-01-01", "--json")
        check(r.returncode == 2 and any("no planet, folder or capture called 'Pluto/2026-01-01'" in e.get("message", "")
                                        for e in ev), f"--only a name that isn't there: exit 2 ({r.returncode})")

        # ---- the gear check
        gear_checks(tmp)

        # ---- probe the way AstroProc does
        args = sys.argv[1:]
        keep = None
        if "--keep" in args:              # the outputs, for dev/compare_runs.py check
            i = args.index("--keep")
            keep, args = Path(args[i + 1]), args[:i] + args[i + 2:]
            for p in sorted(tmp.glob("*/_processed")):
                shutil.copytree(p, keep / p.parent.name, dirs_exist_ok=True)
        gui = Path(args[0]) if args else None
        if gui:
            sys.path.insert(0, str(gui))
            os.environ["ASTROGUI_HOME"] = tempfile.mkdtemp(prefix="astrogui_home_")
            from astrogui.core import discovery
            launcher = discovery.Launcher([sys.executable, "-m", "planetproc"], "custom", "test", [sys.executable])
            t = discovery.probe("planetproc", TOOL_DIR, "planetproc", launcher)
            check(t.ok, f"AstroProc probe: ready ({t.error})")
            check(t.stages == ["scan", "process"] and t.review_points == ["scan"], "AstroProc sees stages/review")
            check(set(t.options) >= {"run", "scan", "process"}, f"AstroProc parsed options for {sorted(t.options)}")
            fr = t.option("run", "--from")
            check(fr is not None and fr.choices == ["scan", "process"], "AstroProc: --from choices")
            pl = t.option("run", "--planet")
            check(pl is not None and pl.repeatable, "AstroProc: --planet repeatable")
            check(all(t.supports(c, "--gear-setup") and t.supports(c, "--gear-confirmed")
                      for c in ("run", "scan", "process")), "AstroProc: gear options on run and the stages")
            print(f"     {len(t.settings)} settings; run options: "
                  f"{[o.flag for o in t.options['run'] if o.flag != '--help']}")
    finally:
        if os.environ.get("KEEP_TMP"):
            print("kept", tmp)
        else:
            shutil.rmtree(tmp, ignore_errors=True)
    print("\n" + ("ALL OK" if not fails else f"{len(fails)} FAILED:\n  " + "\n  ".join(fails)))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
