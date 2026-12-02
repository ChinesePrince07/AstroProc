"""The Site tab with the real astrocore.site: a new site typed in and saved, bad values refused,
revert, the unsaved-changes question, and tool runs told where the file is.

    python tests/site_check.py [TOOLS_DIR]

TOOLS_DIR holds astrocore (default: the _tools folder this AstroProc is in). Uses real Qt
(offscreen) when PySide6 is installed, else the PySide6 stand-in (tests/qtstub).
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["ASTROGUI_HOME"] = tempfile.mkdtemp(prefix="astrogui_home_")
os.environ["ASTROGUI_NO_OPEN"] = "1"
os.environ.pop("ASTRO_SITE", None)
try:
    import PySide6.QtWidgets  # noqa: F401
    REAL = True
except ImportError:
    sys.path.insert(0, str(HERE / "qtstub"))
    REAL = False
sys.path.insert(0, str(HERE.parent))

from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from astrogui.core.discovery import child_env  # noqa: E402
from astrogui.ui.site_panel import SitePanel  # noqa: E402

fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


print("Qt:", "real (offscreen)" if REAL else "stand-in")
app = QApplication.instance() or QApplication(sys.argv)
src = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE.parents[1]
tools = Path(tempfile.mkdtemp(prefix="tools_")) / "_tools"
shutil.copytree(src / "astrocore", tools / "astrocore", ignore=shutil.ignore_patterns("__pycache__", ".venv", "tests"))
warnings, answer = [], {"r": QMessageBox.StandardButton.Discard}
QMessageBox.warning = staticmethod(lambda *a, **k: warnings.append(a[2]) or QMessageBox.StandardButton.Ok)
QMessageBox.question = staticmethod(lambda *a, **k: answer["r"])

p = SitePanel()
p.set_tools_dir(str(tools))
f = tools / "astro_site.json"
check(p.mod is not None, "astrocore.site loaded from the tools folder")
check(p.path == f, "site file is astro_site.json in the tools folder")
check(child_env().get("ASTRO_SITE") == str(f), "tool runs are told where the site file is")
check("nothing saved yet" in p.title.text() and not p.dirty, "no file yet: an empty form, nothing to save")
check(not p.save_btn.isEnabled(), "Save is off until something changes")

# a site typed in
for k, v in {"name": "Test site", "latitude": "51.48", "longitude": "0", "elevation_m": "45",
             "timezone": "Europe/London"}.items():
    p.edits[k].setText(v)
check(p.dirty and p.save_btn.isEnabled(), "edits mark the site unsaved")
check("51.4800, 0.0000, 45 m, Europe/London" in p.status.text(), f"status shows the site ({p.status.text()})")
check(p.save() and f.is_file(), "Save writes the file")
d = json.loads(f.read_text(encoding="utf-8"))["sites"][0]
check((d["latitude"], d["longitude"], d["elevation_m"], d["timezone"], d["name"])
      == (51.48, 0.0, 45.0, "Europe/London", "Test site"), f"saved as numbers ({d})")
check(not p.dirty and "nothing saved yet" not in p.title.text(), "saved: nothing unsaved, the file named")

# a tool reads it (any tool's config goes through astrocore.site.fill)
code = ("import sys; sys.path.insert(0, sys.argv[1]); from astrocore import site; "
        "sec = {'latitude': None, 'longitude': None, 'elevation_m': 0.0, 'timezone': 'local'}; "
        "site.fill(sec); print(sec['latitude'], sec['longitude'], sec['timezone'])")
out = subprocess.run([sys.executable, "-c", code, str(tools / "astrocore")], env=child_env(),
                     capture_output=True, text=True).stdout.split()
check(out == ["51.48", "0.0", "Europe/London"], f"a tool run reads the saved site ({out})")

# bad values are refused, the file stays as it was
before = f.read_text(encoding="utf-8")
p.edits["latitude"].setText("north")
check("not a number" in p.problems.text(), f"a word for a number is flagged ({p.problems.text()})")
check(not p.save() and warnings and f.read_text(encoding="utf-8") == before, "Save refuses it, the file unchanged")
p.edits["latitude"].setText("95")
check("outside -90 to 90" in p.problems.text(), "latitude out of range is flagged")
p.edits["latitude"].setText("")
check("go together" in p.problems.text(), "latitude without longitude is flagged")

# revert, and the question when closing with changes
p.revert()
check(p.edits["latitude"].text() == "51.48" and not p.dirty and not p.problems.text(), "Revert reloads the file")
p.edits["name"].setText("Somewhere else")
answer["r"] = QMessageBox.StandardButton.Cancel
check(not p.confirm_close(), "closing with changes: Cancel keeps the window open")
answer["r"] = QMessageBox.StandardButton.Discard
check(p.confirm_close() and f.read_text(encoding="utf-8") == before, "Discard closes without saving")

# clearing the site: an empty site is saved, tools then have none
p.revert()
for k in ("latitude", "longitude"):
    p.edits[k].setText("")
check(p.save() and json.loads(f.read_text(encoding="utf-8"))["sites"][0]["latitude"] is None,
      "a cleared site saves as no site")
check(p.status.text().startswith("no site set"), "status: no site set")

# several sites, one locked
p.revert()
for k, v in {"name": "Home", "latitude": "-35.28", "longitude": "149.13"}.items():
    p.edits[k].setText(v)
p.add_site()
for k, v in {"name": "Trip", "latitude": "-24.63", "longitude": "-70.40", "timezone": "America/Santiago"}.items():
    p.edits[k].setText(v)
check(len(p.sites) == 2 and p.cur == 1 and p.list.count() == 2, "Add site: a second, empty form to fill in")
p.toggle_lock()
check(p.list.item(1).text() == "Trip (locked)" and p.lock_btn.text() == "Unlock", "Lock to this site marks it")
check("locked: every tool uses Trip" in p.status.text(), f"status names the locked site ({p.status.text()})")
check(p.save(), "Save with two sites")
d = json.loads(f.read_text(encoding="utf-8"))
check([s["name"] for s in d["sites"]] == ["Home", "Trip"] and d["locked"] == "Trip", f"both saved, Trip locked ({d['locked']})")
code2 = ("import sys; sys.path.insert(0, sys.argv[1]); from astrocore import site; print(site.get()['name'])")
out = subprocess.run([sys.executable, "-c", code2, str(tools / "astrocore")], env=child_env(),
                     capture_output=True, text=True).stdout.split()
check(out == ["Trip"], f"a tool run uses the locked site ({out})")
p.edits["name"].setText("Atacama")
check(p.list.item(1).text() == "Atacama (locked)", "renaming the locked site keeps the lock")
p.edits["name"].setText("Home")
check("different" in p.problems.text(), f"a repeated name is flagged ({p.problems.text()})")
p.revert()
check(p.cur == 1 and p.up_btn.isEnabled() and not p.down_btn.isEnabled(), "arrows: Trip is last, so only up is on")
p.move_site(-1)
check([s["name"] for s in p.sites] == ["Trip", "Home"] and p.cur == 0 and p.locked == 0 and not p.up_btn.isEnabled(),
      "▲ moves Trip first, the lock and selection going with it")
p.move_site(-1)
check(p.cur == 0, "▲ at the top does nothing")
check(p.save() and [s["name"] for s in json.loads(f.read_text(encoding="utf-8"))["sites"]] == ["Trip", "Home"]
      and json.loads(f.read_text(encoding="utf-8"))["locked"] == "Trip", "the new order and the lock are saved")
p.move_site(1)
check([s["name"] for s in p.sites] == ["Home", "Trip"] and p.locked == 1 and p.dirty, "▼ moves it back")
p.revert()
p.toggle_lock()
check(p.locked is None and p.save() and json.loads(f.read_text(encoding="utf-8"))["locked"] is None, "Unlock saves")
p.remove_site()
check(len(p.sites) == 1 and p.save() and len(json.loads(f.read_text(encoding="utf-8"))["sites"]) == 1,
      "Remove site, then Save")

# a broken file: shown empty with a warning
f.write_text("{oops", encoding="utf-8")
warnings.clear()
p.load()
check(warnings and "could not be read" in warnings[0] and "(unreadable)" in p.title.text(), "a broken file is said so")

print("ALL OK" if not fails else f"{len(fails)} FAILED: " + "; ".join(fails))
sys.exit(1 if fails else 0)
