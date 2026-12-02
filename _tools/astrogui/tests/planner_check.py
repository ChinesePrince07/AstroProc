"""The Planner tab with real Qt (offscreen) and the real astroplan: start its live process, list
what's up, move the time slider, plan a target, list eclipses, and queue a save.

    python tests/planner_check.py [TOOLS_DIR] [SCREENSHOT_DIR]

TOOLS_DIR holds astroplan and astrocore (default: the _tools folder this AstroProc is in). Needs
PySide6 (AstroProc's .venv has it) and astroplan's packages in the Python that runs astroplan.
Prints SKIP and exits 0 when PySide6 isn't installed.
"""
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["ASTROGUI_HOME"] = tempfile.mkdtemp(prefix="astrogui_home_")
os.environ["ASTROGUI_NO_OPEN"] = "1"

try:
    from PySide6.QtWidgets import QApplication
except ImportError:
    print("SKIP: PySide6 is not installed")
    sys.exit(0)

from astrogui.core.discovery import discover  # noqa: E402
from astrogui.core.live import interactive  # noqa: E402
from astrogui.core.state import AppSettings  # noqa: E402
from astrogui.ui.planner_panel import PlannerPanel  # noqa: E402

fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


app = QApplication.instance() or QApplication(sys.argv)


def spin(pred, timeout=60):
    t0 = time.time()
    while time.time() - t0 < timeout:
        app.processEvents()
        if pred():
            return True
        time.sleep(0.02)
    return False


src = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE.parents[1]
shots = Path(sys.argv[2]) if len(sys.argv) > 2 else None
lib = Path(tempfile.mkdtemp(prefix="lib_")) / "Astrophotography"
tools_dir = lib / "_tools"
tools_dir.mkdir(parents=True)
for name in ("astroplan", "astrocore"):
    shutil.copytree(src / name, tools_dir / name, ignore=shutil.ignore_patterns("__pycache__", ".venv", "tests"))
venv = src / "astroplan" / ".venv"
overrides = {}
if venv.exists():                     # use astroplan's own Python (the copy has no .venv)
    py = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    overrides["astroplan"] = str(py)
tools = {t.name: t for t in discover(tools_dir, overrides, force=True)}
ap = tools.get("astroplan")
if ap is None or not ap.ok:
    print(f"SKIP: astroplan isn't ready here ({ap.error if ap else 'not found'}); set up its environment first")
    sys.exit(0)
check(True, "astroplan found and ready")
check(interactive(ap) == {"command": "serve", "protocol": "astroplan/1", "title": "Planner"}, "astroplan offers the Planner")
if fails:
    sys.exit(1)

config = {"site": {"latitude": 51.48, "longitude": 0.0, "elevation_m": 0, "timezone": "Europe/London"},
          "plan": {"check_planets": False}, "sky": {"eclipse_months": 0}}
# the gear comes from the shared gear file in the tools folder (AstroProc's Gear tab)
sys.path.insert(0, str(tools_dir / "astrocore"))
from astrocore import gear as G  # noqa: E402
g = G.empty()
g["cameras"] = [G.from_database("cameras", "Canon EOS 4000D")]
g["optics"] = [G.from_database("optics", "Orion StarMax 90mm Maksutov-Cassegrain"),
               {"name": "200 mm lens", "kind": "lens", "focal_mm": 200}]
g["setups"] = [{"name": "Mak", "camera": "Canon EOS 4000D", "optic": "Orion StarMax 90mm Maksutov-Cassegrain"},
               {"name": "200 mm lens", "camera": "Canon EOS 4000D", "optic": "200 mm lens"}]
G.save(g, tools_dir / "astro_gear.json")
os.environ.pop("ASTRO_GEAR", None)
from astrogui.core import gearlib  # noqa: E402
gearlib.use_tools_dir(tools_dir)        # as AstroProc does: tool runs are told where the gear file is
panel = PlannerPanel(AppSettings(), lambda tool: ("test profile", config, False, []))
panel.resize(1300, 850)
panel.show()
queued = []
panel.run_requested.connect(lambda job, now: queued.append(job))
panel.set_tools(tools, str(lib))
panel.offline.setChecked(True)          # no downloads in the test
panel.night.setDate(panel.night.date().fromString("2026-11-04", "yyyy-MM-dd"))
panel.activate()
check(spin(lambda: panel.sky_table.rowCount() > 20), "what's up: targets listed")
check(len(panel.gear_actions) == 2, "gear setups from the shared gear file")
names = [t["target"]["name"] for t in panel.sky["targets"]]
check(any("M 31" in n for n in names) and "Saturn" in names, "M 31 and Saturn are up on 2026-11-04")
check(panel.sky_table.rowCount() == panel.limit.value(), "the table shows the 'Targets listed' best")
check(panel.sky_map.path and Path(panel.sky_map.path).exists(), "sky map shown")
if shots:
    shots.mkdir(parents=True, exist_ok=True)
    spin(lambda: False, 0.5)
    panel.grab().save(str(shots / "planner_whats_up.png"))

# one time on the slider: 05:30, planets only
panel.kind_boxes["deep sky"].setChecked(False)
panel.kind_boxes["asteroid"].setChecked(False)
panel.kind_boxes["comet"].setChecked(False)
panel.at_time.setChecked(True)
a, _ = panel.night_dark
panel.slider.setValue(int(((a.replace(hour=5, minute=30) + __import__("datetime").timedelta(days=1)) - a)
                          .total_seconds() // 900))
check(spin(lambda: (panel.sky.get("time") or "").startswith("2026-11-05T05:30")), "the slider asks for 05:30")
names = [panel.sky_table.item(r, 1).text() for r in range(panel.sky_table.rowCount())]
check("Jupiter" in names and "Saturn" not in names, f"at 05:30 Jupiter is up and Saturn has set ({names})")
check(panel.sky_table.horizontalHeaderItem(5).text() == "Now", "column shows the altitude now")

# gear: only the Mak
panel.gear_actions[1].setChecked(False)
check(spin(lambda: panel.sky_table.rowCount() > 0 and all(
    panel.sky_table.item(r, 10).text().startswith("Mak") for r in range(panel.sky_table.rowCount()))
    and "Mak" in panel.gear_btn.text()), "gear choice limits the best setup to the Mak")

# plan the selected row
row = next(r for r in range(panel.sky_table.rowCount()) if panel.sky_table.item(r, 1).text() == "Jupiter")
panel.sky_table.selectRow(row)
panel._plan_selected()
check(spin(lambda: panel.nights_table.rowCount() == 14), "planning Jupiter fills 14 nights")
check("Jupiter" in panel.plan_text.toPlainText() and panel.field.path, "plan text and field chart")
if shots:
    spin(lambda: False, 0.5)
    panel.grab().save(str(shots / "planner_target.png"))

# completion
panel.target.setText("andro")
panel._request_names()
check(spin(lambda: any(n.startswith("M 31") for n in panel.names_model.stringList())), "typing 'andro' offers M 31")

# eclipses (offline: unconfirmed candidates)
panel.views.setCurrentIndex(2)
check(spin(lambda: panel.ecl_list.count() > 0), f"eclipses listed ({panel.ecl_list.count()})")
from astrogui.core.jobs import build_args  # noqa: E402

# framing (offline: no sky image, the chart with the fields and panels)
panel.target.setText("M 42")
panel.views.setCurrentIndex(3)
check(panel.f_target.text() == "M 42", "Framing takes the Target view's target")
check(spin(lambda: panel.f_all.path and panel.f_text.toPlainText().startswith("M 42")), "framing M 42 drawn")
check([panel.f_setup.itemText(i) for i in range(panel.f_setup.count())] == ["Best suited", "Mak", "200 mm lens"],
      "setups to frame with")
panel.f_setup.setCurrentIndex(2)
panel.f_panels.setCurrentText("2x2")
check(spin(lambda: panel.f_panels_table.rowCount() == 4 and "200 mm lens (chosen)" in panel.f_text.toPlainText()),
      "a 2x2 mosaic of the 200 mm lens")
panel.f_angle_box.setValue(40)
check(spin(lambda: "camera angle 40" in panel.f_text.toPlainText()), "turning the camera redraws")
# the busy bar under Frame: shown and the button greyed while a framing is made, gone when it is back
panel._request_frame()
check(panel.f_busy_box.isVisibleTo(panel) and not panel.f_go.isEnabled()
      and panel.f_busy_lab.text().startswith("Framing … "), "Frame shows the busy bar and greys the button")
check(spin(lambda: not panel.f_busy_box.isVisibleTo(panel) and panel.f_go.isEnabled()),
      "the busy bar goes when the framing is back")
panel._request_frame()
panel._request_frame()                       # asked again before the first came back: only the newest ends it
check(spin(lambda: not panel.f_busy_box.isVisibleTo(panel)) and not panel.pending, "two quick Frames end once")
if shots:
    spin(lambda: False, 0.5)
    panel.grab().save(str(shots / "planner_framing.png"))
panel._save("frame")
check(queued and queued[-1].command == "frame" and queued[-1].options["--angle"] == "40"
      and queued[-1].options["--gear"][0] == "200 mm lens" and queued[-1].options["--panels"] == "2x2",
      "Save queues astroplan frame")
fargs = build_args(queued[-1], ap, "cfg.json")
check(fargs[:3] == ["frame", "--root", str(lib)] and "--offline" in fargs, f"frame command line {fargs}")

# save to library: a queued ordinary run
panel.views.setCurrentIndex(0)
panel._save("sky")
check(queued and queued[-1].command == "sky" and queued[-1].options["--time"] == "05:30"
      and queued[-1].options["--gear"] == ["Mak"] and queued[-1].config == config, "Save queues astroplan sky")
args = build_args(queued[-1], ap, "cfg.json")
check(args[:3] == ["sky", "--root", str(lib)] and "--kind" in args and "--offline" in args, f"command line {args}")

# restart after a settings change, still answering
panel.settings_changed("astroplan")
check(spin(lambda: panel.status.text().startswith("Planner ready") or panel.status.text() == "Ready", 30),
      "restarts after a settings change")
panel.shutdown()
print()
print("ALL OK" if not fails else f"{len(fails)} FAILED: {fails}")
sys.exit(1 if fails else 0)
