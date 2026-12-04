"""`AstroProc --selftest [REPORT_FILE]`: start the program's window without showing it and say what happened.

For a freshly built AstroProc (setup, and the build workflow on GitHub): it proves that the built program
starts, that everything the window needs was bundled, and that it finds the `_tools` folder it sits beside.
It uses a throw-away settings folder and Qt's offscreen platform, so it opens no window and leaves your
settings alone. The result goes to REPORT_FILE (a windowed program on Windows has no console to print to)
and is printed too; the exit code is 0 when everything worked, 1 when not.
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import traceback


def run(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    report = args[1] if len(args) > 1 and args[0] == "--selftest" else None
    lines: list[str] = []
    ok = True
    home = tempfile.mkdtemp(prefix="astroproc_selftest_")
    os.environ["ASTROPROC_HOME"] = home
    os.environ["ASTROGUI_NO_OPEN"] = "1"
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    try:
        from .core.paths import default_tools_dir, is_frozen
        tools = default_tools_dir()
        lines.append(f"frozen: {is_frozen()}")
        lines.append(f"tools folder: {tools}")
        if tools.name != "_tools":
            ok = False
            lines.append("FAIL: no _tools folder was found beside the program")
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication(["AstroProc"])
        from .ui.main_window import MainWindow
        win = MainWindow()
        win.show()
        for _ in range(5):
            app.processEvents()
        win.close()
        lines.append("window: opened and closed")
        # the pictures were bundled and Qt can draw them (the SVG plugin, the .ico reader)
        from .ui import look
        missing = [n for n, ic in (("app icon", look.app_icon()), ("arrow icon", look.icon("up")),
                                   ("tool icon", look.tool_icon_by_art("planetary")),
                                   ("status icon", look.status_icon("done"))) if ic is None]
        if missing:
            ok = False
            lines.append("FAIL: pictures not found or not drawable: " + ", ".join(missing))
        else:
            lines.append("icons: app, arrows, tools and statuses draw")
    except Exception:       # noqa: BLE001 (whatever went wrong is the report)
        ok = False
        lines.append("FAIL:\n" + traceback.format_exc())
    finally:
        shutil.rmtree(home, ignore_errors=True)
    lines.append("selftest ok" if ok else "selftest FAILED")
    text = "\n".join(lines) + "\n"
    if report:
        try:
            with open(report, "w", encoding="utf-8") as fh:
                fh.write(text)
        except OSError:
            pass
    try:
        sys.stdout.write(text)
    except (AttributeError, OSError):       # no console (windowed program)
        pass
    return 0 if ok else 1
