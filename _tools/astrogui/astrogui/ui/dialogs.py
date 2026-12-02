"""AstroProc's own settings dialog."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QGroupBox,
                               QHBoxLayout, QLineEdit, QMessageBox, QPushButton,
                               QVBoxLayout, QWidget)

from ..core.paths import app_dir
from .common import DEFAULT_UI_SCALE, UI_SCALES, clamp_ui_scale, muted, open_path


def _path_row(le: QLineEdit, title: str, parent: QWidget) -> QWidget:
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    h.addWidget(le, 1)
    b = QPushButton("Browse…")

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
                 parent=None, ui_scale: int = DEFAULT_UI_SCALE):
        super().__init__(parent)
        self.setWindowTitle("AstroProc settings")
        self.resize(760, 480)
        lay = QVBoxLayout(self)
        g = QGroupBox("Folders")
        f = QFormLayout(g)
        self.library = QLineEdit(library)
        f.addRow("Photo library:", _path_row(self.library, "Photo library", self))
        f.addRow("", muted("Results are browsed in <library>\\_processed. New runs start with this folder."))
        self.tools_dir = QLineEdit(tools_dir)
        f.addRow("Tools folder:", _path_row(self.tools_dir, "Tools folder", self))
        f.addRow("", muted("Every sub-folder holding a Python package <name>\\__main__.py is a tool."))
        lay.addWidget(g)

        g2 = QGroupBox("Python per tool (leave empty for automatic: the tool's .venv, else py -3.13)")
        f2 = QFormLayout(g2)
        self.overrides: dict[str, QLineEdit] = {}
        for name in tool_names:
            le = QLineEdit(overrides.get(name, ""))
            le.setPlaceholderText(r"e.g. C:\Python311\python.exe   or   py -3.11")
            f2.addRow(f"{name}:", le)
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
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def values(self) -> tuple[str, str, dict[str, str]]:
        return (self.library.text().strip(), self.tools_dir.text().strip(),
                {k: le.text().strip() for k, le in self.overrides.items() if le.text().strip()})

    def ui_scale(self) -> int:
        """The UI scale picked, in percent."""
        return int(self.scale.currentData() or DEFAULT_UI_SCALE)
