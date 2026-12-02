"""The bug-report bundle: what goes in, and that paths, names and the site do not.

    python tests/bundle_check.py

Part one is the standard library only: the scrubbing, and a bundle made from a made-up run (Windows
and POSIX paths, a site in the site file, the settings, the command line, the log and a report).
Part two presses the Bug report buttons in the whole window with real Qt (offscreen); it is skipped
when PySide6 isn't installed.
"""
import datetime as dt
import json
import os
import shutil
import sys
import tempfile
import time
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["ASTROGUI_HOME"] = tempfile.mkdtemp(prefix="astrogui_home_")
os.environ.pop("ASTROPROC_HOME", None)
os.environ["ASTROGUI_NO_OPEN"] = "1"
os.environ.pop("ASTRO_SITE", None)
os.environ.pop("ASTRO_GEAR", None)

from astrogui.core import bundle  # noqa: E402
from astrogui.core.discovery import Tool  # noqa: E402
from astrogui.core.jobs import Job  # noqa: E402
from astrogui.core.scrub import REMOVED, Scrubber  # noqa: E402

fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


def gone(text: str, secrets, what: str):
    left = [s for s in secrets if s.lower() in text.lower()]
    check(not left, f"{what}" + (f": still there {left}" if left else ""))


# ---------------------------------------------------------------- the scrubber
s = Scrubber()
s.add_path(r"D:\Astrophotography", "<library>")
s.add_path(r"C:\Users\Jane Doe", "<home>")
s.add_path("/home/jdoe", "<home>")
s.add_person("Jane Doe", "<user>")
s.add_person("jdoe", "<user>")
s.add_person("STARGAZER-PC", "<computer>")
s.learn({"version": 2, "locked": "Willow Farm", "sites": [
    {"name": "Willow Farm", "latitude": 47.6123, "longitude": -122.3345, "elevation_m": 61.0,
     "timezone": "America/Los_Angeles"}]}, inside_site=True)

for before, want in [
    (r"reading D:\Astrophotography\M42\a.CR2", r"reading <library>\M42\a.CR2"),
    ("reading d:/astrophotography/M42/a.CR2", "reading <library>/M42/a.CR2"),
    (r'{"out": "D:\\Astrophotography\\_processed"}', r'{"out": "<library>\\_processed"}'),
    (r"C:\Users\Jane Doe\AppData\x.json", r"<home>\AppData\x.json"),
    (r"D:\Astrophotography Old\a.fit", "<path>/a.fit"),
    (r"astap at D:\My Trips\Somewhere Town\astap.exe (ok)", "astap at <path>/astap.exe (ok)"),
    (r"\\NAS-BOX\photos\2024\b.fit", "<path>/b.fit"),
    ("in /home/jdoe/tools/x and /home/jdoe2/y", "in <home>/tools/x and <path>/y"),
    ("/media/other disk/Trip Town/c.ser", "<path>/c.ser"),
    ("run by jdoe on STARGAZER-PC", "run by <user> on <computer>"),
    ("--site 47.6123,-122.3345,61 --root x", f"--site {REMOVED} --root x"),
    ('--site-name "Willow Farm" -v', f"--site-name {REMOVED} -v"),
    ("--set general.site_lat=47.6 --set stack.keep=0.5", f"--set general.site_lat={REMOVED} --set stack.keep=0.5"),
    ("from 47.612, -122.334 (times America/Los_Angeles)", "from <coordinates> (times <timezone>)"),
    ("the frames' GPS (51.4779, -0.0015) is 3 km", "the frames' GPS (<coordinates>) is 3 km"),
    ("SITE_COORD=%27-122.33450%2C47.61230%2C0.061%27", None),
    ("at 47.61 N, 122.33 W tonight", "at <coordinates> tonight"),
    ("latitude 47.61 alone", f"latitude {REMOVED} alone"),
    ("saved site: willow farm: using it", "saved site: <site>: using it"),
]:
    got = s.text(before)
    if want is None:
        gone(got, ["122.33", "47.61"], f"scrubbed: {before}")
    else:
        check(got == want, f"scrubbed: {before!r}" + ("" if got == want else f" -> {got!r}"))
for keep in ["shift 0.1234, 0.5678 px", "star size 3.21 px, 120 frames, v0.27.0", "flat_min_level=0.35",
             "median 12.5 ADU at 2024-04-08T18:23:00"]:
    check(s.text(keep) == keep, f"left alone: {keep!r} -> {s.text(keep)!r}")

d = s.data({"site": {"lat": 47.6123, "lon": -122.3345}, "site_lat": None, "general.site_lon": -122.3345,
            "phases": [{"sun_alt": 41.2, "sun_az": 201.0, "camera_time": "2024-04-08T11:00:00"}],
            "contacts_utc": {"C1": "2024-04-08T17:00:00"}, "libration_lat_deg": 4.2, "site_from_gps": "auto",
            "odd": [47.6123, 2.5], "flat": 0.5, r"D:\Astrophotography\M42": 1})
check(d["site"] == REMOVED and d["general.site_lon"] == REMOVED and d["contacts_utc"] == REMOVED,
      "JSON: the site and what follows from it are removed")
check(d["phases"][0] == {"sun_alt": REMOVED, "sun_az": REMOVED, "camera_time": "2024-04-08T11:00:00"},
      "JSON: the Sun's altitude and azimuth go, the camera time stays")
check(d["site_lat"] is None and d["site_from_gps"] == "auto" and d["libration_lat_deg"] == 4.2 and d["flat"] == 0.5,
      "JSON: unset values, the GPS mode, libration and ordinary settings stay")
check(d["odd"] == [REMOVED, 2.5] and r"<library>\M42" in d, "JSON: a stray coordinate and a path in a key go")

# ---------------------------------------------------------------- a whole bundle
base = Path(tempfile.mkdtemp(prefix="bundle_"))
lib = base / "Astro Library"
tools_dir = base / "AstroProc" / "_tools"
(tools_dir / "astrocore" / "astrocore").mkdir(parents=True)
(tools_dir / "astrocore" / "astrocore" / "__init__.py").write_text('__version__ = "9.9"\n')
(tools_dir / "fakeproc").mkdir()
(tools_dir / "fakeproc" / "fakeproc_settings.json").write_text(json.dumps(
    {"general": {"site_lat": 33.7712, "site_name": ""}, "stack": {"keep": 0.5}}))
(tools_dir / "astro_site.json").write_text(json.dumps({"version": 2, "locked": None, "sites": [
    {"name": "Quarry Hill", "latitude": 47.6123, "longitude": -122.3345, "elevation_m": 61.0,
     "timezone": "America/Los_Angeles"}]}))
(tools_dir / "astro_gear.json").write_text("{}")
target = lib / "_processed" / "M42"
new = target / "2026-01-01_processed-20260101-2000_v1.0" / "stacks"
old = target / "2025-01-01_processed-20250101-2000_v1.0"
new.mkdir(parents=True)
old.mkdir(parents=True)
(new / "report.json").write_text(json.dumps(
    {"frames": 12, "site": {"name": "Quarry Hill", "lat": 47.6123, "lon": -122.3345},
     "source": str(lib / "M42"), "note": "shot at Quarry Hill"}))
(old / "report.json").write_text('{"frames": 1}')
os.utime(old / "report.json", (0, 0))
logs = base / "log.txt"
logs.write_text(
    f'> python -m fakeproc run --root "{lib}" --site 12.3456,-65.4321\n'
    f"observing site 12.346, -65.432 from {Path.home() / 'notes.txt'}\n"
    + "@ " + json.dumps({"event": "message", "message": f"Quarry Hill {lib}", "site": {"lat": 1.5}}) + "\n"
    "ERROR in stack: boom\n", encoding="utf-8")
job = Job(tool="fakeproc", root=str(lib), log_path=str(logs), status="failed", exit_code=4,
          started=(dt.datetime.now() - dt.timedelta(minutes=5)).isoformat(timespec="seconds"),
          site_name="Back Garden", extra="--site 12.3456,-65.4321",
          config={"general": {"site_lat": 12.3456, "site_lon": -65.4321}},
          argv=["python", "-m", "fakeproc", "run", "--root", str(lib), "--site-name", "Back Garden"],
          sessions={"M42": str(new.parent), "M42 target": str(target)}, title=f"fakeproc: run - {lib.name}")
tool = Tool("fakeproc", tools_dir / "fakeproc", "fakeproc", None, info={"version": "1.2.3"})
out = base / "out"
made = bundle.make_bundle(job, {"fakeproc": tool}, tools_dir, str(lib), folder=out)
with zipfile.ZipFile(made.path) as z:
    files = {n: z.read(n).decode("utf-8") for n in z.namelist()}
everything = "\n".join(files) + "\n".join(files.values())
print("     inside:", list(files))
check({"README.txt", "versions.json", "job.json", "log.txt", "settings/run-config.json",
       "settings/fakeproc_settings.json"} <= set(files), "the log, job, settings and versions are in")
reports = [n for n in files if n.startswith("reports/")]
check(len(reports) == 1 and json.loads(files[reports[0]])["frames"] == 12,
      "this run's report is in, once, and an older run's is not")
v = json.loads(files["versions.json"])
check(v["tools"]["fakeproc"]["version"] == "1.2.3" and v["astrocore"] == "9.9" and v["astroproc"]
      and v["astroproc_python"], "tool, astrocore, AstroProc and Python versions")
gone(everything, [str(base), str(lib), lib.name, str(Path.home()), "Quarry Hill", "Back Garden", "47.61", "122.33", "12.34",
                  "65.43", "33.77", "America/Los_Angeles"], "no path, site name, coordinate or time zone anywhere")
check("ERROR in stack: boom" in files["log.txt"] and "<library>" in files["log.txt"], "the log still reads")
check(json.loads(files["settings/fakeproc_settings.json"])["stack"] == {"keep": 0.5}, "ordinary settings stay")
check(not any("gear" in n or "astro_site" in n for n in files), "neither the gear file nor the site file is in")
again = bundle.make_bundle(job, {"fakeproc": tool}, tools_dir, str(lib), folder=out,
                           now=dt.datetime(2026, 1, 1))
third = bundle.make_bundle(job, {"fakeproc": tool}, tools_dir, str(lib), folder=out,
                           now=dt.datetime(2026, 1, 1))
check(again.path != third.path and again.path.exists() and third.path.exists()
      and not list(out.glob("*.tmp")), "an earlier bundle is never overwritten")

bare = bundle.make_bundle(Job(tool="gone", log_path=str(base / "nowhere.txt")), {}, base / "none", "", folder=out)
check(set(bare.files) == {"README.txt", "versions.json", "job.json"} and len(bare.notes) == 2,
      "a run with no log, tool or report still bundles, and says what is missing")

big = base / "big.txt"
line = f"frame at {lib} 47.6123, -122.3345\n"
big.write_text(line * (bundle.MAX_LOG // len(line) + 5000), encoding="utf-8")
cut = bundle._read_log(big)
check(len(cut) < bundle.MAX_LOG + 200 and "bytes left out" in cut
      and all(x == line.strip() or x.startswith("...") for x in cut.splitlines()),
      "a huge log keeps whole lines from its start and end")

# ---------------------------------------------------------------- the buttons (real Qt)
try:
    from PySide6.QtWidgets import QApplication
except ImportError:
    print("SKIP: PySide6 is not installed (the buttons)")
else:
    from astrogui.ui.common import OPENED
    from astrogui.ui.main_window import MainWindow

    app = QApplication.instance() or QApplication(sys.argv)

    def wait(pred, timeout=120.0):
        t0 = time.time()
        while time.time() - t0 < timeout:
            app.processEvents()
            if pred():
                return True
            time.sleep(0.02)
        return False

    ui_lib = base / "UI Library"
    ui_tools = base / "ui" / "_tools"
    (ui_lib / "M42 - Great Orion Nebula").mkdir(parents=True)
    ui_tools.mkdir(parents=True)
    shutil.copytree(HERE / "fake_tools" / "fakeproc", ui_tools / "fakeproc")
    (Path(os.environ["ASTROGUI_HOME"]) / "settings.json").write_text(
        json.dumps({"tools_dir": str(ui_tools), "library": str(ui_lib)}))
    w = MainWindow()
    w.show()
    check(wait(lambda: bool(w.tools) and not w._loading), "window opens")
    check(not w.progress.report_btn.isVisible() and not w.queue_panel.report_btn.isEnabled(),
          "no run yet: no Bug report to press")
    w.queue.add(Job(tool="fakeproc", command="run", root=str(ui_lib)), start=True)
    check(wait(lambda: w.queue.jobs and w.queue.jobs[-1].finished and w.queue.running_job is None),
          "a run finishes")
    app.processEvents()
    folder = Path(os.environ["ASTROGUI_HOME"]) / "bug_reports"
    check(w.progress.report_btn.isVisible() and w.progress.report_btn.isEnabled(), "Bug report beside the log")
    w.progress.report_btn.click()
    app.processEvents()
    zips = list(folder.glob("*.zip"))
    # Windows and macOS show the zip itself (a command list, recorded as its repr, which doubles Windows'
    # backslashes, so only the file name can be looked for); Linux opens the folder it is in.
    check(len(zips) == 1 and any(zips[0].name in o or str(folder) in o for o in OPENED),
          "one click: the zip is made and shown")
    check(w.message_box is not None and "Look through it" in w.message_box.text(), "it says to look before sharing")
    if zips:
        with zipfile.ZipFile(zips[0]) as z:
            text = "\n".join(z.read(n).decode("utf-8") for n in z.namelist())
        gone(text, [str(ui_lib), str(base)], "the real run's bundle holds no path")
    w.message_box.close()
    w.queue_panel.tree.topLevelItem(0).setSelected(True)
    app.processEvents()
    check(w.queue_panel.report_btn.isEnabled(), "Bug report in the Queue tab")
    w.queue_panel.report_btn.click()
    app.processEvents()
    check(len(list(folder.glob("*.zip"))) == 2, "the Queue tab's button makes one too")
    w.message_box.close()
    w.close()
    app.processEvents()

shutil.rmtree(base, ignore_errors=True)
print(("ALL OK" if not fails else f"{len(fails)} FAILED: {fails}"))
sys.exit(1 if fails else 0)
