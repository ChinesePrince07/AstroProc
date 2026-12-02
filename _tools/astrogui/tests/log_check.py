"""The progress panel's log keeps its lines when a job is shown again (a running job clicked in the Queue tab),
shows each warning as a bullet on a line of its own, and a warning's items as sub-bullets under it,
live and when the log is read back from its raw event lines.

    python tests/log_check.py

Needs real Qt (offscreen). Prints SKIP and exits 0 when PySide6 isn't installed.
"""
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
try:
    from PySide6.QtWidgets import QApplication
except ImportError:
    print("SKIP: PySide6 is not installed")
    sys.exit(0)

from astrogui.core.jobs import WARN_ITEM, EventTracker, Job  # noqa: E402
from astrogui.ui.progress_panel import ProgressPanel  # noqa: E402

fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


class Tracker:
    """Just enough of the queue's tracker for show_job / update_job."""
    stages: list = []
    stage_state: dict = {}
    fraction = None
    stage = None
    done = total = 0
    message = ""
    session = ""


app = QApplication.instance() or QApplication([])
tmp = Path(tempfile.mkdtemp(prefix="logcheck_"))
log = tmp / "log.txt"
log.write_text("first line\n! an error\n@ {\"raw\": 1}\nsecond line\n", encoding="utf-8")
job = Job(tool="fakeproc", title="log check")
job.status = "running"
job.log_path = str(log)

panel = ProgressPanel()
panel.show_job(job, Tracker())
text = panel.log.toPlainText()
check("first line" in text and "second line" in text, "a running job shows the lines already in its log file")
check("an error" in text and "raw" not in text, "error lines are kept and raw event lines are left out")

panel.append("third line")
panel.show_job(job, Tracker())             # the job is picked again (Queue tab)
text = panel.log.toPlainText()
check("first line" in text and "second line" in text, "showing a running job again keeps its earlier lines")

with log.open("a", encoding="utf-8") as f:
    f.write("third line\n")
panel.show_job(job, Tracker())
check(panel.log.toPlainText().count("third line") == 1, "lines written since appear once after the job is shown again")

job.log_path = str(tmp / "missing.txt")
panel.show_job(job, Tracker())
check(panel.log.toPlainText() == "", "a job with no log file yet shows an empty log")

# ---- warnings: a bullet each, one per line, wrapped with a hanging indent
wlog = tmp / "warnings.txt"
long_w = ("2022-02-11 Canon EOS 20D: gear: the measured scale is 3% off the chosen setup, so it was taken anyway "
          "because the run was confirmed with --gear-confirmed, and the next lines say what to change")
wlog.write_text("== calibrate (3)\nWARNING: first <b>&amp;</b> warning\nWARNING: " + long_w + "\n"
                "  calibrate done\nWARNING second night: nothing to do\n", encoding="utf-8")
job.log_path = str(wlog)
# A second panel: the first stays alive (deleting a ProgressPanel crashes offscreen Qt at exit, on main too)
wpanel = ProgressPanel()
wpanel.resize(560, 360)
wpanel.show_job(job, Tracker())
wpanel.show()
app.processEvents()
doc = wpanel.log.document()
blocks = [doc.findBlockByNumber(i) for i in range(doc.blockCount())]
texts = [b.text() for b in blocks]
check(len(blocks) == 5, "every log line is its own block (%d)" % len(blocks))
check(texts[1] == "\u2022 first <b>&amp;</b> warning", "a warning is a bullet and its text, shown as it is (%r)" % texts[1])
check(not any("WARNING" in t for t in texts), "the WARNING prefix is not shown")
check(texts[2].startswith("\u2022 2022-02-11") and texts[4] == "\u2022 second night: nothing to do",
      "every warning gets a bullet, with or without the colon")
check(texts[3] == "  calibrate done", "ordinary lines are shown as they are")
for i in (1, 2, 4):
    f = blocks[i].blockFormat()
    check(f.leftMargin() > 0 and f.textIndent() == -f.leftMargin() and f.topMargin() > 0,
          "warning %d: hanging indent, with space above and below" % i)
for i in (0, 3):
    f = blocks[i].blockFormat()
    check(f.leftMargin() == 0 and f.textIndent() == 0 and f.topMargin() == 0,
          "ordinary line %d takes no indent from the warning before it" % i)
check(blocks[2].layout().lineCount() > 1 and wpanel.log.horizontalScrollBar().maximum() == 0,
      "a long warning wraps inside the window: %d lines, no horizontal scrolling" % blocks[2].layout().lineCount())

wpanel.append("WARNING: added while running")
wpanel.append("next stage")
last = doc.lastBlock()
check(doc.lastBlock().previous().text() == "\u2022 added while running" and last.blockFormat().leftMargin() == 0,
      "a warning appended live looks the same, and the line after it is plain")
# ---- a warning's items: sub-bullets under it, from the event live and from the log file later
import json  # noqa: E402

ev_items = {"event": "message", "tool": "fakeproc", "level": "warning", "message": "settings no longer used",
            "items": ["camera.pixel_um", "optics.focal_mm"]}
scratch_job = Job(tool="fakeproc", title="items")
text = EventTracker(scratch_job, [], []).handle(ev_items)
check(text == "WARNING: settings no longer used\n" + WARN_ITEM + "camera.pixel_um\n" + WARN_ITEM + "optics.focal_mm"
      and scratch_job.warnings == 1, "the tracker gives the warning and one line per item, and counts it once")
wpanel.append(text)
wpanel.append("after the items")
doc = wpanel.log.document()
b = doc.lastBlock().previous().previous().previous()
head, it1, it2 = b, b.next(), b.next().next()
check(head.text() == "\u2022 settings no longer used" and it1.text() == "\u25e6 camera.pixel_um"
      and it2.text() == "\u25e6 optics.focal_mm", "the warning, then each item as a sub-bullet")
check(it1.blockFormat().leftMargin() > head.blockFormat().leftMargin() and it1.blockFormat().textIndent() < 0,
      "items sit one level in, with their own hanging indent")
check(head.blockFormat().bottomMargin() == 0 and it1.blockFormat().bottomMargin() == 0
      and it2.blockFormat().bottomMargin() > 0 and doc.lastBlock().blockFormat().leftMargin() == 0,
      "the space comes after the last item, and the next line is plain")

elog = tmp / "events.txt"
elog.write_text("@ " + json.dumps({"event": "stage_start", "tool": "fakeproc", "stage": "stack", "total": 2}) + "\n"
                "@ " + json.dumps(ev_items) + "\n"
                "@ " + json.dumps({"event": "message", "tool": "fakeproc", "level": "warning", "message": "plain"}) + "\n"
                "@ not json\n! a stderr line\n", encoding="utf-8")
ejob = Job(tool="fakeproc", title="events")
ejob.status = "done"
ejob.log_path = str(elog)
p2 = ProgressPanel()
p2.show_job(ejob, None)
texts2 = p2.log.toPlainText().split("\n")
check(texts2 == ["== stack (2)", "\u2022 settings no longer used", "\u25e6 camera.pixel_um", "\u25e6 optics.focal_mm",
                 "\u2022 plain", "a stderr line"],
      "a log read back shows the lines made from its events, warnings and items included (%r)" % texts2)
check(ejob.warnings == 0, "reading a log back leaves the job's warning count alone")
p2.resize(560, 300)
p2.show()
app.processEvents()

if os.environ.get("LOG_CHECK_PNG"):
    p2.grab().save(os.environ["LOG_CHECK_PNG"].replace(".png", "_items.png"))
    wpanel.grab().save(os.environ["LOG_CHECK_PNG"])

print("\n%d failed" % len(fails) if fails else "\nall ok")
sys.exit(1 if fails else 0)
