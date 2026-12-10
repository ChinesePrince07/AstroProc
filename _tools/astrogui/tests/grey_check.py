"""What doesn't apply is greyed with a reason, not hidden: the Run tab's controls follow the tool's own
`info` and `--help`, a tool that can't run leaves nothing behind, run actions are off while a run goes,
and the Settings, Gear, Site and Planner tabs grey what has nothing to act on.

    python tests/grey_check.py

Real Qt (offscreen); skipped when PySide6 isn't installed.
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
os.environ.pop("ASTRO_SITE", None)
os.environ.pop("ASTRO_GEAR", None)
try:
    from PySide6.QtWidgets import QApplication, QCheckBox, QPushButton
except ImportError:
    print("SKIP: PySide6 is not installed")
    sys.exit(0)

fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


app = QApplication.instance() or QApplication(sys.argv)


def wait(pred, timeout=60):
    t0 = time.time()
    while time.time() - t0 < timeout:
        app.processEvents()
        if pred():
            return True
        time.sleep(0.02)
    return False


def greyed(w, *words):
    """Off, still shown (not hidden), with a one-line reason on hover that says `words`."""
    tip = w.toolTip()
    return not w.isEnabled() and not w.isHidden() and tip and "\n" not in tip and all(x in tip for x in words)


from astrogui.ui.common import set_applies  # noqa: E402

# ---------------------------------------------------------------- the helper
b = QPushButton("x")
b.show()
inner = QCheckBox("y", b)
b.setToolTip("own")
inner.setToolTip("inner own")
set_applies(b, False, "why not")
set_applies(b, False, "another why")
check(greyed(b, "another why") and inner.toolTip() == "another why", "greyed: the reason on it and what is in it")
set_applies(b, True)
check(b.isEnabled() and b.toolTip() == "own" and inner.toolTip() == "inner own", "applies again: tooltips come back")

# ---------------------------------------------------------------- the window, with a tool and one that can't run
lib = Path(tempfile.mkdtemp(prefix="lib_")) / "Astrophotography"
tools_dir = lib / "_tools"
shutil.copytree(HERE / "fake_tools" / "fakeproc", tools_dir / "fakeproc")
shutil.copytree(HERE.parents[1] / "astrocore", tools_dir / "astrocore",
                ignore=shutil.ignore_patterns("__pycache__", ".venv", "tests"))
broken = tools_dir / "brokenproc" / "brokenproc"
broken.mkdir(parents=True)
(broken / "__init__.py").write_text("", encoding="utf-8")
(broken / "__main__.py").write_text("raise SystemExit('missing a library')\n", encoding="utf-8")
(Path(os.environ["ASTROGUI_HOME"]) / "settings.json").write_text(
    json.dumps({"tools_dir": str(tools_dir), "library": str(lib)}), encoding="utf-8")

from astrogui.core.jobs import Job  # noqa: E402
from astrogui.ui.main_window import MainWindow  # noqa: E402

w = MainWindow()
w.show()
check(wait(lambda: w.tools and not w._loading), "tools discovered")
names = list(w.tools)
check({"fakeproc", "brokenproc"} <= set(names) and not w.tools["brokenproc"].ok, f"a good tool and a broken one {names}")
rp, sp = w.run_panel, w.settings_panel
settings_tab = w.tabs.indexOf(sp)


def select(name):
    w.tool_list.setCurrentRow(names.index(name))
    app.processEvents()


def fields():
    return [f.spec.flag for f in rp._fields]


select("fakeproc")
check(rp.run_btn.isEnabled() and rp.review_cb.isEnabled() and rp.choose_btn.isEnabled() and rp.workers.isEnabled()
      and rp.gear_row.isEnabled() and rp.site_row.isEnabled() and rp.other_row.isEnabled()
      and rp.start_box.isEnabled(), "fakeproc run: everything it takes is on")
check(greyed(rp.setup_btn, "nothing to set up") or greyed(rp.setup_btn, "already") or rp.setup_btn.isEnabled(),
      "set up environment is on, or says why not")
review_tip = rp.review_cb.toolTip()
check(rp.workers.toolTip() == "Fake items processed in parallel (each needs about 1 MB).",
      f"Workers says what a worker is for this tool, from its --help, not deep-sky's ({rp.workers.toolTip()!r})")
rp.review_cb.setChecked(True)
check(rp.build_job().review, "review asked for")

rp.one_radio.setChecked(True)
rp.stage_box.setCurrentIndex(rp.stage_box.findText("stack"))
check(greyed(rp.review_cb, "All stages only"), f"one stage: no pausing ({rp.review_cb.toolTip()})")
check(greyed(rp.start_box, "All stages"), "one stage: no start stage")
check(not rp.build_job().review, "a greyed tick doesn't reach the run")

rp.other_radio.setChecked(True)             # plan: no gear, site, workers, overwrite or Choose
check(greyed(rp.gear_row, "Plan a night", "gear setup") and greyed(rp.gear_box, "gear setup"), "plan takes no gear setup")
check(greyed(rp.site_row, "Plan a night", "site") and greyed(rp.workers, "workers") and greyed(rp.overwrite_cb, "overwrite"),
      "plan takes no site, workers or overwrite")
check("deep-sky" not in rp.workers.toolTip(), "greyed Workers gives the reason, not a deep-sky note")
check(greyed(rp.choose_btn, "nothing to tick"), "plan has nothing to choose")
check(not rp.build_job().gear_setup and not rp.build_job().site_name, "greyed gear and site aren't sent")

rp.all_radio.setChecked(True)
check(rp.workers.isEnabled() and rp.workers.toolTip().startswith("Fake items processed in parallel"),
      f"back on run, Workers gets the tool's own help again ({rp.workers.toolTip()!r})")
check(rp.review_cb.isEnabled() and rp.review_cb.toolTip() == review_tip and rp.gear_row.isEnabled()
      and "Gear tab" in rp.gear_box.toolTip(), "back to All stages: on again, with their own tooltips")
rp.extra.setText("--set a.b=1")

# a tool that can't run: nothing of the last tool stays, and the form is greyed with the reason
select("brokenproc")
check(greyed(rp.form_box, "can't run yet") and greyed(rp.run_btn, "can't run yet"), "broken tool: form greyed")
check(fields() == [] and rp.stage_box.count() == 0 and rp.other_box.count() == 0 and not rp.extra.text()
      and not rp.cmd.text(), f"nothing of the last tool is left ({fields()}, {rp.extra.text()!r})")
check(not w.tabs.isTabEnabled(settings_tab) and "can't run" in w.tabs.tabToolTip(settings_tab),
      "the Settings tab is greyed, with the reason")
select("fakeproc")
check(rp.form_box.isEnabled() and rp.run_btn.isEnabled() and "--target" in fields() and rp.extra.text() == "--set a.b=1"
      and w.tabs.isTabEnabled(settings_tab) and not w.tabs.tabToolTip(settings_tab),
      "back to the good tool: on again, its choices kept")

# a tool without the optional things
t = w.tools["fakeproc"]
bare = type(t)(**{**t.__dict__, "name": "bareproc"}) if hasattr(t, "__dataclass_fields__") else None
if bare is not None:
    bare.info = {**t.info, "stages": ["inventory"], "review_points": [], "settings": [], "extra_commands": [],
                 "choose": None, "commands": ["run"]}
    bare.options = {"run": []}
    bare.commands = ["run"]
    rp.set_tool(bare)
    sp.set_tool(bare)
    app.processEvents()
    check(greyed(rp.other_row, "nothing to run outside"), "no extra commands: Other greyed")
    check(greyed(rp.one_radio, "single stage"), "no stage commands: One stage greyed")
    check(greyed(rp.review_cb, "no review points"), "no --review: the tick greyed")
    check(greyed(rp.edit_btn, "no settings"), "no settings: Edit settings greyed")
    check(greyed(rp.opt_group, "no options"), "no options: the box greyed")
    check(all(greyed(x, "no settings") for x in (sp.save_btn, sp.saveas_btn, sp.delete_btn, sp.profile_box)),
          "Settings tab buttons say there is nothing to edit")
    select("brokenproc")
    select("fakeproc")
else:
    check(False, "Tool is a dataclass")

# Settings buttons
check(greyed(sp.delete_btn, "you saved") and greyed(sp.revert_btn, "no unsaved"), "defaults: no Delete, no Revert")
ed = sp._editors["stack.sigma"]
ed.setText("2.5")
ed.editingFinished.emit()
check(sp.revert_btn.isEnabled() and "Throw away" in sp.revert_btn.toolTip(), "an edit: Revert on")
sp.revert()
check(greyed(sp.revert_btn, "no unsaved"), "reverted: off again")

# run actions while a run is going
q = w.queue
rp.root.setText(str(lib))
rp.review_cb.setChecked(True)               # pauses, so there is a time with no run afterwards
rp.run_btn.click()
check(q.running_job is not None and greyed(rp.run_btn, "A run is going", "Add to queue") and rp.queue_btn.isEnabled(),
      "running: Run now greyed, Add to queue on")
check(greyed(rp.setup_btn), "running: Set up environment greyed")
select("brokenproc")
check(greyed(rp.run_btn, "can't run yet"), "running, broken tool: its own reason")
select("fakeproc")
check(greyed(rp.run_btn, "A run is going"), "still greyed after changing tools")
check(wait(lambda: q.jobs[-1].status == "paused" and q.running_job is None), "the run paused")
check(wait(lambda: rp.run_btn.isEnabled(), 10), "run finished: Run now on again")

# queue panel buttons
qp = w.queue_panel
qp.refresh()
qp.tree.clearSelection()
qp._buttons()
check(greyed(qp.now_btn, "Select a run") and greyed(qp.remove_btn, "Select a run"), "queue: nothing selected")
q.add(Job(tool="fakeproc", command="run", root=str(lib)))
qp.refresh()
from PySide6.QtCore import Qt  # noqa: E402

qp.tree.setCurrentItem(next(it for it in (qp.tree.topLevelItem(i) for i in range(qp.tree.topLevelItemCount()))
                            if it.data(0, Qt.ItemDataRole.UserRole) == q.jobs[-1].id))
app.processEvents()
check(qp.now_btn.isEnabled() and greyed(qp.retry_btn, "finished"), "queue: a queued run")

# the Settings tab stays where you are
w.tabs.setCurrentWidget(sp)
select("brokenproc")
check(w.tabs.currentWidget() is sp and w.tabs.isTabEnabled(settings_tab), "showing Settings: not pulled away")
w.tabs.setCurrentWidget(rp)
check(not w.tabs.isTabEnabled(settings_tab), "greyed once you leave")
select("fakeproc")

# ---------------------------------------------------------------- Gear
g = w.gear_panel
g.set_tools_dir(str(tools_dir), str(lib))
check(g.mod is not None, "gear library loaded")
g.gear.update(cameras=[{"name": "Cam", "kind": "dslr"}],
              optics=[{"name": "Scope", "kind": "telescope", "focal_mm": 1000},
                      {"name": "Lens", "kind": "lens", "focal_mm": 200}],
              accessories=[{"name": "Wheel", "kind": "filter_wheel"}], filters=[{"name": "Red", "kind": "other"}],
              setups=[{"name": "Bare"}])
sets = g.editors["setups"] if hasattr(g, "editors") else None
if sets is None:
    from astrogui.ui.gear_panel import PartEditor
    sets = next(e for e in g.findChildren(PartEditor) if e.part == "setups")
optics = next(e for e in g.findChildren(type(sets)) if e.part == "optics")
sets.refresh(select="Bare")
lock, wheel = sets.widgets["locked"], sets.widgets["wheel"]
check(greyed(lock, "camera first"), "no camera: Lock greyed")
check(greyed(wheel, "no filter wheel"), "no wheel in the setup: the wheel list greyed")
sets.widgets["camera"].setCurrentIndex(sets.widgets["camera"].findText("Cam"))
sets.widgets["optic"].setCurrentIndex(sets.widgets["optic"].findText("Scope"))
check(lock.isEnabled(), "camera and telescope: Lock on")
sets.widgets["optic"].setCurrentIndex(sets.widgets["optic"].findText("Lens"))
check(greyed(lock, "telescope setups"), "a lens: Lock greyed")
sets.widgets["accessories"].item(0).setCheckState(sets.widgets["accessories"].item(0).checkState().__class__.Checked)
check(wheel.isEnabled(), "the wheel ticked under Accessories: the list on")
optics.refresh(select="Scope")
check(greyed(optics.widgets["focal_min_mm"], "zoom"), "a telescope: no zoom range")
optics.refresh(select="Lens")
check(optics.widgets["focal_min_mm"].isEnabled(), "a lens: zoom range on")
accs = next(e for e in g.findChildren(type(sets)) if e.part == "mounts")
accs.refresh()
check(greyed(accs.del_btn, "Nothing selected"), "an empty list: Remove greyed")
g.dirty = False

# ---------------------------------------------------------------- Site
s = w.site_panel
s.set_tools_dir(str(tools_dir))
check(greyed(s.lock_btn, "name") and greyed(s.save_btn, "no unsaved") and greyed(s.up_btn, "top"),
      "an empty site: Lock, Save and Move up say why not")
s.edits["name"].setText("Greenwich")
check(s.lock_btn.isEnabled() and s.save_btn.isEnabled(), "named: on")
s.dirty = False

# ---------------------------------------------------------------- Planner
pp = w.planner_panel
check(all(greyed(x, "target first") for x in (pp.plan_btn, pp.plan_save, pp.plan_frame, pp.f_go, pp.f_save)),
      "no target: Plan, Frame and Save greyed")
check(greyed(pp.slider, "At one time"), "the slider says how to turn it on")
pp.target.setText("M 42")
check(pp.plan_btn.isEnabled() and pp.plan_save.isEnabled() and pp.plan_frame.isEnabled() and greyed(pp.f_go),
      "a target typed: that view's buttons on")
pp.f_target.setText("M 42")
pp._frame_busy(True)
check(greyed(pp.f_go, "being made") and pp.f_save.isEnabled(), "framing: Frame greyed meanwhile")
pp._frame_busy(False)
check(pp.f_go.isEnabled(), "framed: on again")
pp.views.setCurrentIndex(1)
pp._apply_site(False)
check([pp.views.isTabEnabled(i) for i in range(4)] == [False, False, False, True] and pp.views.currentIndex() == 3
      and all("Site tab" in pp.views.tabToolTip(i) for i in range(3)),
      "no site: the views that need one are greyed with the reason, Framing is open")
pp._apply_site(True)
check(all(pp.views.isTabEnabled(i) and not pp.views.tabToolTip(i) for i in range(4)) and pp.views.currentIndex() == 1,
      "site set: all on, back on the view you were on")

wait(lambda: q.running_job is None, 30)
w.gear_panel.dirty = w.site_panel.dirty = False
w.close()
print("\nFAILED: " + "; ".join(fails) if fails else "\nALL OK")
sys.exit(1 if fails else 0)
