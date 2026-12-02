"""The window's size and scrolling, with real Qt (offscreen): the window fits the screen, tabs scroll, and nothing
makes the window change size by itself.

The offscreen screen is small (800x600 by default), which makes the cases easy to set up."""
import json
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
os.environ["ASTROGUI_HOME"] = tempfile.mkdtemp(prefix="astrogui_home_")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["ASTROGUI_NO_OPEN"] = "1"
import realfonts  # noqa: E402  (before the QApplication: it says where the fonts are)

try:
    from PySide6.QtCore import QRect
    from PySide6.QtGui import QFont
    from PySide6.QtWidgets import QApplication, QLabel, QScrollArea, QWidget
except ImportError as e:
    print("SKIP: PySide6 is not installed (%s)" % e)
    sys.exit(0)

fails = []


class _Tee:
    """Keeps a copy of everything written to stderr: a traceback printed by a Qt worker thread does not fail the
    run by itself, so the check looks for them at the end."""

    def __init__(self, real):
        self.real, self.text = real, []

    def write(self, s):
        self.text.append(s)
        return self.real.write(s)

    def flush(self):
        self.real.flush()

    def __getattr__(self, name):
        return getattr(self.real, name)


sys.stderr = _tee = _Tee(sys.stderr)


def check(ok, what):
    print(("ok   " if ok else "FAIL ") + what)
    if not ok:
        fails.append(what)


app = QApplication([])
check(realfonts.use_real_fonts(app), "text is drawn with a real font (see tests/realfonts.py)")
from astrogui.ui.common import ScrollTabs, fit_to_screen  # noqa: E402

screen = app.primaryScreen().availableGeometry()
print("     screen:", screen.width(), "x", screen.height())


def inside(win):
    f = win.frameGeometry()
    return screen.contains(QRect(f.x(), f.y(), f.width(), f.height()))


# -- too large, and off every screen
w = QWidget()
w.resize(screen.width() * 2, screen.height() * 2)
fit_to_screen(w)
check(w.width() <= screen.width() and w.height() <= screen.height(), "oversize window is cut down to the screen")
check(inside(w), "oversize window lies inside the screen")

w = QWidget()
w.resize(400, 300)
w.move(screen.right() + 5000, screen.bottom() + 5000)
fit_to_screen(w)
check(inside(w), "window saved on an unplugged monitor comes back onto the screen")

w = QWidget()
w.resize(400, 300)
w.move(screen.x() + 30, screen.y() + 40)
fit_to_screen(w)
check((w.x(), w.y()) == (screen.x() + 30, screen.y() + 40) and (w.width(), w.height()) == (400, 300),
      "a window that already fits is left alone")

w = QWidget()
w.resize(400, 300)
w.move(screen.right() - 100, screen.bottom() - 100)       # mostly off the screen, still partly on it
fit_to_screen(w)
check(inside(w), "a window hanging over the edge is pulled back in")

# -- the real window, with a saved geometry from a bigger monitor
from astrogui.ui.main_window import MainWindow  # noqa: E402
src = QWidget()
src.resize(3000, 1800)
src.move(2500, 100)
geo = src.saveGeometry().toBase64().data().decode()
(Path(os.environ["ASTROGUI_HOME"]) / "settings.json").write_text(json.dumps({"geometry": geo}))
mw = MainWindow()
mw.show()
app.processEvents()
check(mw.width() <= screen.width() and mw.height() <= screen.height(), "main window opens no larger than the screen")
check(inside(mw), "main window opens on the screen (saved geometry from a bigger monitor)")

# -- every tab scrolls, so no tab can force the window past the screen
for i in range(mw.tabs.count()):
    name = mw.tabs.tabText(i)
    check(mw.tabs.widget(i) is not None and not isinstance(mw.tabs.widget(i), QScrollArea), f"{name} tab: panel is reachable")
check(mw.tabs.count() >= 6, "all tabs present")
check(mw.minimumSizeHint().width() <= screen.width() and mw.minimumSizeHint().height() <= screen.height(),
      "the window's minimum size fits the screen (%dx%d)" % (mw.minimumSizeHint().width(), mw.minimumSizeHint().height()))

# a tab whose content is taller than the tab scrolls
t = ScrollTabs()
big = QWidget()
for k in range(80):
    QLabel("row %d" % k, big).move(0, k * 30)
big.setMinimumSize(300, 2400)
t.addPanel(big, "Big")
t.resize(400, 300)
t.show()
app.processEvents()
area = t.findChildren(QScrollArea)[0]
check(area.verticalScrollBar().maximum() > 0, "a tall tab gets a scroll bar")
check(t.currentWidget() is big and t.widget(0) is big and t.indexOf(big) == 0, "panel lookups unwrap the scroll area")
t.setCurrentWidget(big)
check(t.currentWidget() is big, "setCurrentWidget takes the panel")

# -- closing the Results tab while its thumbnails load must not raise in the worker threads
from PySide6.QtGui import QImage  # noqa: E402
from astrogui.ui.results_panel import ResultsPanel  # noqa: E402
pics = Path(tempfile.mkdtemp(prefix="astrogui_pics_"))
for k in range(60):
    im = QImage(1600, 1200, QImage.Format.Format_RGB32)
    im.fill(k * 4)
    im.save(str(pics / ("p%02d.png" % k)))
for closer in ("deleted", "shutdown", "refolder"):
    rp = ResultsPanel()
    rp.set_root(pics)
    rp.show_folder(pics)
    if closer == "shutdown":
        rp.shutdown()
    elif closer == "refolder":
        rp.show_folder(pics / "nowhere")
    rp.deleteLater()
    app.processEvents()
    del rp
    app.processEvents()
app.processEvents()
check(True, "Results tab closed while thumbnails load")
# let the file-system model's and the thumbnail threads of the closed panels finish before going on
import time  # noqa: E402
from PySide6.QtCore import QThreadPool  # noqa: E402
QThreadPool.globalInstance().waitForDone(5000)
for _ in range(20):
    app.processEvents()
    time.sleep(0.05)

bad = [ln for ln in "".join(_tee.text).splitlines() if "Traceback" in ln or "Error calling Python override" in ln]
check(not bad, "no traceback was printed by a worker thread (%d seen)" % len(bad))

# -- the window never resizes itself: 0.7.1 fixed the opening size, but a long message in the progress
# panel after a run still set the window's minimum width (1500 px), so the window grew by itself, spanned
# two monitors and could not be shrunk again
from astrogui.core.jobs import Job  # noqa: E402
from astrogui.ui.common import ChipStrip, ElidedLabel  # noqa: E402
from astrogui.ui.main_window import MIN_WINDOW  # noqa: E402

LONG = "D:\\Astrophotography\\_processed\\Orion Nebula\\2024-01-01_run_20260101-221500_v0.17 " * 12
NOSPACE = "D:\\Astrophotography\\_processed\\Orion_Nebula\\2024-01-01_run_20260101-221500_v0.17\\stack\\x"

lab = ElidedLabel(LONG, min_width=50)
lab.resize(300, 20)
lab.show()
app.processEvents()
check(lab.minimumSizeHint().width() <= 50, "a long text does not set an ElidedLabel's minimum width")
check(lab.text() == LONG and lab.toolTip().strip() != "", "ElidedLabel keeps the full text, and shows it as a tooltip")
strip = ChipStrip()
for k in range(30):
    strip.row.addWidget(QLabel("a stage name %d" % k))
strip.resize(300, 40)
strip.show()
app.processEvents()
check(strip.minimumSizeHint().width() < 400, "30 chips do not set the strip's minimum width (%d)" % strip.minimumSizeHint().width())

mw.resize(MIN_WINDOW[0] + 120, MIN_WINDOW[1] + 80)
app.processEvents()
size0 = (mw.width(), mw.height())
check(mw.minimumSize().width() == MIN_WINDOW[0] and mw.minimumSize().height() == MIN_WINDOW[1]
      or mw.minimumSize().width() <= screen.width(), "the window's minimum size is set, not taken from its contents")


stays_tag = ""


def stays(what):
    what = stays_tag + what
    app.processEvents()
    check((mw.width(), mw.height()) == size0, "%s: the window keeps its size (%dx%d, was %dx%d)"
          % (what, mw.width(), mw.height(), size0[0], size0[1]))
    fits = mw.centralWidget().minimumSizeHint().width() <= MIN_WINDOW[0]
    check(fits, "%s: the contents' natural minimum width (%d) fits the window's minimum (%d)"
          % (what, mw.centralWidget().minimumSizeHint().width(), MIN_WINDOW[0]))
    if not fits or os.environ.get("FIT_WIDEST"):
        widest()


def _ancestors(w):
    w = w.parentWidget()
    while w is not None:
        yield w
        w = w.parentWidget()


def widest(n=6):
    """When the contents are too wide, say which visible widgets ask for the most (the Windows run
    failed this check with widths of 1156 to 1312 px that the Linux run did not show)."""
    from PySide6.QtWidgets import QAbstractScrollArea, QWidget
    rows = []
    for w in mw.centralWidget().findChildren(QWidget):
        scrolled = any(isinstance(a, QAbstractScrollArea) for a in _ancestors(w))   # scrolls: asks for nothing
        if w.isVisibleTo(mw.centralWidget()) and not scrolled:
            text = (getattr(w, "text", None) and w.text()) or ""
            rows.append((w.minimumSizeHint().width(), type(w).__name__, w.objectName(), str(text)[:40]))
    for width, kind, name, text in sorted(rows, reverse=True)[:n]:
        print("      wide: %5d  %s %s %r" % (width, kind, name, text))


def run_states(tag):
    global stays_tag
    stays_tag = tag
    job = Job(tool="x", command="run", root="r", title=LONG)
    job.status, job.exit_code, job.warnings, job.error = "failed", 4, 12, LONG
    job.sessions = {"a night " + LONG[:60]: NOSPACE, "b night": NOSPACE + "2", "c": NOSPACE}
    mw.progress.show_job(job, None, ["stage number %d" % k for k in range(24)])
    stays("a failed run with a long message, long paths and 24 stages")
    job.status, job.error = "done", ""
    mw.progress.update_job()
    stays("the same run finished")
    job.status, job.review_message, job.resume_from = "paused", NOSPACE * 3, "stack"
    mw.progress.update_job()
    stays("a run paused for review with a long path in the banner")
    for lab in (mw.progress.title, mw.progress.msg, mw.progress.session_lab, mw.progress.status_more,
                mw.progress.banner_lab):
        lab.setText(LONG * 4)
    stays("5000 characters in each label of the progress panel that carries free text")
    for i in range(mw.tabs.count()):
        mw.tabs.setCurrentIndex(i)
        stays("the %s tab" % mw.tabs.tabText(i))
    mw.statusBar().showMessage(LONG)
    stays("a long status bar message")


run_states("")
# Text can be larger than on the test machine (another system font, display text scaling): the whole sequence
# again with a font twice the size. What asks for width must scale down by wrapping, eliding or breaking inside
# long words, not by chance of a small font.
_font = app.font()
# (24 px: twice a Linux machine's 12 px text)
from PySide6.QtGui import QFontInfo  # noqa: E402
_big = QFont(_font)
_big.setPixelSize(max(QFontInfo(_font).pixelSize(), 24))
app.setFont(_big)
app.processEvents()
run_states("at twice the text size: ")      # (no change on a machine whose text is that big already)
app.setFont(_font)
app.processEvents()
mw.close()
# destroy the window (and the Results tab's thumbnail thread pool) before the interpreter exits;
# left alive, Python 3.10 aborts at exit with a heap error after "PASSED"
mw.deleteLater()
app.processEvents()

print("\n%s" % ("PASSED" if not fails else "FAILED: %d" % len(fails)))
sys.exit(1 if fails else 0)
