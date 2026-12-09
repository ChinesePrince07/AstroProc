"""The Help tab: the guides and READMEs, read inside AstroProc.

A list of documents on the left (the suite's guides, then each tool's README and changelog), a
reader on the right. Markdown is drawn by Qt itself, pictures and tables included. Links between
documents open in the reader, web links in the browser, anything else (a folder, say) in the system's
file manager. Which files are listed, and where they are read from, is `core/helpdocs.py`.
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QFont, QImage, QTextCursor
from PySide6.QtWidgets import (QLineEdit, QListWidget, QListWidgetItem,
                               QPushButton, QSplitter, QTextBrowser, QVBoxLayout, QWidget)

from ..core import helpdocs
from ..core.helpdocs import Doc
from . import look
from .common import FlowLayout, muted, open_path, open_url, scaled_font, set_applies, tool_title

START_DOC = "docs/USER-GUIDE.md"
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp")
MAX_IMAGE_WIDTH = 900               # wider pictures are shown scaled down, so they never need a sideways scroll


class DocBrowser(QTextBrowser):
    """A QTextBrowser that shows big pictures at a size that fits."""

    def loadResource(self, rtype, name):  # noqa: N802 (Qt name)
        res = super().loadResource(rtype, name)
        try:
            if name.path().lower().endswith(IMAGE_SUFFIXES):
                img = res if isinstance(res, QImage) else QImage.fromData(bytes(res))
                if not img.isNull() and img.width() > MAX_IMAGE_WIDTH:
                    return img.scaledToWidth(MAX_IMAGE_WIDTH, Qt.TransformationMode.SmoothTransformation)
        except Exception:   # noqa: BLE001 - show the picture as it is rather than none
            pass
        return res


BACK_WHY = "No page before this one yet: follow a link first."
FWD_WHY = "No page after this one: Back first, then Forward returns."


class HelpPanel(QWidget):
    tour_requested = Signal()                        # Take the tour (the main window shows it)

    def __init__(self):
        super().__init__()
        self.tools_dir: Path | None = None
        self.docs: dict[str, Doc] = {}               # rel -> Doc, in list order
        self._current: Path | None = None            # the file in the reader
        self._root: Path | None = None               # the folder it was found under (the suite root)

        self.list = QListWidget()
        self.list.setMinimumWidth(200)
        # a long name ends in "…" (whole in its tooltip) instead of the list scrolling sideways
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.list.currentItemChanged.connect(self._item_selected)

        self.back_btn = QPushButton()
        self.fwd_btn = QPushButton()
        look.decorate(self.back_btn, "left", "Back", "◀")
        if not look.decorate(self.fwd_btn, "right", "Forward"):
            self.fwd_btn.setText("Forward ▶")
        self.fwd_btn.setLayoutDirection(Qt.LayoutDirection.RightToLeft)       # the arrow after the word
        self.start_btn = QPushButton("User guide")
        self.start_btn.setToolTip("Back to the start of the user guide")
        self.tour_btn = QPushButton("Take the tour")
        self.tour_btn.setToolTip("A short walk around the window, ending with a run on the sample library")
        self.tour_btn.clicked.connect(lambda *_: self.tour_requested.emit())
        self.find_edit = QLineEdit()
        self.find_edit.setPlaceholderText("Find in this page")
        self.find_edit.setClearButtonEnabled(True)
        self.find_btn = QPushButton("Find next")
        self.find_btn.setToolTip("The next place on this page with the text (Enter in the box does the same)")
        self.note = muted()

        self.browser = DocBrowser()
        self.browser.setOpenLinks(False)
        self.browser.setOpenExternalLinks(False)
        self.browser.setFont(scaled_font(self.browser.font(), rel=1.1))      # reading text, a little larger

        self.back_btn.setToolTip("The page before this one")
        self.fwd_btn.setToolTip("The page after this one")
        set_applies(self.back_btn, False, BACK_WHY)
        set_applies(self.fwd_btn, False, FWD_WHY)
        self.back_btn.clicked.connect(lambda *_: self.browser.backward())
        self.fwd_btn.clicked.connect(lambda *_: self.browser.forward())
        self.start_btn.clicked.connect(lambda *_: self.show_rel(START_DOC))
        self.browser.backwardAvailable.connect(lambda on: set_applies(self.back_btn, on, BACK_WHY))
        self.browser.forwardAvailable.connect(lambda on: set_applies(self.fwd_btn, on, FWD_WHY))
        self.browser.sourceChanged.connect(self._source_changed)
        self.browser.anchorClicked.connect(self._link_clicked)
        self.find_edit.returnPressed.connect(self.find_next)
        self.find_btn.clicked.connect(lambda *_: self.find_next())

        bar = FlowLayout()
        self.find_edit.setMinimumWidth(120)
        for w in (self.back_btn, self.fwd_btn, self.start_btn, self.tour_btn):
            bar.addWidget(w)
        bar.addStretch(1)
        bar.addWidget(self.find_edit, 1)
        bar.addWidget(self.find_btn)
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.addLayout(bar)
        rl.addWidget(self.note)
        rl.addWidget(self.browser, 1)

        split = QSplitter(Qt.Orientation.Horizontal)
        split.addWidget(self.list)
        split.addWidget(right)
        split.setSizes([240, 900])
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.addWidget(split, 1)

    # ---------------------------------------------------------------- the list
    def set_tools(self, tools_dir: Path | str | None, tools: dict) -> None:
        """(Re)build the list: the suite's documents, then each tool's own."""
        self.tools_dir = Path(tools_dir) if tools_dir else None
        keep = self._current
        self.docs = {}
        self.list.blockSignals(True)
        self.list.clear()
        self._header("AstroProc", look.app_icon())
        for d in helpdocs.suite_docs(self.tools_dir):
            self._entry(d, d.title)
        for name, t in tools.items():
            found = helpdocs.tool_docs(name, t.folder)
            if found:
                self._header(tool_title(t), look.tool_icon(t))          # as the tool list names it
                for d in found:
                    self._entry(d, d.title)
        self.list.blockSignals(False)
        if keep is not None:
            self._select_path(keep)
        elif self._current is None and START_DOC in self.docs:
            self.show_rel(START_DOC)

    def _header(self, text: str, icon=None) -> None:
        it = QListWidgetItem(text)
        if icon is not None:
            it.setIcon(icon)
        f = QFont()
        f.setBold(True)
        it.setFont(f)
        # enabled but not selectable: with no flags at all the heading and its icon were drawn greyed out
        it.setFlags(Qt.ItemFlag.ItemIsEnabled)
        it.setToolTip(text)
        self.list.addItem(it)

    def _entry(self, d: Doc, label: str) -> None:
        it = QListWidgetItem("   " + label)
        it.setData(Qt.ItemDataRole.UserRole, d.rel)
        it.setToolTip(str(d.path))
        self.list.addItem(it)
        self.docs[d.rel] = d

    def _select_path(self, path: Path) -> None:
        """Highlight the list entry for `path`, or none when it isn't one of them."""
        self.list.blockSignals(True)
        try:
            self.list.setCurrentRow(-1)
            for i in range(self.list.count()):
                rel = self.list.item(i).data(Qt.ItemDataRole.UserRole)
                if rel and rel in self.docs and self.docs[rel].path == path:
                    self.list.setCurrentRow(i)
                    break
        finally:
            self.list.blockSignals(False)

    def _item_selected(self, item, _prev=None) -> None:
        rel = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        if rel in self.docs:
            self._show(self.docs[rel].path, self._root_of(self.docs[rel].path))

    # ---------------------------------------------------------------- showing a document
    def show_rel(self, rel: str) -> bool:
        """Show a document by its path under the suite root (docs/USER-GUIDE.md, cometproc/README.md)."""
        d = self.docs.get(rel)
        path = d.path if d else helpdocs.find_doc(rel, self.tools_dir)
        if path is None:
            self.note.setText(f"There is no {rel} in the tools folder. If the tool is new or was moved, press "
                              f"Reload tools (F5).")
            return False
        self._show(path, self._root_of(path))
        return True

    def show_tool_readme(self, tool, parent=None) -> None:
        """The Run tab's README button: the tool's README, here."""
        if not self.show_rel(f"{tool.name}/README.md"):
            # said once, in the Help tab's own line (a message box said it a second time)
            self.note.setText(f"{tool_title(tool)} has no README.md in {tool.folder}. Its folder (Tool folder, in the "
                              f"Run tab) may have other notes; Check setup says whether the tool is complete.")

    def _root_of(self, path: Path) -> Path | None:
        bases = [self.tools_dir, helpdocs.bundled_dir()]
        for base in bases:
            if base is not None:
                base = Path(base)
                # a top-level document (README.md...) one level above _tools belongs to that _tools
                if path.name in helpdocs.ROOT_DOCS and path.parent == base.parent:
                    return base
                try:
                    path.relative_to(base)
                    return base
                except ValueError:
                    continue
        return None

    def _show(self, path: Path, root: Path | None) -> None:
        self._current, self._root = path, root
        self.note.setText("")
        self._select_path(path)
        self.browser.setSource(QUrl.fromLocalFile(str(path)))

    def _source_changed(self, url) -> None:
        """Back/Forward moved the reader: keep our idea of the current file, and the list, in step."""
        p = Path(url.toLocalFile()) if url is not None and url.toLocalFile() else None
        if p is not None and p != self._current:
            self._current, self._root = p, self._root_of(p)
            self._select_path(p)

    # ---------------------------------------------------------------- links
    def _link_clicked(self, url) -> None:
        self.follow(url.toLocalFile() if url.isLocalFile() else url.toString())

    def follow(self, href: str) -> None:
        if helpdocs.is_web_link(href):
            open_url(href)
            return
        path, frag = helpdocs.split_link(href)
        if not path and frag:
            self.browser.scrollToAnchor(frag)
            return
        if self._current is None:
            return
        target = helpdocs.resolve_link(self._current, self._root, path, self.tools_dir)
        if target is None:
            self.note.setText(f"That link points to {path}, which isn't there. The other documents in the list still "
                              f"work.")
        elif helpdocs.is_markdown(target):
            self._show(target, self._root_of(target) or self._root)
            if frag:
                self.browser.scrollToAnchor(frag)
        else:
            open_path(target, self)             # a folder or a picture: the file manager / viewer

    # ---------------------------------------------------------------- find
    def find_next(self) -> bool:
        text = self.find_edit.text()
        if not text:
            return False
        if self.browser.find(text):
            return True
        cur = self.browser.textCursor()                 # not found below here: wrap round to the top
        cur.movePosition(QTextCursor.MoveOperation.Start)
        self.browser.setTextCursor(cur)
        found = self.browser.find(text)
        self.note.setText("" if found else f"“{text}” isn't on this page.")
        return found
