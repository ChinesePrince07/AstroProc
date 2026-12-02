"""Outputs easy to find: the latest runs, what a run produced, the Results link.

    python tests/results_check.py

The first half is Qt-free (core/runs.py, core/resultslink.py). The second half needs real Qt (offscreen)
and is skipped, with the first half's result, when PySide6 isn't installed.
"""
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from astrogui.core import resultslink, runs  # noqa: E402

fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


def touch(p: Path, data: bytes = b"x") -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    return p


tmp = Path(tempfile.mkdtemp(prefix="resultscheck_"))
proc = tmp / "lib" / "_processed"
run_a = proc / "Jupiter" / "2021-06-29" / "cap1_processed-20261112-2130_v0.4.0"
run_b = proc / "Solar Eclipse" / "2024-04-08_processed-20261123-0905_v0.19.1"
run_c = proc / "Solar Eclipse" / "2024-04-08_processed-20261123-0905-2_v0.19.1"      # same-minute collision
run_d = proc / "M42 - Great Orion Nebula" / "combined_processed-20261101-2200_v0.16.0" / "optics1"
old = proc / "Solar Eclipse" / "2024-04-08"                                           # before runs were stamped
touch(run_a / "final.jpg", b"j" * 2048)
touch(run_a / "finished" / "best.png")
touch(run_a / "finished" / "best2.png")
touch(run_a / "report.json", b"{}")
touch(run_a / "catalog.csv")
touch(run_b / "corona.jpg")
touch(run_b / "phases" / "p1.jpg")
touch(run_b / "timelapse.mp4", b"m" * 4096)
touch(run_c / "corona.jpg")
touch(run_d.parent / "finished" / "m42.jpg")
touch(run_d / "stack.fits", b"f" * 100)
touch(old / "old.jpg")

# ---------------------------------------------------------------- finding runs
found = runs.find_runs(proc)
names = [r.path.name for r in found]
check(len(found) == 4, f"four stamped runs are found, the plain-named folder is not ({names})")
check(names[0].endswith("0905-2_v0.19.1"), "the newest run is first, a same-minute collision counts as later")
check(found[-1].obj == "M42 - Great Orion Nebula" and found[-1].base == "combined",
      "a combined run is named after its object")
check(runs.find_runs(proc, limit=2) == found[:2], "the limit keeps the newest")
check(runs.find_runs(tmp / "nope") == [], "a missing _processed gives no runs")
check(found[0].label.startswith("Solar Eclipse") and "2026-11-23 09:05" in found[0].label and "v0.19.1" in found[0].label,
      f"the label says object, time and version ({found[0].label})")
check(not any(r.path.parent == run_a for r in found), "a run's own subfolders are not runs")

# ---------------------------------------------------------------- run_of
check(runs.run_of(run_a / "finished", proc).path == run_a, "a run's finished folder shows its run")
check(runs.run_of(old, proc) is None, "an old plain-named folder is not a run")
check(runs.run_of(proc, proc) is None, "the _processed root is not a run")

# ---------------------------------------------------------------- summary
s = runs.summarize(run_a, proc)
check(s.pictures == 3 and s.finished == 2, f"pictures 3, finished 2 ({s.pictures}, {s.finished})")
check(s.files == {"json": 1, "csv": 1}, f"other files counted by type ({s.files})")
check(s.size > 2048 and s.newest is not None and s.run and s.run.version == "0.4.0", "size, newest file and run")
lines = runs.summary_lines(s)
check("3 pictures, 2 of them finished" in lines[1] and "1 CSV" in lines[2] and lines[0].startswith("Run 2026-11-12 21:30"),
      f"the summary reads in plain lines ({lines})")
check(runs.summarize(run_b, proc).finished == 0 and runs.summarize(run_b, proc).files == {"mp4": 1},
      "a run with no finished folder has none finished")
fin = runs.summarize(run_a / "finished", proc)
check(fin.pictures == 2 and fin.finished == 2, "a finished folder opened on its own counts its pictures as finished")
check(runs.summarize(tmp / "none", proc).pictures == 0, "a missing folder summarizes to nothing")
check(runs.human_size(512) == "512 B" and runs.human_size(3 * 1024 * 1024) == "3.0 MB", "sizes read plainly")

# ---------------------------------------------------------------- the Results link
top = tmp / "AstroProc"
(top / "_tools").mkdir(parents=True)
check(resultslink.top_folder(top / "_tools") == top, "the top folder is the one holding _tools")
check(resultslink.top_folder(tmp / "elsewhere" / "tools") is None, "a tools folder not named _tools gets no link")
if os.name != "nt":
    check(resultslink.ensure(top, tmp / "missing") is None and not (top / "Results").exists(),
          "no link until _processed exists")
    check(resultslink.ensure(top, proc) is None and (top / "Results").is_symlink()
          and (top / "Results").resolve() == proc.resolve(), "the link points at _processed")
    other = tmp / "lib2" / "_processed"
    other.mkdir(parents=True)
    check(resultslink.ensure(top, other) is None and (top / "Results").resolve() == other.resolve(),
          "a changed library moves the link")
    check(proc.is_dir() and (proc / "Jupiter").exists(), "moving the link leaves the old folder alone")
    (top / "Results").unlink()
    (top / "Results").mkdir()
    (top / "Results" / "mine.txt").write_text("keep")
    msg = resultslink.ensure(top, proc)
    check(msg and "real file or folder" in msg and (top / "Results" / "mine.txt").exists(),
          "a real folder called Results is never replaced")

# ---------------------------------------------------------------- the Results tab (real Qt)
try:
    from PySide6.QtWidgets import QApplication
except ImportError:
    print("SKIP: PySide6 is not installed (the Results tab part)")
else:
    from astrogui.ui.progress_panel import result_folder
    from astrogui.core.jobs import Job
    from astrogui.ui.results_panel import ResultsPanel
    app = QApplication.instance() or QApplication([])
    panel = ResultsPanel()
    panel.set_root(proc)
    check(panel.latest.count() == 4, f"Latest runs lists the runs ({panel.latest.count()})")
    check("Solar Eclipse" in panel.latest.item(0).text(), "the newest run is first in the list")
    panel.latest.itemClicked.emit(panel.latest.item(3))
    check(str(panel.folder) == str(runs.find_runs(proc)[3].path), "clicking a run shows its folder")
    panel.select_folder(str(run_a))
    txt = panel.sum_lab.text()
    check(not panel.sum_lab.isHidden() and "This run produced" in txt and "3 pictures, 2 of them finished" in txt,
          "the run summary is shown above the pictures")
    empty = tmp / "lib" / "_processed" / "Empty"
    empty.mkdir()
    panel.select_folder(str(empty))
    check("Nothing produced" in panel.sum_lab.text(), "an empty folder says nothing was produced")
    panel.set_root(tmp / "gone" / "_processed")
    check(panel.latest.count() == 0 and panel.sum_lab.isHidden(), "no _processed: no list, no summary")

    j = Job(tool="fakeproc", title="x")
    check(result_folder(None) is None and result_folder(j) is None, "a run that wrote nothing has no results folder")
    j.outputs = [str(run_b / "corona.jpg")]
    check(result_folder(j) == str(run_b), "a run's results folder comes from the files it wrote")
    j.sessions = {"s": str(run_a)}
    check(result_folder(j) == str(run_a), "a session folder wins")

print()
print("FAILED: " + "; ".join(fails) if fails else "all ok")
sys.exit(1 if fails else 0)
