"""AstroProc's own settings dialog, and the About box."""
from __future__ import annotations

import html
import os
import sys
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QGroupBox,
                               QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton,
                               QVBoxLayout, QWidget)

from .. import __version__
from ..core.paths import app_dir
from . import look
from .common import (DEFAULT_UI_SCALE, STATUS_COLOUR, UI_SCALES, FlowLayout, WrapLabel, clamp_ui_scale, muted, open_path,
                     tool_title)


def _path_row(le: QLineEdit, title: str, parent: QWidget) -> QWidget:
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    h.addWidget(le, 1)
    b = QPushButton("Browse…")
    b.setToolTip(f"Choose the {title.lower()}")

    def pick():
        d = QFileDialog.getExistingDirectory(parent, title, le.text())
        if d:
            le.setText(str(Path(d)))
    b.clicked.connect(pick)
    h.addWidget(b)
    return w


LIBRARY_QUESTION = (
    "Choose your photo library: the folder that holds your photos, one folder per object.\n\n"
    "All results go into one _processed folder inside it. Your photos are not moved or changed.\n\n"
    "If you don't have a library yet, you can choose the AstroProc folder (the one holding _tools) "
    "and build it there.")


def ask_for_library(parent: QWidget, start: str) -> str:
    """Explain what the photo library is, then pick its folder. "" when the user doesn't choose one."""
    box = QMessageBox(parent)
    box.setWindowTitle("Choose your photo library")
    box.setText(LIBRARY_QUESTION)
    pick = box.addButton("Choose folder…", QMessageBox.ButtonRole.AcceptRole)
    box.addButton("Not now", QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(pick)
    box.exec()
    if box.clickedButton() is not pick:
        return ""
    return QFileDialog.getExistingDirectory(parent, "Photo library", start)


class AppSettingsDialog(QDialog):
    def __init__(self, library: str, tools_dir: str, tool_names: list[str], overrides: dict[str, str],
                 parent=None, ui_scale: int = DEFAULT_UI_SCALE, titles: dict[str, str] | None = None):
        super().__init__(parent)
        self.setWindowTitle("AstroProc settings")
        self.resize(760, 480)
        lay = QVBoxLayout(self)
        g = QGroupBox("Folders")
        f = QFormLayout(g)
        self.library = QLineEdit(library)
        f.addRow("Photo library:", _path_row(self.library, "Photo library", self))
        f.addRow("", muted("Results go into a _processed folder inside it, and the Results tab shows them. New runs "
                           "start with this folder."))
        self.tools_dir = QLineEdit(tools_dir)
        f.addRow("Tools folder:", _path_row(self.tools_dir, "Tools folder", self))
        f.addRow("", muted(f"The folder that holds the tools: each sub-folder with a Python package in it "
                           f"(name{os.sep}__main__.py) is one."))
        lay.addWidget(g)

        g2 = QGroupBox("Python per tool")
        f2 = QFormLayout(g2)
        f2.addRow(muted("Leave a box empty for the usual: the tool's own environment (.venv), else "
                        + ("py -3.13" if sys.platform == "win32" else "python3") + ". Type a Python only to run a "
                        "tool with another one."))
        self.overrides: dict[str, QLineEdit] = {}
        example = (r"e.g. C:\Python313\python.exe   or   py -3.13" if sys.platform == "win32"
                   else "e.g. /usr/bin/python3.13")
        for name in tool_names:
            le = QLineEdit(overrides.get(name, ""))
            le.setPlaceholderText(example)
            lab = QLabel(f"{(titles or {}).get(name, name)}:")
            lab.setToolTip(f"The tool in the {name} folder")
            f2.addRow(lab, le)
            self.overrides[name] = le
        lay.addWidget(g2)

        g3 = QGroupBox("Appearance")
        f3 = QFormLayout(g3)
        self.scale = QComboBox()
        for pct in UI_SCALES:
            self.scale.addItem(f"{pct} %", pct)
        self._scale0 = clamp_ui_scale(ui_scale)
        self.scale.setCurrentIndex(max(self.scale.findData(self._scale0), 0)
                                   if self._scale0 in UI_SCALES else self.scale.findData(DEFAULT_UI_SCALE))
        self.scale.setToolTip("Makes all of AstroProc bigger or smaller: text, buttons and pictures")
        f3.addRow("UI scale:", self.scale)
        f3.addRow("", muted("Bigger text and controls for a high-resolution screen, or smaller to fit more. "
                            "Applies when AstroProc starts again (you are asked whether to restart now)."))
        lay.addWidget(g3)

        row = QHBoxLayout()
        b = QPushButton("Open AstroProc's data folder")
        b.setToolTip("Profiles, run logs, the queue and this window's settings")
        b.clicked.connect(lambda: open_path(app_dir(), self))
        row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addStretch(1)
        # a folder that doesn't exist is said here, before OK takes it (a run then failed with "doesn't exist")
        self.problem = WrapLabel()
        self.problem.setStyleSheet(f"color: {STATUS_COLOUR['failed']}")
        self.problem.hide()
        lay.addWidget(self.problem)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        # as tall as the contents ask for: at 480 px the rows of "Python per tool" were squeezed below a line
        # edit's height (their text cut off) as soon as there were seven tools
        self.resize(760, max(480, int(self.sizeHint().height())))

    def accept(self) -> None:
        bad = [f"The {what} {p} doesn't exist." for what, p in (("photo library", self.library.text().strip()),
                                                              ("tools folder", self.tools_dir.text().strip()))
               if p and not Path(p).is_dir()]
        if bad:
            self.problem.setText("⚠ " + " ".join(bad) + " Pick it with Browse…, or clear the box.")
            self.problem.show()
            return
        super().accept()

    def values(self) -> tuple[str, str, dict[str, str]]:
        return (self.library.text().strip(), self.tools_dir.text().strip(),
                {k: le.text().strip() for k, le in self.overrides.items() if le.text().strip()})

    def ui_scale(self) -> int:
        """The UI scale picked, in percent."""
        return int(self.scale.currentData() or DEFAULT_UI_SCALE)


class AboutDialog(QDialog):
    """About AstroProc: the icon, the version, the tools found and their versions, the licence, the credits."""
    help_requested = Signal(str)          # a document to show in the Help tab

    def __init__(self, tools: dict, parent=None):
        super().__init__(parent)
        self.setWindowTitle("About AstroProc")
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        self.pic = QLabel()
        pm = look.pixmap(look.app_icon(), 96, self)
        if pm is not None:
            self.pic.setPixmap(pm)
        top.addWidget(self.pic, 0, Qt.AlignmentFlag.AlignTop)
        head = QVBoxLayout()
        title = QLabel(f"AstroProc {html.escape(__version__)}")
        title.setObjectName("title")
        head.addWidget(title)
        head.addWidget(muted("Astrophotography processing tools: planetary, deep-sky, comet, eclipse, solar and "
                             "lunar processing, and a target planner, in one window."))
        top.addLayout(head, 1)
        lay.addLayout(top)
        rows = "".join(f"<tr><td>{html.escape(tool_title(t))}&nbsp;&nbsp;</td><td>{html.escape(t.name)}</td>"
                       f"<td>&nbsp;&nbsp;{html.escape(t.version or '')}</td></tr>"
                       for t in tools.values()) if tools else ""
        self.tools_lab = QLabel(f"<table>{rows}</table>" if rows else "No tools found yet.")
        self.tools_lab.setTextFormat(Qt.TextFormat.RichText)
        self.tools_lab.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addWidget(self.tools_lab)
        lay.addWidget(muted("MIT licensed (LICENSE in the AstroProc folder). The catalogues, maps and online data "
                            "it uses keep their own terms: see Data credits."))
        row = FlowLayout(right=True)
        for text, rel in (("User guide", "docs/USER-GUIDE.md"), ("Data credits", "DATA-CREDITS.md")):
            b = QPushButton(text)
            b.clicked.connect(lambda _=False, r=rel: (self.help_requested.emit(r), self.close()))
            row.addWidget(b)
        row.addStretch(1)
        close = QPushButton("Close")
        close.setDefault(True)
        close.clicked.connect(self.close)
        row.addWidget(close)
        lay.addLayout(row)
        self.resize(520, max(300, int(self.sizeHint().height())))
