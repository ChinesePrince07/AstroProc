"""Start the GUI."""
from __future__ import annotations

import datetime as dt
import sys
import traceback

from ..core.paths import IS_WINDOWS, app_dir, is_frozen


def _crash_log(text: str) -> str:
    p = app_dir() / "crash.log"
    try:
        with open(p, "a", encoding="utf-8") as fh:
            fh.write(f"\n===== {dt.datetime.now().isoformat(timespec='seconds')}\n{text}\n")
    except OSError:
        pass
    return str(p)


def pyside_missing(error: object, frozen: bool | None = None, platform: str | None = None) -> str:
    """What to say when PySide6 won't load, for the system AstroProc runs on (#124). From source, the one-click
    setup builds astrogui's .venv again: setup.bat on Windows, setup.command on macOS, setup.sh on Linux. A
    downloaded program has no .venv and no pip to repair, so it says to download it again."""
    frozen = is_frozen() if frozen is None else frozen
    platform = sys.platform if platform is None else platform
    head = f"AstroProc needs PySide6: {error}\n\n"
    if frozen:
        need = " On Linux it needs glibc 2.35 or newer (Ubuntu 22.04 or later)." if platform.startswith("linux") else ""
        return head + ("This download of AstroProc couldn't load its window library. Download it again from the "
                       f"Releases page on GitHub.{need}")
    setup = ("setup.bat" if platform.startswith("win") else "setup.command" if platform == "darwin"
             else "./setup.sh")
    return head + f"Run the one-click setup again: {setup}, at the top of the AstroProc folder."


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    if IS_WINDOWS:
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Astrophotography.AstroProc")
        except (AttributeError, OSError):
            pass
    try:
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QApplication, QMessageBox
    except ImportError as e:
        msg = pyside_missing(e)
        _crash_log(msg)
        print(msg, file=sys.stderr)
        return 2

    from ..core.state import AppSettings
    from .common import apply_ui_scale
    try:
        apply_ui_scale(AppSettings().get("ui_scale", 100))     # Qt reads it once, so before the QApplication
    except Exception:   # noqa: BLE001  (a bad settings file must not stop AstroProc from starting)
        pass
    app = QApplication(argv)
    app.setApplicationName("AstroProc")
    app.setOrganizationName("Astrophotography")
    # Wayland and Linux docks find the menu entry setup writes (astroproc.desktop), and with it the icon
    app.setDesktopFileName("astroproc")
    from .look import app_icon
    icon = app_icon()
    if icon is not None:
        app.setWindowIcon(icon)              # every window: title bar, taskbar, Alt-Tab, the dock
    from .common import apply_dark_theme, install_wheel_guard
    apply_dark_theme(app)
    install_wheel_guard(app)

    def excepthook(etype, value, tb):
        text = "".join(traceback.format_exception(etype, value, tb))
        path = _crash_log(text)
        try:
            QMessageBox.critical(None, "AstroProc error",
                                 f"Something went wrong (details saved in {path}):\n\n{text[-2500:]}")
        except Exception:   # noqa: BLE001
            print(text, file=sys.stderr)
    sys.excepthook = excepthook

    if is_frozen() and IS_WINDOWS:
        # PyInstaller points the DLL search path at its own folder; the tools' Pythons must not inherit it
        try:
            from PySide6.QtGui import QImageReader
            QImageReader.supportedImageFormats()      # load Qt's image plugins first
            import ctypes
            ctypes.windll.kernel32.SetDllDirectoryW(None)
        except (AttributeError, OSError):
            pass

    from .main_window import MainWindow
    win = MainWindow()
    win.show()
    QTimer.singleShot(0, win.ensure_library)     # the first start asks for the photo library
    win.request_tour_on_start()                  # then the tour, the first time (and after it gains steps)
    return app.exec()


def restart_command() -> tuple[str, list[str], str]:
    """How to start AstroProc again (program, arguments, working folder): the exe itself, or this Python
    with astrogui_main.py, as the launcher and setup start it."""
    from pathlib import Path
    if is_frozen():
        return sys.executable, [], str(Path(sys.executable).parent)
    gui = Path(__file__).resolve().parents[2]          # the folder holding astrogui_main.py
    return sys.executable, [str(gui / "astrogui_main.py")], str(gui)
