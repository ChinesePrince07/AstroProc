#!/usr/bin/env python3
"""The fixes from the second and third GUI audits, with real Qt (offscreen).

The run panel (each log line once, stage chips from a run's log, review and failure messages that say what
to do, status-coloured bar, a short window), command-line words turned into the window's (option labels and
placeholders, setting names, run names, profile names, gear choices), the Results summary and lists, the
Planner's status line and eclipse list, shortcuts and screen-reader names, the Choose… dialog's Enter key,
the Help list's headings, and Open results folder with no library.

    python tests/audit_check.py

Prints SKIP and exits 0 when PySide6 isn't installed.
"""
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["ASTROGUI_HOME"] = tempfile.mkdtemp(prefix="astrogui_home_")
os.environ["ASTROGUI_NO_OPEN"] = "1"
os.environ.pop("ASTRO_GEAR", None)

try:
    from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton
except ImportError:
    print("SKIP: PySide6 is not installed")
    sys.exit(0)
import realfonts  # noqa: E402

fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


app = QApplication.instance() or QApplication(sys.argv)
realfonts.use_real_fonts(app)
from PySide6.QtCore import QEvent, Qt  # noqa: E402
from PySide6.QtGui import QKeyEvent, QKeySequence, QPalette, QShortcut  # noqa: E402

from astrogui.core import jobs, profiles, runs  # noqa: E402
from astrogui.core.helpparse import OptionSpec  # noqa: E402
from astrogui.ui.common import STATUS_COLOUR, apply_dark_theme  # noqa: E402

apply_dark_theme(app)
MSG = []
for n in ("critical", "warning", "information"):
    setattr(QMessageBox, n, staticmethod(lambda *a, n=n, **k: MSG.append((n, a[1], a[2])) or QMessageBox.StandardButton.Ok))


def wait(pred, timeout=60.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        app.processEvents()
        if pred():
            return True
        time.sleep(0.02)
    return False


# ---------------------------------------------------------------- words, without a window
check([OptionSpec(flag=f).label for f in ("--out", "--output-dir", "--skip-done", "--min-alt-deg")]
      == ["Results folder", "Output folder", "Skip done", "Minimum altitude deg"], "option labels in sentence case, shorthand spelt out")
check(OptionSpec(flag="--out", metavar="DIR", help="results folder for a single capture (select it)").hint
      == "Results folder for a single capture" and OptionSpec(flag="--start", metavar="YYYY-MM-DD").hint == "YYYY-MM-DD",
      "a placeholder says what the option is for, or the format it needs")
from astrogui.ui.settings_panel import default_text, setting_label  # noqa: E402
check([setting_label(k) for k in ("max_gap_s", "use_horizons", "general", "fwhm_px")]
      == ["Maximum gap (s)", "Use horizons", "General", "FWHM (px)"], "setting names readable, units in brackets")
check(default_text(True) == "Yes" and default_text(False) == "No" and default_text(3.0) == "3.0",
      "a true/false default reads Yes/No, as its box does")
prof = profiles.Profile("lunarproc_settings", Path("/t/lunarproc/lunarproc_settings.json"), "tool")
check(prof.display == "Tool folder settings" and "lunarproc_settings.json" in prof.label,
      "a settings file in the tool's folder is named as one, not by its file name")
from astrogui.ui.gear_panel import choice_text, count  # noqa: E402
check([choice_text(c) for c in ("dslr", "filter_wheel", "h-alpha", "L", "equatorial")]
      == ["DSLR", "Filter wheel", "H-alpha", "L", "Equatorial"] and count(1, "filter") == "1 filter"
      and count(2, "telescope or lens", "telescopes and lenses") == "2 telescopes and lenses",
      "gear choices in words; counts agree with their number")
r = runs.Run(path=Path("x"), obj="NGC 9999", base="combined", when=__import__("datetime").datetime(2026, 1, 10, 0, 26),
             version="1.0.1")
check(r.short_label == "NGC 9999 · combined\n2026-01-10 00:26 · v1.0.1", f"a run in Latest runs is two short lines ({r.short_label!r})")

# ---------------------------------------------------------------- the window
lib = Path(tempfile.mkdtemp(prefix="lib_")) / "Astrophotography"
tools_dir = lib / "_tools"
tools_dir.mkdir(parents=True)
shutil.copytree(HERE / "fake_tools" / "fakeproc", tools_dir / "fakeproc")
(Path(os.environ["ASTROGUI_HOME"]) / "settings.json").write_text(json.dumps({"tools_dir": str(tools_dir), "library": ""}))
from astrogui.ui.main_window import MainWindow  # noqa: E402

w = MainWindow()
w.resize(1200, 820)
w.show()
check(wait(lambda: "fakeproc" in w.tools and not w._loading, 120), "the fake tool is found")
check(jobs.TOOL_TITLES.get("fakeproc") == "Fake processing", "runs are named by the tools' titles")
w.tool_list.setCurrentRow(0)
app.processEvents()
rp = w.run_panel

# Tool options: browse buttons whole, labels and placeholders in words
browse = [b for b in rp.opt_group.findChildren(QPushButton) if b.text() == "Browse…"]
check(browse and all(b.width() >= b.fontMetrics().horizontalAdvance("Browse…") for b in browse)
      and all(b.toolTip() for b in browse), "Tool options' browse buttons show their word and a tip (not one dot)")
labels = [rp.opt_form.labelForField(f.widget).text() for f in rp._fields if rp.opt_form.labelForField(f.widget)]
check("Target:" in labels and not any(lab[:1].islower() for lab in labels), f"option labels in sentence case ({labels})")

# shortcuts and names
keys = {sc.key().toString() for sc in w.findChildren(QShortcut)}
check({"Ctrl+Return", "Ctrl+Shift+Return", "Ctrl+1", "Ctrl+8"} <= keys, f"keyboard shortcuts for running and the tabs ({sorted(keys)[:12]})")
acts = {a.text(): a.shortcut().toString() for a in w.findChildren(type(w.check_action))}
check(acts.get("Reload tools") == "F5" and acts.get("AstroProc settings…") == QKeySequence("Ctrl+,").toString()
      and acts.get("Help") == "F1", "toolbar shortcuts: F5, Ctrl+, and F1")
check(w.queue_panel.up_btn.accessibleName() == "Move up" and w.site_panel.down_btn.accessibleName() == "Move down",
      "icon-only arrow buttons have names a screen reader can say")
w.tabs.setCurrentIndex(0)
next(sc for sc in w.findChildren(QShortcut) if sc.key().toString() == "Ctrl+3").activated.emit()
check(w.tabs.currentIndex() == 2, "Ctrl+3 goes to the third tab")
w.tabs.setCurrentIndex(0)

# Open results folder with no library: says why
MSG.clear()
w.open_results_folder()
check(MSG and "No photo library" in MSG[-1][2], "Open results folder with no library says why (it did nothing)")

# ---------------------------------------------------------------- the run panel
pp = w.progress
run_dir = Path(tempfile.mkdtemp())
log = run_dir / "log.txt"
log.write_text("> python -m fakeproc run --root X\n"
               '@ {"event": "run_started", "stages": ["inventory", "calibrate", "stack", "finish"]}\n'
               '@ {"event": "stage_start", "stage": "inventory"}\n@ {"event": "stage_done", "stage": "inventory"}\n'
               '@ {"event": "stage_start", "stage": "calibrate"}\n', encoding="utf-8")
job = jobs.Job(tool="fakeproc", command="run", root=str(lib), review=True)
job.status, job.log_path = "paused", str(log)
job.review_message = 'check inventory, then resume with: fakeproc run --root "X" --from calibrate --review'
job.resume_from, job.resume_review = "calibrate", True
pp.show_job(job, None, ["inventory", "calibrate", "stack", "finish"])
app.processEvents()
check(pp._chips["inventory"].toolTip() == "Done", f"a paused run shown from its log: the stage that ran is done ({pp._chips['inventory'].toolTip()})")
text = pp.banner_lab.text()
check("resume with" not in text and "manifest.csv" not in text and "Check inventory." in text and "Continue" in text,
      "the review banner: the tool's message without its command line, no other tool's file names")
check(pp.log.toPlainText().count("python -m fakeproc run") == 1, "the log shows the command line once")
pp.append_live("> python -m fakeproc run --root X", False, 1)
check(pp.log.toPlainText().count("python -m fakeproc run") == 1, "a live line the log file already had isn't added again")
pp.append_live("a new line", False, 99)
check("a new line" in pp.log.toPlainText(), "a newer live line is added")
check(pp.bar.palette().color(QPalette.ColorRole.Highlight).name() == STATUS_COLOUR["paused"],
      "the bar is in the paused colour, not the selection's indigo")

job.status, job.error = "failed", "stack blew up"
pp.update_job()
app.processEvents()
check(pp.fail_banner.isVisibleTo(pp) and "failed" in pp.fail_lab.text() and "Run again" in pp.fail_lab.text()
      and "stack blew up" in pp.fail_lab.text(), "a failed run says what failed and what to do, with Run again")
check(pp.bar.palette().color(QPalette.ColorRole.Highlight).name() == STATUS_COLOUR["failed"], "a failed run's bar is red")
again = []
pp.retry_requested.disconnect()            # only record it: the window would start the run
pp.retry_requested.connect(again.append)
pp.retry_btn.click()
check(again == [job], "Run again asks for the same run again")
check(" · " in pp.status.text() or "&nbsp;·&nbsp;" in pp.status.text() or not job.warnings, "status and warnings apart")

# a short window: the tabs keep most of the room, the run panel scrolls
w.resize(720, 460)
app.processEvents()
w._progress_idle(False)
app.processEvents()
sizes = w._right.sizes()
check(sizes[0] >= 0.5 * sum(sizes), f"at the smallest window a shown run leaves the tabs at least half ({sizes})")
w.resize(1200, 820)
app.processEvents()

# ---------------------------------------------------------------- Queue: a continued run is one row
q = w.queue
first = jobs.Job(tool="fakeproc", command="run", root=str(lib), review=True)
first.status, first.resume_from = "paused", "calibrate"
q.jobs.append(first)
nxt = first.continuation()
nxt.status = "done"
first.status = "resumed"
q.jobs.append(nxt)
w.queue_panel.refresh()
tree = w.queue_panel.tree
tops = [tree.topLevelItem(i) for i in range(tree.topLevelItemCount())]
row = next(t for t in tops if t.data(0, Qt.ItemDataRole.UserRole) == nxt.id)
check(row.childCount() == 1 and row.child(0).data(0, Qt.ItemDataRole.UserRole) == first.id
      and not any(t.data(0, Qt.ItemDataRole.UserRole) == first.id for t in tops),
      "a continued run is one row, its paused part folded under it")
check(row.text(0).startswith("Fake processing, from calibrate"), f"named by the tool's title ({row.text(0)!r})")

# ---------------------------------------------------------------- Settings tab
w.tabs.setCurrentWidget(w.settings_panel)
app.processEvents()
sp = w.settings_panel
names = [sp.tree.topLevelItem(i).text(0) for i in range(sp.tree.topLevelItemCount())]
check("Stack" in names and "General" in names, f"setting sections named in words ({names})")
sp.filter.setText("zzz-nothing")
sp._apply_filter()
check(not sp.no_match.isHidden() and "zzz-nothing" in sp.no_match.text(), "a filter that matches nothing says so")
sp.filter.setText("")
sp._apply_filter()

# ---------------------------------------------------------------- Results summary heading
(lib / "_processed" / "M42" / "combined_processed-20260101-1200_v1.0.0" / "finished").mkdir(parents=True)
from PySide6.QtGui import QImage  # noqa: E402
img = QImage(8, 8, QImage.Format.Format_RGB32)
img.fill(0)
img.save(str(lib / "_processed" / "M42" / "combined_processed-20260101-1200_v1.0.0" / "finished" / "a.png"))
rs = w.results_panel
rs.set_root(lib / "_processed")
rs._show_summary(lib / "_processed")
check("All the results so far" in rs.sum_lab.text(), "the whole _processed folder isn't called a run")
rs._show_summary(lib / "_processed" / "M42" / "combined_processed-20260101-1200_v1.0.0")
check("This run produced" in rs.sum_lab.text(), "a run folder is")
rs.show_folder(lib / "_processed" / "M42" / "combined_processed-20260101-1200_v1.0.0")
wait(lambda: rs.images.count() > 0, 5)
check(rs.images.count() and rs.images.item(0).text() == "a.png", "a picture's caption is its file name")

# ---------------------------------------------------------------- Planner status line and eclipses
pl = w.planner_panel
pl._say("eclipses: Horizons not reachable (offline)", "warning")
check(pl.status.text().startswith("Horizons not reachable") and STATUS_COLOUR["paused"] in pl.status.styleSheet(),
      "the Planner's status line: no tool prefix, a capital, the warning colour")
pl._show_eclipses({"eclipses": [{"text": "2027-01-22: possible lunar eclipse (the Moon 1.6° from the ecliptic; needs internet to work out)",
                                 "confirmed": False}] * 2})
texts = [pl.ecl_list.item(i).text() for i in range(pl.ecl_list.count())]
check(texts[0].startswith("Offline") and sum("needs internet" in t for t in texts) == 0 and len(texts) == 3,
      f"the offline note once, above the list ({texts})")

# ---------------------------------------------------------------- Help list headings, Choose… Enter
hl = w.help_panel.list
check(hl.item(0).flags() & Qt.ItemFlag.ItemIsEnabled and not hl.item(0).flags() & Qt.ItemFlag.ItemIsSelectable,
      "Help headings are drawn normally (enabled), not greyed, and aren't selectable")
from astrogui.ui.choose_dialog import ChooseDialog  # noqa: E402
dlg = ChooseDialog.__new__(ChooseDialog)
from PySide6.QtWidgets import QDialog, QLineEdit, QTreeWidget  # noqa: E402
QDialog.__init__(dlg)
dlg.filter, dlg.tree = QLineEdit(dlg), QTreeWidget(dlg)
ev = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier)
check(ChooseDialog.eventFilter(dlg, dlg.filter, ev) is True, "Enter in Choose…'s filter goes to the list (it closed the dialog)")

# ================================================================ third audit
from astrogui.core import profiles as P  # noqa: E402
from astrogui.core.helpparse import OptionSpec as O  # noqa: E402
from astrogui.core.jobs import review_text  # noqa: E402
from astrogui.ui.run_panel import RunPanel  # noqa: E402

# Run again keeps every choice (it dropped the gear setup and site)
src = jobs.Job(tool="fakeproc", command="plan", root=str(lib), gear_setup="Sample planet", site_name="Dark",
               title_of_command="Plan a night", options={"--designation": "M1"}, workers=2)
src.status, src.error, src.argv = "failed", "boom", ["x"]
again = q.retry(src, start=False)
check((again.gear_setup, again.site_name, again.title_of_command, again.options, again.workers)
      == ("Sample planet", "Dark", "Plan a night", {"--designation": "M1"}, 2) and again.status == "queued"
      and not again.error and again.id != src.id, "Run again keeps the gear setup, site and every other choice")
q.jobs.remove(again)
# Clear finished keeps a run paused for review, and the part it continues
held = jobs.Job(tool="fakeproc", command="run")
held.status = "paused"
older = jobs.Job(tool="fakeproc", command="run")
older.status = "resumed"
held.continues = older.id
gone = jobs.Job(tool="fakeproc", command="run")
gone.status = "done"
q.jobs += [older, held, gone]
q.clear_finished()
check(held in q.jobs and older in q.jobs and gone not in q.jobs, "Clear finished keeps runs paused for review")
q.jobs[:] = [j for j in q.jobs if j not in (held, older)]

# pause messages: the command line goes (resume with / continue with), what follows it stays
check(review_text("check inventory, then resume with: deepskyproc run --root \"X\" --from calibrate --review "
                  "Calibration check (summary.json): M42 2 warnings.")
      == "Check inventory. Calibration check (summary.json): M42 2 warnings.",
      "deepskyproc's calibration-check note after its command is kept")
gear_msg = review_text("Gear check: S1: EXIF says 600D. To use this gear anyway, continue with: cometproc run --root "
                       "\"X\" --from calibrate --gear-setup \"A b\" --gear-confirmed  -- or run again with another gear "
                       "setup")
check("cometproc run" not in gear_msg and "press Continue" in gear_msg and "Or run again" in gear_msg,
      f"a gear-check pause says what Continue does, not the command ({gear_msg!r})")
check(review_text("check track.jpg; then continue with: cometproc run --root \"X\" --from stack --review")
      == "Check track.jpg.", "cometproc's review pause loses its command line")
# since #122 the tools write the Python that runs them: "<python> -m <tool> run ...", the path quoted when it has a space
check(review_text("check inventory, then resume with: .venv\\Scripts\\python.exe -m deepskyproc run --root \"X\" "
                  "--from calibrate --review Calibration check (summary.json): M42 2 warnings.")
      == "Check inventory. Calibration check (summary.json): M42 2 warnings.",
      "a resume command that starts with python -m loses all of its words")
gear_py = review_text("Gear check: S1: EXIF says 600D. To use this gear anyway, continue with: \"C:\\Users\\Jane Doe\\"
                      "AstroProc\\_tools\\cometproc\\.venv\\Scripts\\python.exe\" -m cometproc run --root \"X\" "
                      "--from calibrate --gear-confirmed  -- or run again with another gear setup")
check("python" not in gear_py and "-m" not in gear_py and "press Continue" in gear_py and "Or run again" in gear_py,
      f"a quoted Python path with a space goes with the command ({gear_py!r})")

# descriptions end at a sentence or a clause, never mid-phrase
long = ("Lucky imaging for planets (Jupiter, Saturn, Mars ...): finds every planetary video and image burst in the "
        "library (SER, AVI, MP4/MOV, JPG/PNG/TIF bursts), then per capture applies darks, tracks and crops the planet, "
        "grades and rejects frames, aligns (globally and per alignment point), stacks, and sharpens like a hand-tuned "
        "RegiStax, with derotation for Jupiter and a finish fitted to RegiStax wavelets, colour balance and a "
        "denoise pass.")
short = RunPanel.short_desc(long)
check(short.endswith("crops the planet, grades and rejects frames…") or short.endswith("rejects frames…"),
      f"a long first sentence stops at a clause break ({short[-40:]!r})")
check(RunPanel.short_desc("A tool. " + "x " * 30 + "end. More words here " * 20).endswith("end."),
      "a description ends at a sentence when one ends soon enough")

# option placeholders and labels in words
check(O(flag="--only", metavar="ID", help="exactly this target (repeatable)").hint == "Exactly this target"
      and O(flag="--night", metavar="YYYY-MM-DD").hint == "YYYY-MM-DD"
      and O(flag="--designation", metavar="DESIGNATION", help="the comet, e.g. 12P (or C/2022 E3)").hint
      == "The comet, e.g. 12P", "a bare ID or NAME placeholder becomes what the option is for")
check([O(flag=f, kind=k).label for f, k in (("--iso", "text"), ("--filter-nd", "text"), ("--f-ratio", "text"),
                                            ("--out", "dir"), ("--out", "file"))]
      == ["ISO", "Filter ND", "F-ratio", "Results folder", "Result file"], "labels: ISO, ND, f-ratio, Results folder")
check(P.format_value(["natural", "eye"]) == "natural, eye" and P.parse_value("natural, eye", "list", []) ==
      ["natural", "eye"] and P.parse_value('["a,b"]', "list", []) == ["a,b"], "a list setting reads natural, eye")

# the run panel: nothing to process, cancelled, the exit code
w.progress.input_hints["fakeproc"] = ("Fake processing", "target folders")
nj = jobs.Job(tool="fakeproc", command="run", root=str(lib))
nj.status, nj.exit_code = "nothing", 1
w.progress.show_job(nj, None, ["inventory", "stack"])
app.processEvents()
check(w.progress.nothing_banner.isVisibleTo(w.progress) and "found nothing to process" in w.progress.nothing_lab.text()
      and "It looks for: target folders" in w.progress.nothing_lab.text() and "Browse" in w.progress.nothing_lab.text(),
      "a run that found nothing says where it looked and what to do")
check(w.progress.status_more.text() == "" and "Exit code 1" in w.progress.status.toolTip(),
      "the exit code is in the tooltip, not beside the status")
cj = jobs.Job(tool="fakeproc", command="run")
cj.status = "cancelled"
w.progress.show_job(cj, None, ["inventory", "stack"])
w.progress._log_states = {"inventory": "done", "stack": "running"}
w.progress._paint_chips()
check(w.progress._chips["stack"].toolTip() == "Cancelled here", "a cancelled run's stage isn't left 'running'")
check(not w.progress.cancel_btn.isEnabled() and w.progress.cancel_btn.toolTip() == "This run isn't going.",
      "Cancel run is greyed with its reason, not hidden")

# the first start: Results and the Run tab with no library; the planner's caches never go into the tool's folder
w.library = ""
w._show_library()
app.processEvents()
rs = w.results_panel
check(rs.tree.isHidden() and "No photo library chosen yet" in rs.images_empty.text()
      and not rs.history_btn.isEnabled() and "Choose your photo library" in rs.history_btn.toolTip(),
      "Results with no library says so; no tree of the disk, its buttons greyed with the reason")
check(w.run_panel.lib_box.isVisibleTo(w.run_panel), "the Run tab says no library is chosen, with Choose library…")
import astrogui.ui.planner_panel as plm  # noqa: E402
seen_lib = []


class _FakeClient:
    def __init__(self, tool, library, *a, **k):
        seen_lib.append(library)
        self.on_exit = None

    def start(self):
        pass

    def stop(self):
        pass


real_client, plm.LiveClient = plm.LiveClient, _FakeClient
pl.tool, pl.library = w.tools["fakeproc"], ""
pl.restart()
plm.LiveClient = real_client
pl.client, pl.tool = None, None
from astrogui.core.paths import app_dir  # noqa: E402
check(seen_lib and seen_lib[-1] == str(app_dir() / "planner"), "with no library the planner's caches go to AstroProc's folder")
w.library = str(lib)
w._show_library()
check(not w.run_panel.lib_box.isVisibleTo(w.run_panel) and rs.history_btn.isEnabled(), "a chosen library clears both")

# Settings: Import over a saved profile asks; a bad value is said in words
from PySide6.QtWidgets import QFileDialog, QInputDialog  # noqa: E402
w.tool_list.setCurrentRow(0)
app.processEvents()
sp = w.settings_panel
QInputDialog.getText = staticmethod(lambda *a, **k: ("Mine", True))
QMessageBox.question = staticmethod(lambda *a, **k: MSG.append(("question", a[1], a[2])) or QMessageBox.StandardButton.No)
sp.save_as()
prof = Path(sp.states["fakeproc"].profile.path)
before = prof.read_text()
imp = Path(tempfile.mkdtemp()) / "Mine.json"
imp.write_text(json.dumps({"stack": {"sigma": 9.0}}))
QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (str(imp), "JSON (*.json)"))
MSG.clear()
sp.import_file()
check(MSG and MSG[-1][0] == "question" and "Mine" in MSG[-1][2] and prof.read_text() == before,
      "Import asks before replacing a saved profile of the same name (No keeps it)")
ed = sp._editors["stack.sigma"]
ed.setText("three")
ed.editingFinished.emit()
check("Stack: Sigma" in sp.note.text() and "Can't use" in sp.note.text(), "a value that won't parse is said in words")
ed.setText("3")
ed.editingFinished.emit()
check("Can't use" not in sp.note.text(), "and the line goes when it is fixed")

# Gear: Save greyed while there are problems; Folders' Remove greyed with nothing selected
w.tabs.setCurrentWidget(w.gear_panel)
app.processEvents()
gp = w.gear_panel
if gp.mod is not None:
    gp.editors["cameras"].add_custom()
    app.processEvents()
    check(not gp.save_btn.isEnabled() and "Fix the problems" in gp.save_btn.toolTip(),
          "Gear's Save is greyed while problems are listed, saying why")
    gp.revert()
    check(not gp.revert_btn.isEnabled() and gp.revert_btn.toolTip() == "There are no unsaved changes.",
          "Revert greyed with its reason")
    gp.folders.refresh()
    check(not gp.folders.remove_btn.isEnabled(), "Folders' Remove greyed with nothing selected")

# Planner: the panels the tool takes, the site and a dead button
check(pl._panels() in ("1x1", "auto") and pl.f_panels.itemText(0) == "1 × 1", "panels shown 1 × 1, sent as 1x1")
check(plm._deg(-0.0001) == "0.00" and pl.site_box.itemText(0) == plm.SITE_AUTO, "no -0.00; the site's Auto as in the Run tab")
check(not pl.plan_sel_btn.isEnabled(), "Plan the selected target is greyed with nothing selected")

# AstroProc settings: a folder that doesn't exist is said before OK takes it
from astrogui.ui.dialogs import AppSettingsDialog  # noqa: E402
dlg = AppSettingsDialog("/no/such/library", str(tools_dir), ["fakeproc"], {}, w)
dlg.accept()
check(dlg.problem.isVisibleTo(dlg) and "doesn't exist" in dlg.problem.text() and dlg.result() == 0,
      "AstroProc settings won't take a library folder that doesn't exist")
dlg.close()

w.close()
print("\nALL OK" if not fails else f"\nFAILED: {len(fails)}")
sys.exit(1 if fails else 0)
