"""The Gear tab with real Qt (offscreen) and the real astrocore.gear: add gear from the built-in
list and custom, build setups, rename, save, reload, and see a tool run told where the file is.

    python tests/gear_check.py [TOOLS_DIR] [SCREENSHOT_DIR]

TOOLS_DIR holds astrocore (default: the _tools folder this AstroProc is in). Prints SKIP and exits
0 when PySide6 isn't installed.
"""
import json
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
os.environ.pop("ASTRO_GEAR", None)

try:
    from PySide6.QtWidgets import QApplication, QMessageBox
except ImportError:
    print("SKIP: PySide6 is not installed")
    sys.exit(0)

from astrogui.core.discovery import child_env  # noqa: E402
from astrogui.ui.gear_panel import GearPanel  # noqa: E402

fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


app = QApplication.instance() or QApplication(sys.argv)
src = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE.parents[1]
shots = Path(sys.argv[2]) if len(sys.argv) > 2 else None
tools = Path(tempfile.mkdtemp(prefix="tools_")) / "_tools"
shutil.copytree(src / "astrocore", tools / "astrocore", ignore=shutil.ignore_patterns("__pycache__", ".venv", "tests"))
answers = []
QMessageBox.warning = staticmethod(lambda *a, **k: answers.append(a[2]) or QMessageBox.StandardButton.Ok)
QMessageBox.information = staticmethod(lambda *a, **k: answers.append(a[2]) or QMessageBox.StandardButton.Ok)
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)

p = GearPanel()
p.resize(1100, 700)
p.show()
p.set_tools_dir(str(tools))
app.processEvents()
check(p.mod is not None, "astrocore.gear loaded from the tools folder")
check(p.path == tools / "astro_gear.json", "gear file is astro_gear.json in the tools folder")
check(child_env().get("ASTRO_GEAR") == str(tools / "astro_gear.json"), "tool runs are told where the gear file is")

cams, opts, accs, mnts, sets = (p.editors[k] for k in ("cameras", "optics", "accessories", "mounts", "setups"))
flts = p.editors["filters"]
check(cams.db_combo.count() > 100, f"built-in camera list ({cams.db_combo.count()})")
cams.db_combo.setEditText("Canon EOS 4000D")
cams.add_from_db()
cams.db_combo.setEditText("Canon EOS 20D")
cams.add_from_db()
check([c["name"] for c in p.gear["cameras"]] == ["Canon EOS 4000D", "Canon EOS 20D"], "cameras added from the list")
check(cams.derived.text().startswith("pixel 6.42"), "camera numbers shown: " + cams.derived.text())
check("dpreview" in cams.source.text(), "camera source shown")
opts.db_combo.setEditText("starmax 90")             # partial text with one match
opts.add_from_db()
check(p.gear["optics"] and p.gear["optics"][0]["focal_mm"] == 1250, "telescope added by part of its name")
opts.add_custom()
opts.widgets["name"].setText("200 mm lens")
opts.widgets["name"].editingFinished.emit()
opts.widgets["kind"].setCurrentIndex(opts.widgets["kind"].findData("lens"))      # by the stored value (the list shows words)
opts.widgets["focal_mm"].setValue(200)
opts.widgets["f_number"].setValue(2.8)
o = p.gear["optics"][1]
check(o == {"name": "200 mm lens", "kind": "lens", "focal_mm": 200.0, "f_number": 2.8}, f"custom lens typed in: {o}")
accs.add_custom()
accs.widgets["name"].setText("Reducer 0.64x")
accs.widgets["name"].editingFinished.emit()
accs.widgets["factor"].setValue(0.64)
mnts.db_combo.setEditText("Sky-Watcher EQ6-R Pro")
mnts.add_from_db()

p.tabs.setCurrentWidget(sets)
sets.add_custom()
sets.widgets["name"].setText("Mak")
sets.widgets["name"].editingFinished.emit()
sets.widgets["mount"].setCurrentText("Sky-Watcher EQ6-R Pro")
sets.widgets["locked"].setChecked(True)
check("1250 mm" in sets.derived.text() and "f/13.9" in sets.derived.text(), "setup numbers: " + sets.derived.text())
sets.duplicate()
sets.widgets["name"].setText("Mak reduced")
sets.widgets["name"].editingFinished.emit()
acc_list = sets.widgets["accessories"]
from PySide6.QtCore import Qt  # noqa: E402
acc_list.item(0).setCheckState(Qt.CheckState.Checked)
check("800 mm" in sets.derived.text(), "reducer applied: " + sets.derived.text())
sets.add_custom()
sets.widgets["name"].setText("20D lens")
sets.widgets["name"].editingFinished.emit()
sets.widgets["camera"].setCurrentText("Canon EOS 20D")
sets.widgets["optic"].setCurrentText("200 mm lens")
check(p.dirty and p.save_btn.isEnabled(), "unsaved changes shown")

# rename a camera: setups follow
p.tabs.setCurrentWidget(cams)
cams.list.setCurrentRow(0)
cams.widgets["name"].setText("My 4000D")
cams.widgets["name"].editingFinished.emit()
check(all(s["camera"] != "Canon EOS 4000D" for s in p.gear["setups"]), "renaming a camera updates its setups")
check(p.save(), "saved")
data = json.loads((tools / "astro_gear.json").read_text())
check([s["name"] for s in data["setups"]] == ["Mak", "Mak reduced", "20D lens"], "file has the setups")
check(data["setups"][0].get("locked") is True and "locked" not in data["setups"][1], "one locked setup per camera")

g = p.mod.load(p.path)
m = p.mod.match(g, "Canon EOS 4000D", None)
check(m and m.setup.name == "Mak", "a T-ring frame from the 4000D matches its locked setup")
m = p.mod.match(g, "Canon EOS 20D", 200)
check(m and m.setup.name == "20D lens", "a 200 mm frame from the 20D matches the lens setup")

# reorder the setups with the arrows
names = lambda: [x["name"] for x in p.gear["setups"]]       # noqa: E731
sets.list.setCurrentRow(0)
check(not sets.up_btn.isEnabled() and sets.down_btn.isEnabled(), "first setup: only the down arrow is on")
sets.down_btn.click()
check(names() == ["Mak reduced", "Mak", "20D lens"], "down moves the setup one place: %s" % names())
check(sets.current()["name"] == "Mak" and sets.list.currentRow() == 1, "the moved setup stays selected")
check(sets.up_btn.isEnabled() and sets.down_btn.isEnabled(), "a middle setup has both arrows")
check(p.dirty and p.save_btn.isEnabled(), "a move is an unsaved change")
sets.down_btn.click()
check(names() == ["Mak reduced", "20D lens", "Mak"] and not sets.down_btn.isEnabled(), "last setup: down arrow is off")
sets.down_btn.click()
check(names() == ["Mak reduced", "20D lens", "Mak"], "moving past the end does nothing")
sets.up_btn.click()
sets.up_btn.click()
check(names() == ["Mak", "Mak reduced", "20D lens"] and not p.dirty, "moving back leaves nothing unsaved")
sets.list.setCurrentRow(2)
sets.up_btn.click()
check(p.save(), "saved after a move")
data = json.loads((tools / "astro_gear.json").read_text())
check([x["name"] for x in data["setups"]] == ["Mak", "20D lens", "Mak reduced"], "the file keeps the new order")
check(data["setups"][0].get("locked") is True, "a move keeps the locked flag")
check([x["name"] for x in p.mod.load(p.path)["setups"]] == ["Mak", "20D lens", "Mak reduced"], "reloaded in the same order")
check(cams.up_btn is None, "other parts have no arrows")
sets.list.setCurrentRow(-1)
check(not sets.up_btn.isEnabled() and not sets.down_btn.isEnabled(), "nothing selected: both arrows off")

# the Run tab offers the setups in the file's order
(Path(os.environ["ASTROGUI_HOME"]) / "settings.json").write_text(json.dumps({"tools_dir": str(tools)}))
from astrogui.ui.main_window import MainWindow  # noqa: E402
mw = MainWindow()
mw._refresh_gear_choices()
picks = [mw.run_panel.gear_box.itemText(i) for i in range(mw.run_panel.gear_box.count())]
check(picks[1:] == ["Mak", "20D lens", "Mak reduced"], "the Run tab's pick list follows the file order: %s" % picks)
mw.close()

# filters: from the built-in list and custom, in a setup, renamed, removed
check("Filters" in [p.tabs.tabText(i) for i in range(p.tabs.count())], "a Filters tab")
check(flts.db_combo.count() >= 16, f"built-in filter list ({flts.db_combo.count()})")
flts.db_combo.setEditText("Baader Solar Continuum 1.25")
flts.add_from_db()
flts.db_combo.setEditText("Baader AstroSolar Safety Film")
flts.add_from_db()
flts.db_combo.setEditText("Baader IR-Pass")
flts.add_from_db()
names_f = [f["name"] for f in p.gear["filters"]]
check(len(names_f) == 3 and names_f[0].startswith("Baader Solar Continuum"), f"filters added from the list: {names_f}")
flts.list.setCurrentRow(0)
check(flts.widgets["kind"].currentData() == "continuum" and flts.widgets["centre_nm"].value() == 540,
      "filter form shows kind and centre")
check("5400 Å" in flts.derived.text() or "540 nm = 5400 Å" in flts.derived.text(), "solar filter also in Å: " + flts.derived.text())
flts.list.setCurrentRow(1)
check("OD 5" in flts.derived.text() and "0.001" in flts.derived.text(), "film's density and share: " + flts.derived.text())
check("Å" not in flts.derived.text(), "no Å for a film with no band")
check(flts.source.text().startswith("Numbers from"), "filter source shown")
flts.list.setCurrentRow(2)
check(flts.widgets["range_nm"].pair[0].value() == 685 and flts.widgets["range_nm"].pair[1].value() == 0
      and "and longer" in flts.derived.text(), "IR-pass 'everything above' shown: " + flts.derived.text())
flts.widgets["range_nm"].pair[1].setValue(900)
check(p.gear["filters"][2]["range_nm"] == [685.0, 900.0], "range edited to a closed band")
flts.widgets["range_nm"].pair[1].setValue(0)
check(p.gear["filters"][2]["range_nm"] == [685.0, None], "longest 0 stored as open-ended")
flts.add_custom()
flts.widgets["name"].setText("My Ha")
flts.widgets["name"].editingFinished.emit()
flts.widgets["kind"].setCurrentIndex(flts.widgets["kind"].findData("h-alpha"))      # by the stored value (the list shows words)
flts.widgets["centre_nm"].setValue(656.3)
flts.widgets["bandwidth_nm"].setValue(7)
flts.widgets["medium"].setCurrentIndex(flts.widgets["medium"].findData("glass"))      # by the stored value (the list shows words)
flts.widgets["medium"].setCurrentIndex(flts.widgets["medium"].findData(""))      # by the stored value (the list shows words)
mine = p.gear["filters"][3]
check(mine == {"name": "My Ha", "kind": "h-alpha", "centre_nm": 656.3, "bandwidth_nm": 7.0}, f"custom filter typed in: {mine}")
check("6563 Å" in flts.derived.text(), "custom Ha in Å: " + flts.derived.text())
check({"adc", "filter_wheel", "extension"} <= {accs.widgets["kind"].itemData(i) for i in range(accs.widgets["kind"].count())},
      "accessory types include adc, filter wheel, extension")

p.tabs.setCurrentWidget(sets)
sets.list.setCurrentRow(0)                     # Mak
fl, wh = sets.widgets["filters"], sets.widgets["wheel"]
check(fl.count() == 4 and wh.count() == 4, "a setup lists every filter twice: in the path, on the wheel")
fl.item(1).setCheckState(Qt.CheckState.Checked)
check(p.gear["setups"][0]["filters"] == [names_f[1]], "filter put in the light path")
check(names_f[1] in sets.derived.text() or "filter" in sets.derived.text(), "setup description names the filter: " + sets.derived.text())
wh.item(0).setCheckState(Qt.CheckState.Checked)
wh.item(2).setCheckState(Qt.CheckState.Checked)
check(p.gear["setups"][0]["wheel"] == [names_f[0], names_f[2]], "filters put on the wheel")
wh.item(1).setCheckState(Qt.CheckState.Checked)                   # already always in the path
check(names_f[1] not in p.gear["setups"][0].get("filters", []) and names_f[1] in p.gear["setups"][0]["wheel"],
      "a filter cannot be in the path and on the wheel")
check(fl.item(1).checkState() == Qt.CheckState.Unchecked, "the path list unticks it")
check(not p.mod.validate(p.gear), "setup with filters validates: " + str(p.mod.validate(p.gear)))
g1 = p.mod.resolve(p.gear, p.gear["setups"][0])
check(g1 is not None and len(g1.wheel) == 3 and not g1.filters, "resolve gives the wheel")
fl.item(3).setCheckState(Qt.CheckState.Checked)
g1 = p.mod.resolve(p.gear, p.gear["setups"][0])
check(g1.light == "h-alpha", f"my Ha filter in the path makes the light h-alpha: {g1.light}")

# rename and remove keep the setups pointing at real filters
p.tabs.setCurrentWidget(flts)
flts.list.setCurrentRow(0)
flts.widgets["name"].setText("Continuum 540")
flts.widgets["name"].editingFinished.emit()
check(p.gear["setups"][0]["wheel"][0] == "Continuum 540", "renaming a filter updates the setup's wheel")
check(p.used_by("filters", "Continuum 540") == ["Mak"], "a filter in use is reported")
flts.list.setCurrentRow(3)
flts.remove()
check("My Ha" not in str(p.gear["setups"][0]) and "filters" not in p.gear["setups"][0], "removing a filter takes it out of setups")
check("1 filters" not in p.status.text() and "3 filters" in p.status.text(), "status counts filters: " + p.status.text())
check(not p.mod.validate(p.gear), "valid after the removal")
check(p.save(), "saved with filters")
data = json.loads((tools / "astro_gear.json").read_text())
check(len(data["filters"]) == 3 and data["setups"][0]["wheel"] == ["Continuum 540", names_f[1], names_f[2]] or
      set(data["setups"][0]["wheel"]) == {"Continuum 540", names_f[1], names_f[2]}, "file has the filters and the wheel")
check(len(p.mod.load(p.path)["filters"]) == 3, "reloaded with the filters")

# a setup that can't be saved
sets.add_custom()
sets.widgets["optic"].setCurrentIndex(-1)
check("To fix" in p.problems.text(), "problems listed before saving: " + p.problems.text()[:80])
check(not p.save() and answers, "save refused with the reasons")
p.revert()
check(len(p.gear["setups"]) == 3 and not p.dirty, "revert reloads the file")
if shots:
    shots.mkdir(parents=True, exist_ok=True)
    p.tabs.setCurrentWidget(sets)
    sets.list.setCurrentRow(1)
    for _ in range(5):
        app.processEvents()
        time.sleep(0.05)
    p.grab().save(str(shots / "gear_setups.png"))
    p.tabs.setCurrentWidget(cams)
    for _ in range(5):
        app.processEvents()
    p.grab().save(str(shots / "gear_cameras.png"))
print("FAILED: " + "; ".join(fails) if fails else "ALL OK")
sys.exit(1 if fails else 0)
