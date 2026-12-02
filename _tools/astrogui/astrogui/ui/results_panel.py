"""Results tab: browse _processed, thumbnails of the pictures, open review files."""
from __future__ import annotations

import html
import os
from pathlib import Path

from PySide6.QtCore import QDir, QObject, QRunnable, QSize, Qt, QThreadPool, Signal
from PySide6.QtGui import QIcon, QImage, QImageReader, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QDialog, QFileSystemModel, QFrame, QGraphicsPixmapItem,
                               QGraphicsScene, QGraphicsView, QHBoxLayout, QLabel, QListWidget,
                               QListWidgetItem, QPushButton, QSplitter, QTreeView, QVBoxLayout, QWidget)

from ..core import gearinfo, runs
from .common import ElidedLabel, FlowLayout, muted, open_path, show_in_folder

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp"}
OTHER_EXT = {".csv", ".json", ".txt", ".html", ".tif", ".tiff", ".fits", ".fit", ".mp4", ".gif", ".npz",
             ".npy", ".ser", ".md", ".log"}
THUMB = 200
MAX_IMAGES = 600
MAX_DEPTH = 4


class _Signals(QObject):
    loaded = Signal(str, int, QImage)


class _ThumbJob(QRunnable):
    def __init__(self, path: str, gen: int, signals: _Signals):
        super().__init__()
        self.path, self.gen, self.signals = path, gen, signals

    def run(self) -> None:
        r = QImageReader(self.path)
        r.setAutoTransform(True)
        sz = r.size()
        if sz.isValid() and sz.width() > 0 and sz.height() > 0:
            s = min(1.0, THUMB / max(sz.width(), sz.height()))
            r.setScaledSize(QSize(max(1, int(sz.width() * s)), max(1, int(sz.height() * s))))
        img = r.read()
        if not img.isNull():
            try:
                self.signals.loaded.emit(self.path, self.gen, img)
            except RuntimeError:
                pass    # the panel (and its signals) was closed while this picture loaded: nobody wants it now


class _ZoomView(QGraphicsView):
    def wheelEvent(self, ev) -> None:  # noqa: N802 (Qt name)
        f = 1.25 if ev.angleDelta().y() > 0 else 0.8
        self.scale(f, f)


class ImageViewer(QDialog):
    """Fit-to-window viewer; wheel to zoom, drag to pan, arrow keys for the next/previous picture."""

    def __init__(self, paths: list[str], index: int, parent=None):
        super().__init__(parent)
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)
        self.paths, self.index = paths, index
        self.resize(1200, 850)
        lay = QVBoxLayout(self)
        self.scene = QGraphicsScene(self)
        self.view = _ZoomView(self.scene)
        self.view.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.view.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        lay.addWidget(self.view, 1)
        row = FlowLayout()
        self.lab = ElidedLabel(min_width=80, hint_cap=640)
        self.lab.setObjectName("muted")
        row.addWidget(self.lab, 1)
        for text, fn in (("◀", lambda: self.step(-1)), ("Fit", self.fit), ("100%", self.actual),
                         ("▶", lambda: self.step(1)), ("Open", lambda: open_path(self.paths[self.index], self)),
                         ("Show in folder", lambda: show_in_folder(self.paths[self.index], self))):
            b = QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
        lay.addLayout(row)
        for key, d in ((Qt.Key.Key_Left, -1), (Qt.Key.Key_Right, 1)):
            sc = QShortcut(QKeySequence(key), self)
            sc.activated.connect(lambda d=d: self.step(d))
        self.item: QGraphicsPixmapItem | None = None
        self.load()

    def load(self) -> None:
        p = self.paths[self.index]
        pm = QPixmap(p)
        self.scene.clear()
        self.item = self.scene.addPixmap(pm)
        self.scene.setSceneRect(self.item.boundingRect())
        self.setWindowTitle(Path(p).name)
        self.lab.setText(f"{p}   ({pm.width()} x {pm.height()})   {self.index + 1}/{len(self.paths)}")
        self.fit()

    def step(self, d: int) -> None:
        if self.paths:
            self.index = (self.index + d) % len(self.paths)
            self.load()

    def fit(self) -> None:
        if self.item:
            self.view.resetTransform()
            self.view.fitInView(self.item, Qt.AspectRatioMode.KeepAspectRatio)

    def actual(self) -> None:
        self.view.resetTransform()

    def showEvent(self, ev) -> None:
        super().showEvent(ev)
        self.fit()


class ResultsPanel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.root: Path | None = None
        self.folder: Path | None = None
        self.tools_dir: Path | None = None      # set by the main window: where astrocore's history.py is
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(max(2, min(6, (os.cpu_count() or 4) // 2)))
        self.sig = _Signals()
        self.sig.loaded.connect(self._thumb_loaded)
        self.gen = 0
        self._items: dict[str, QListWidgetItem] = {}

        lay = QVBoxLayout(self)
        top = FlowLayout()
        self.path_lab = ElidedLabel(min_width=80, hint_cap=640)
        top.addWidget(self.path_lab, 1)
        self.sub_cb = QCheckBox("Include sub-folders")
        self.sub_cb.setChecked(True)
        self.sub_cb.toggled.connect(lambda: self.show_folder(self.folder))
        top.addWidget(self.sub_cb)
        for text, fn in (("Refresh", lambda: self.show_folder(self.folder)),
                         ("Open folder", lambda: self.folder and open_path(self.folder, self))):
            b = QPushButton(text)
            b.clicked.connect(fn)
            top.addWidget(b)
        self.history_btn = QPushButton("Optics history")
        self.history_btn.setToolTip("Star size, elongation, sky and the Moon per gear setup across nights, with a "
                                    "flag when a setup drifts (_processed\\_calibration\\optics_history.csv)")
        self.history_btn.clicked.connect(self.show_history)
        top.addWidget(self.history_btn)
        lay.addLayout(top)

        split = QSplitter(Qt.Orientation.Horizontal)
        self.model = QFileSystemModel(self)
        self.model.setFilter(QDir.Filter.AllDirs | QDir.Filter.NoDotAndDotDot)
        self.tree = QTreeView()
        self.tree.setModel(self.model)
        for c in (1, 2, 3):
            self.tree.hideColumn(c)
        self.tree.setHeaderHidden(True)
        self.tree.clicked.connect(lambda idx: self.show_folder(Path(self.model.filePath(idx))))
        self.tree.activated.connect(lambda idx: self.show_folder(Path(self.model.filePath(idx))))
        left = QSplitter(Qt.Orientation.Vertical)
        latest = QWidget()
        ll = QVBoxLayout(latest)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.addWidget(QLabel("<b>Latest runs</b>"))
        self.latest = QListWidget()
        self.latest.setToolTip("The newest runs of every tool, newest first. Click one to see what it produced.")
        self.latest.itemClicked.connect(self._latest_clicked)
        ll.addWidget(self.latest, 1)
        left.addWidget(latest)
        left.addWidget(self.tree)
        left.setSizes([230, 520])
        split.addWidget(left)

        right = QSplitter(Qt.Orientation.Vertical)
        top_right = QWidget()
        trl = QVBoxLayout(top_right)
        trl.setContentsMargins(0, 0, 0, 0)
        # what this run produced: counts, size, when (core/runs.py)
        self.sum_lab = QLabel()
        self.sum_lab.setWordWrap(True)
        self.sum_lab.setTextFormat(Qt.TextFormat.RichText)
        self.sum_lab.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.sum_lab.setStyleSheet("QLabel { border: 1px solid #454b55; border-radius: 4px; padding: 4px 8px; }")
        self.sum_lab.hide()
        trl.addWidget(self.sum_lab)
        # the gear the run used (gear.json, or "gear" in session.json), when the folder has a record
        self.gear_box = QFrame()
        self.gear_box.setObjectName("gearbox")
        self.gear_box.setStyleSheet("QFrame#gearbox { border: 1px solid #454b55; border-radius: 4px; }")
        gbl = QHBoxLayout(self.gear_box)
        gbl.setContentsMargins(8, 4, 8, 4)
        self.gear_lab = QLabel()
        self.gear_lab.setWordWrap(True)
        self.gear_lab.setTextFormat(Qt.TextFormat.RichText)
        self.gear_lab.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        gbl.addWidget(self.gear_lab, 1)
        gbtn = QVBoxLayout()
        self.gear_open = QPushButton("Open record")
        self.gear_open.setToolTip("Open the file the gear details come from")
        self.gear_open.clicked.connect(lambda: self._gear and open_path(self._gear.source, self))
        self.gear_csv = QPushButton("Focal lengths")
        self.gear_csv.setToolTip("The focal length measured in each frame (CSV)")
        self.gear_csv.clicked.connect(lambda: self._gear and self._gear.focal_csv
                                      and open_path(self._gear.focal_csv, self))
        gbtn.addWidget(self.gear_open)
        gbtn.addWidget(self.gear_csv)
        gbtn.addStretch(1)
        gbl.addLayout(gbtn)
        self.gear_box.hide()
        self._gear = None
        trl.addWidget(self.gear_box)
        self.images = QListWidget()
        self.images.setViewMode(QListWidget.ViewMode.IconMode)
        self.images.setIconSize(QSize(THUMB, THUMB))
        self.images.setGridSize(QSize(THUMB + 24, THUMB + 44))
        self.images.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.images.setMovement(QListWidget.Movement.Static)
        self.images.setWordWrap(True)
        self.images.setUniformItemSizes(True)
        self.images.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.images.itemDoubleClicked.connect(self._open_image)
        trl.addWidget(self.images, 1)
        right.addWidget(top_right)
        self.files = QListWidget()
        self.files.itemDoubleClicked.connect(lambda it: open_path(it.data(Qt.ItemDataRole.UserRole), self))
        self.files.setToolTip("Double-click to open (CSV files open in Excel, where you can edit manifest.csv etc.)")
        right.addWidget(self.files)
        right.setSizes([600, 180])
        split.addWidget(right)
        split.setSizes([280, 900])
        lay.addWidget(split, 1)
        self.note = muted()
        lay.addWidget(self.note)

    def show_history(self):
        """The optics history dialog for this library (astrocore.history's CSV); returns it."""
        from .history_dialog import HistoryDialog
        if self.root is None or self.tools_dir is None:
            return None
        dlg = HistoryDialog(self.tools_dir, self.root, self)
        dlg.show()
        return dlg

    def shutdown(self) -> None:
        """Drop queued thumbnail jobs and let the running ones finish, before the window goes away."""
        self.gen += 1
        self.pool.clear()
        self.pool.waitForDone(3000)

    # ---------------------------------------------------------------- folders
    def set_root(self, processed: Path) -> None:
        self.root = processed
        if not processed.exists():
            self.path_lab.setText(f"No results yet: {processed} appears after the first run. "
                                  f"Pick a tool, then Run now in the Run tab.")
            self.latest.clear()
            self.sum_lab.hide()
            return
        self.model.setRootPath(str(processed))
        self.tree.setRootIndex(self.model.index(str(processed)))
        self.refresh_latest()
        if self.folder is None or not str(self.folder).startswith(str(processed)):
            self.show_folder(processed)

    def select_folder(self, folder: str | Path) -> None:
        p = Path(folder)
        if self.root and not self.model.rootPath():
            self.set_root(self.root)
        idx = self.model.index(str(p))
        if idx.isValid():
            self.tree.setCurrentIndex(idx)
            self.tree.scrollTo(idx)
            parent = idx.parent()
            for _ in range(64):
                if not parent.isValid():
                    break
                self.tree.expand(parent)
                parent = parent.parent()
        self.show_folder(p)

    def show_folder(self, folder: Path | None) -> None:
        if folder is None:
            return
        self.folder = folder
        self.path_lab.setText(str(folder))
        self._show_summary(folder)
        self._show_gear(folder)
        self.gen += 1
        self.pool.clear()           # thumbnails still queued for the previous folder are not wanted
        self.images.clear()
        self.files.clear()
        self._items = {}
        imgs, others = self._scan(folder)
        self._paths = imgs
        for p in imgs:
            rel = os.path.relpath(p, folder)
            it = QListWidgetItem(rel.replace(os.sep, " / "))
            it.setData(Qt.ItemDataRole.UserRole, p)
            it.setToolTip(p)
            it.setSizeHint(QSize(THUMB + 20, THUMB + 40))
            self.images.addItem(it)
            self._items[p] = it
            self.pool.start(_ThumbJob(p, self.gen, self.sig))
        for p in others:
            it = QListWidgetItem(os.path.relpath(p, folder))
            it.setData(Qt.ItemDataRole.UserRole, p)
            self.files.addItem(it)
        more = f" (first {MAX_IMAGES} shown)" if len(imgs) >= MAX_IMAGES else ""
        self.note.setText(f"{len(imgs)} pictures{more}, {len(others)} other files. Double-click a picture to "
                          f"view it; arrow keys step through them.")

    def refresh_latest(self) -> None:
        """The newest runs of every tool (the list at the top left)."""
        self.latest.clear()
        if not self.root:
            return
        found = runs.find_runs(self.root)
        for r in found:
            it = QListWidgetItem(r.label)
            it.setData(Qt.ItemDataRole.UserRole, str(r.path))
            it.setToolTip(str(r.path))
            self.latest.addItem(it)
        if not found:
            it = QListWidgetItem("(no runs yet)")
            it.setFlags(Qt.ItemFlag.NoItemFlags)
            self.latest.addItem(it)

    def _latest_clicked(self, item: QListWidgetItem) -> None:
        p = item.data(Qt.ItemDataRole.UserRole)
        if p:
            self.select_folder(p)

    def _show_summary(self, folder: Path) -> None:
        """What the run in this folder (or the folder itself) produced."""
        try:
            s = runs.summarize(folder, self.root)
        except Exception:   # noqa: BLE001 - an odd folder must never break browsing
            self.sum_lab.hide()
            return
        if not (s.pictures or s.files):
            self.sum_lab.setText("<b>Nothing produced here yet</b> (no pictures or files in this folder).")
            self.sum_lab.show()
            return
        lines = [html.escape(t, quote=False) for t in runs.summary_lines(s)]
        if s.gear_warnings:
            n = s.gear_warnings
            lines.append(f"<span style='color:#f0b429'>{n} gear warning{'s' if n != 1 else ''} (see below)</span>")
        self.sum_lab.setText("<b>This run produced</b><br>" + "<br>".join(lines))
        self.sum_lab.show()

    def _show_gear(self, folder: Path) -> None:
        """The gear the run in this folder (or the one above it) used, from the tool's own record."""
        try:
            info = gearinfo.find(folder, self.root)
        except Exception:   # noqa: BLE001 - an odd file must never break browsing
            info = None
        self._gear = info
        if not info or not info.lines:
            self.gear_box.hide()
            return
        colour = {"warning": "#f0b429", "ok": "#4cc38a"}
        rows = []
        for ln in info.lines:
            t = html.escape(ln.text, quote=False)
            c = colour.get(ln.kind)
            rows.append(f"<span style='color:{c}'>{t}</span>" if c else t)
        head = f"<b>Gear</b> <span style='color:#9aa5b1'>({html.escape(info.source.name, quote=False)})</span>"
        self.gear_lab.setText(head + "<br>" + "<br>".join(rows))
        self.gear_csv.setVisible(info.focal_csv is not None)
        self.gear_box.show()

    def _scan(self, folder: Path):
        imgs, others = [], []
        if not folder.is_dir():
            return imgs, others
        max_depth = MAX_DEPTH if self.sub_cb.isChecked() else 0

        def walk(d: Path, depth: int):
            try:
                entries = sorted(os.scandir(d), key=lambda e: e.name.lower())
            except OSError:
                return
            subdirs = []
            for e in entries:
                if e.is_dir(follow_symlinks=False):
                    if not e.name.startswith((".", "_tmp")):
                        subdirs.append(Path(e.path))
                    continue
                ext = os.path.splitext(e.name)[1].lower()
                if ext in IMAGE_EXT and len(imgs) < MAX_IMAGES:
                    imgs.append(e.path)
                elif ext in OTHER_EXT and depth <= 1:
                    others.append(e.path)
            if depth < max_depth:
                for sd in subdirs:
                    walk(sd, depth + 1)
        walk(folder, 0)

        def rank(p: str):
            parts = Path(p).parts
            return (0 if "finished" in parts else 1, p.lower())
        imgs.sort(key=rank)
        return imgs, others

    def _thumb_loaded(self, path: str, gen: int, img: QImage) -> None:
        if gen != self.gen:
            return
        it = self._items.get(path)
        if it:
            it.setIcon(QIcon(QPixmap.fromImage(img)))

    def _open_image(self, item: QListWidgetItem) -> None:
        p = item.data(Qt.ItemDataRole.UserRole)
        paths = getattr(self, "_paths", [p])
        idx = paths.index(p) if p in paths else 0
        dlg = ImageViewer(paths, idx, self)
        dlg.show()
