"""Drives AstroProc's window logic with the PySide6 stand-in (tests/qtstub).

    python tests/ui_smoke.py [REAL_TOOLS_DIR]
"""
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "qtstub"))
sys.path.insert(0, str(HERE.parent))
os.environ["ASTROGUI_HOME"] = tempfile.mkdtemp(prefix="astrogui_home_")
os.environ["ASTROGUI_NO_OPEN"] = "1"           # don't open Explorer/Finder windows while testing

from PySide6._base import MESSAGES  # noqa: E402

fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


def wait(pred, timeout=60):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if pred():
            return True
        time.sleep(0.05)
    return False


lib = Path(tempfile.mkdtemp(prefix="lib_")) / "Astrophotography"
tools_dir = lib / "_tools"
tools_dir.mkdir(parents=True)
shutil.copytree(HERE / "fake_tools" / "fakeproc", tools_dir / "fakeproc")
if len(sys.argv) > 1:
    for d in Path(sys.argv[1]).iterdir():
        if d.is_dir():
            shutil.copytree(d, tools_dir / d.name, ignore=shutil.ignore_patterns("__pycache__", ".venv"))
(lib / "M42 - Great Orion Nebula").mkdir()
settings = Path(os.environ["ASTROGUI_HOME"]) / "settings.json"
settings.write_text(json.dumps({"tools_dir": str(tools_dir), "library": str(lib)}))

from astrogui.ui.main_window import MainWindow  # noqa: E402

w = MainWindow()
check(wait(lambda: w.tools and not w._loading), "tools discovered")
names = [w.tool_list.item(i).data(None) for i in range(w.tool_list.count())]
print("     tools:", list(w.tools))
check("fakeproc" in w.tools and w.tools["fakeproc"].ok, "fakeproc listed and ready")

# select fakeproc
row = list(w.tools).index("fakeproc")
w.tool_list.setCurrentRow(row)
rp = w.run_panel
check(rp.tool is w.tools["fakeproc"], "run panel shows fakeproc")
check(rp.root.text() == str(lib), "root defaults to the library")
check([f.spec.flag for f in rp._fields] == ["--target", "--night", "--only", "--mode", "--fail"], f"tool options form: "
      f"{[f.spec.flag for f in rp._fields]}")
check(rp.choose_btn.isVisible() and rp.choose_field() is not None and rp.choose_field().spec.flag == "--only",
      "Choose... offered, filling --only")
check(rp.review_cb.isVisible() and "inventory, stack" in rp.review_cb.text(), "review checkbox with review points")
check("--review" in rp.cmd.text() and "--json" in rp.cmd.text(), f"command preview: {rp.cmd.text()}")

# settings: change a value, it shows in the command preview as a settings file
sp = w.settings_panel
ed = sp._editors["stack.sigma"]
ed.setText("2.5")
ed.editingFinished.emit()
label, cfg, dirty, problems = sp.config_for(w.tools["fakeproc"])
check(cfg == {"stack": {"sigma": 2.5}} and dirty, f"edited setting goes into the run config ({cfg})")
check("<settings.json>" in rp.cmd.text(), "preview shows --config")
bad = sp._editors["finish.looks"]
bad.setText("[oops")
bad.editingFinished.emit()
check(any("Finish: Looks" in p for p in sp.config_for(w.tools["fakeproc"])[3]), "bad value reported, by the setting's name")
bad.setText('["natural", "hdr"]')
bad.editingFinished.emit()
check(not sp.config_for(w.tools["fakeproc"])[3], "fixed value accepted")
sp.save_as()
prof = Path(os.environ["ASTROGUI_HOME"]) / "profiles" / "fakeproc" / "My profile.json"
check(prof.exists() and json.loads(prof.read_text()) == {"stack": {"sigma": 2.5}, "finish": {"looks": ["natural", "hdr"]}},
      "profile saved")

# tool option
mode = next(f for f in rp._fields if f.spec.flag == "--mode")
mode.set("fast")
tgt = next(f for f in rp._fields if f.spec.flag == "--target")
tgt.set([str(lib / "M42 - Great Orion Nebula")])
check("--mode fast" in rp.cmd.text() and "--target" in rp.cmd.text(), "options in preview")

# run now -> pauses at inventory
rp.run_btn.click()
q = w.queue
check(wait(lambda: q.jobs and q.jobs[-1].status == "paused"), "run paused for review")
job = q.jobs[-1]
pp = w.progress
check(wait(lambda: pp.job is job and pp.banner.isVisible(), 10), "progress panel shows the review banner")
check(any("PAUSED" in ln for ln in pp.log.lines), "log shows the pause")
check(job.resume_from == "calibrate" and job.resume_review, "knows how to continue")
check('"stack": {"sigma": 2.5}' in Path(job.log_path).read_text(), "tool received the settings")

# continue -> pauses after stack; continue to the end
pp.cont.click()
check(wait(lambda: len(q.jobs) >= 2 and q.jobs[-1].status in ("paused", "done", "failed")
           and q.jobs[-1] is not job), "continued run finished its part")
j2 = next(j for j in q.jobs if j.parent == job.id)
check(job.status == "resumed" and j2.status == "paused" and j2.resume_from == "finish", f"second pause ({j2.status})")
check(pp.job is j2, "progress follows the continued run")
pp.cont.click()
check(wait(lambda: any(j.parent == j2.id and j.status == "done" for j in q.jobs)), "finished after continuing")
j3 = next(j for j in q.jobs if j.parent == j2.id)
check(any(p.endswith("finish.jpg") for p in j3.images), "finished image recorded")

# extra command: plan
check(rp.other_row.isVisible() and rp.other_box.count() == 1, "other commands offered")
rp.other_radio.setChecked(True)
check(rp.command() == "plan" and [f.spec.flag for f in rp._fields] == ["--designation", "--days"],
      f"plan options form ({[f.spec.flag for f in rp._fields]})")
check(not rp.choose_btn.isEnabled() and "nothing to tick" in rp.choose_btn.toolTip(),
      "Choose... greyed, with the reason, for a command without --only")
check(not rp.review_cb.isEnabled() and " plan " in rp.cmd.text(), f"plan preview: {rp.cmd.text()}")
next(f for f in rp._fields if f.spec.flag == "--designation").set("C2099 Z9")
rp.root.setText("")
n_before = len(q.jobs)
rp.run_btn.click()
check(wait(lambda: len(q.jobs) > n_before and q.jobs[-1].status == "done"), "plan ran without a folder")
check(q.jobs[-1].describe() == "Fake processing: Plan a night",
      f"queue shows the plan, named by the tool's title ({q.jobs[-1].describe()})")
rp.root.setText(str(lib))
check(sp._items["stack.method"].text(3) == "how frames are combined", "settings show what each one does")
sp.filter.setText("combined")
check(not sp._items["stack.method"].isHidden() and sp._items["stack.sigma"].isHidden(), "filter searches descriptions")
sp.filter.setText("")

# queue: two jobs, start queue
rp.one_radio.setChecked(True)
rp.stage_box.setCurrentIndex(rp.stage_box.findText("stack"))
check(rp.command() == "stack" and not rp.review_cb.isEnabled(), "single-stage mode")
rp.queue_btn.click()
fail = next(f for f in rp._fields if f.spec.flag == "--fail")
fail.set(True)
rp.queue_btn.click()
check(len(q.queued()) == 2, "two jobs queued")
qp = w.queue_panel
qp.refresh()
rows = sum(1 + qp.tree.topLevelItem(i).childCount() for i in range(qp.tree.topLevelItemCount()))
check(rows == len(q.jobs) and qp.tree.topLevelItemCount() == len([j for j in q.jobs if not any(k.continues == j.id for k in q.jobs)]),
      "queue list shows every job, a continued run's earlier part folded under it")
qp.start_btn.click()
check(wait(lambda: not q.queued() and q.running_job is None and not q.auto), "queue ran to the end")
last2 = q.jobs[-2:]
check([j.status for j in last2] == ["done", "failed"], f"queued results: {[j.status for j in last2]}")
check("blew up" in last2[1].error, "failure message kept")

# select a finished job: the log is loaded from its file
qp.refresh()
qp.tree.select(qp.tree.topLevelItemCount() - 1)
check(pp.job is not None and pp.log.lines, "selecting a job shows its log")

# retry
qp.tree.select(0)
before = len(q.jobs)
qp.retry_btn.click()
check(len(q.jobs) == before + 1 and q.jobs[-1].status == "queued" or any(j.status == "queued" for j in q.jobs),
      "run again queues a copy")
q.clear_finished()
check(all(j.status == "queued" for j in q.jobs), "clear finished")

# results
pp.show_results.emit(str(lib / "_processed" / "Fake" / "2026-11-01"))
check(w.tabs.currentWidget() is w.results_panel, "results tab opened")
check(w.results_panel.folder == lib / "_processed" / "Fake" / "2026-11-01", "results folder chosen")

# real tools in the GUI
for name in ("deepskyproc", "cometproc", "eclipseproc", "planetproc"):
    if name in w.tools:
        w.tool_list.setCurrentRow(list(w.tools).index(name))
        t = w.tools[name]
        print(f"     {name}: ok={t.ok} error_box={'shown' if rp.error_box.isVisible() else 'hidden'} "
              f"options={[f.spec.flag for f in rp._fields] if t.ok else '-'}")
        print(f"       {rp.cmd.text()}")
        if name == "cometproc":
            lab, cfg, dirty, probs = sp.config_for(t)
            check("cometproc_settings" in lab and cfg is not None and "site" in cfg,
                  f"cometproc starts with its own settings file ({lab})")
            check("--config" in rp.cmd.text(), "cometproc run gets --config")
        if name == "planetproc":
            check(rp.error_box.isVisible() and not rp.form_box.isEnabled(), "planetproc shown as needing update")

# less common paths: they must not raise
w.tool_list.setCurrentRow(list(w.tools).index("fakeproc"))
sp.reset_defaults()
check(sp.config_for(w.tools["fakeproc"])[1] is None, "all defaults -> no config file")
sp.revert()
check(sp.config_for(w.tools["fakeproc"])[1] == {"stack": {"sigma": 2.5}, "finish": {"looks": ["natural", "hdr"]}},
      "revert reloads the saved profile")
sp.only_changed.setChecked(True)
sp.filter.setText("sigma")
sp._apply_filter()
sec_hidden = {key: item.isHidden() for key, item in sp.sections.items()}
check(sec_hidden.get("stack") is False and sec_hidden.get("site") is True, f"filter ({sec_hidden})")
sp.delete_profile()
check(not prof.exists() and sp.config_for(w.tools["fakeproc"])[1] is None, "profile deleted, back to defaults")
rp._open_readme()
check(w.tabs.currentWidget() is w.help_panel, "README button goes to the Help tab")
check("docs/USER-GUIDE.md" in w.help_panel.docs, "Help tab lists the user guide")
w.help_panel.show_rel("docs/USER-GUIDE.md")
check("user guide" in w.help_panel.browser.toPlainText().lower(), "the guide is read into the reader")
w.help_panel.follow("../README.md")
check(w.help_panel.browser.source_path.endswith("README.md"), "a link to another document opens it in the reader")
jq = jobs_mod = __import__("astrogui.core.jobs", fromlist=["Job"])
a, b = jq.Job(tool="fakeproc", root=str(lib)), jq.Job(tool="fakeproc", root=str(lib))
q.add(a)
q.add(b)
q.move(b, -1)
check(q.queued()[-2:] == [b, a] or q.queued()[:2] == [b, a] or q.queued().index(b) < q.queued().index(a),
      "move up in the queue")
q.remove(a)
check(a not in q.jobs, "remove from the queue")
from astrogui.ui.results_panel import ImageViewer  # noqa: E402
iv = ImageViewer([str(lib / "x.jpg"), str(lib / "y.jpg")], 0)
iv.step(1)
check(iv.index == 1, "image viewer steps")
w.progress._open_review()

# settings dialog and close
w.open_settings()
w.closeEvent(type("E", (), {"accept": lambda s: None, "ignore": lambda s: None})())
check(json.loads(settings.read_text()).get("last_tool"), "settings saved on close")
crit = [m for m in MESSAGES if m[0] == "critical"]
check(not crit, f"no error boxes ({crit})")
print("     message boxes:", [(m[0], m[1]) for m in MESSAGES])
print("\n" + ("ALL OK" if not fails else f"{len(fails)} FAILED: {fails}"))
sys.exit(1 if fails else 0)
