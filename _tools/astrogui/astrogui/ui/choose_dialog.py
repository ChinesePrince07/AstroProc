"""Choose... : tick what to process from the list the tool makes of the folder (its list command)."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, Qt, Signal
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QLineEdit, QProgressBar,
                               QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout)

from ..core.choose import ListRun, children_of, collapse, default_ticks, expand, leaves, summary
from .common import STATUS_COLOUR, FlowLayout, WrapLabel, adjustable_columns, muted, tool_title

ERROR = STATUS_COLOUR["failed"]

ID_ROLE = Qt.ItemDataRole.UserRole


class _Bridge(QObject):
    progress = Signal(str)
    done = Signal(object, object)          # items or None, error or None


class ChooseDialog(QDialog):
    """Lists what `tool` would process in `root` and lets you tick some. After exec(), `chosen` is the
    list of --only ids ([] = everything the tool finds, i.e. no --only)."""

    def __init__(self, tool, spec: dict, root: str, config: dict | None, current: list[str] | None = None,
                 parent=None):
        super().__init__(parent)
        self.setWindowTitle(spec.get("title") or f"Choose what {tool_title(tool)} processes")
        self.resize(760, 560)
        self.tool, self.spec, self.root = tool, spec, root
        self.current = list(current or [])
        self.items: list[dict] = []
        self.chosen: list[str] | None = None
        self.error: str | None = None
        self._nodes: dict[str, QTreeWidgetItem] = {}
        self._filling = False

        lay = QVBoxLayout(self)
        lay.addWidget(muted(spec.get("help") or "Tick what to process."))
        self.where = muted(f"In {root}")
        lay.addWidget(self.where)
        self.status = WrapLabel(f"Finding what {tool_title(tool)} would process…")
        lay.addWidget(self.status)
        self.busy = QProgressBar()
        self.busy.setRange(0, 0)
        lay.addWidget(self.busy)

        frow = FlowLayout()
        self.filter = QLineEdit()
        self.filter.setMinimumWidth(160)
        self.filter.setPlaceholderText("Filter (part of a name)")
        self.filter.textChanged.connect(self._apply_filter)
        self.filter.installEventFilter(self)       # Enter goes to the list (it pressed OK and closed the dialog)
        frow.addWidget(self.filter, 1)
        for text, fn in (("Tick all", self._tick_all), ("Tick none", self._tick_none),
                         ("Tick not done", self._tick_not_done)):
            b = QPushButton(text)
            b.setAutoDefault(False)                # only OK answers Enter
            b.clicked.connect(fn)
            frow.addWidget(b)
        lay.addLayout(frow)

        self.tree = QTreeWidget()
        self.tree.setColumnCount(3)
        self.tree.setHeaderLabels(["Name", "Details", "Newest results"])
        self.columns = adjustable_columns(self.tree, "choose", [300, 240, None])
        self.tree.itemChanged.connect(self._item_changed)
        lay.addWidget(self.tree, 1)
        self.count = muted("")
        lay.addWidget(self.count)

        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self._accept)
        self.buttons.rejected.connect(self.reject)
        lay.addWidget(self.buttons)
        self._set_ready(False)

        self._bridge = _Bridge()
        self._bridge.progress.connect(self.status.setText)
        self._bridge.done.connect(self._listed)
        self.run = ListRun(tool, spec, root, config, on_progress=self._bridge.progress.emit,
                           on_done=self._bridge.done.emit)
        self.run.start()

    # ---------------------------------------------------------------- listing
    def _set_ready(self, ready: bool) -> None:
        self.tree.setEnabled(ready)
        self.filter.setEnabled(ready)
        ok = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        if ok is not None:
            ok.setEnabled(ready)

    def _listed(self, items, error) -> None:
        self.busy.hide()
        if error or items is None:
            self.error = error or "nothing listed"
            self.status.setText(f"<span style='color:{ERROR}'>⚠ The list couldn't be made: {self.error}</span> "
                                "Check the folder, or Cancel and run the whole folder.")
            return
        self.items = items
        if not items:
            self.status.setText(f"{tool_title(self.tool)} found nothing to process in this folder. Cancel and pick "
                                "another folder.")
            return
        self.status.setText("Tick what to process. A parent stands for everything under it.")
        self._fill(expand(items, self.current) if self.current else default_ticks(items))
        self._set_ready(True)

    def _fill(self, ticked: set[str]) -> None:
        self._filling = True
        self.tree.clear()
        self._nodes = {}
        kids = children_of(self.items)
        by_id = {i["id"]: i for i in self.items}

        def make(iid, parent_node):
            it = by_id[iid]
            node = QTreeWidgetItem([it.get("label") or iid, it.get("detail") or "", it.get("done") or ""])
            node.setData(0, ID_ROLE, iid)
            node.setToolTip(0, iid)
            flags = node.flags() | Qt.ItemFlag.ItemIsUserCheckable
            if kids.get(iid):
                flags |= Qt.ItemFlag.ItemIsAutoTristate
            node.setFlags(flags)
            if parent_node is None:
                self.tree.addTopLevelItem(node)
            else:
                parent_node.addChild(node)
            self._nodes[iid] = node
            for c in kids.get(iid, []):
                make(c, node)
            if not kids.get(iid):
                node.setCheckState(0, Qt.CheckState.Checked if iid in ticked else Qt.CheckState.Unchecked)
            return node
        for top in kids.get(None, []):
            make(top, None)
        # parents take their state from their children (auto-tristate), deepest first
        for iid in reversed([i["id"] for i in self.items]):
            if kids.get(iid):
                self._sync_parent(iid, kids)
        for iid, node in self._nodes.items():
            node.setExpanded(len(self.items) <= 60 or by_id[iid].get("parent") is None)
        self._filling = False
        self._update_count()

    def _sync_parent(self, iid, kids) -> None:
        states = {self._nodes[c].checkState(0) for c in kids[iid]}
        if states == {Qt.CheckState.Checked}:
            st = Qt.CheckState.Checked
        elif states == {Qt.CheckState.Unchecked}:
            st = Qt.CheckState.Unchecked
        else:
            st = Qt.CheckState.PartiallyChecked
        self._nodes[iid].setCheckState(0, st)

    # ---------------------------------------------------------------- ticking
    def ticked(self) -> set[str]:
        return {i for i in leaves(self.items)
                if i in self._nodes and self._nodes[i].checkState(0) == Qt.CheckState.Checked}

    def set_ticked(self, ids) -> None:
        """Tick exactly these leaves (for tests and the buttons)."""
        self._fill(set(ids))

    def _item_changed(self, *_):
        if not self._filling:
            self._update_count()

    def _update_count(self) -> None:
        self.count.setText(summary(self.items, self.ticked()) if self.items else "")

    def _tick_all(self) -> None:
        self.set_ticked(leaves(self.items))

    def _tick_none(self) -> None:
        self.set_ticked(set())

    def _tick_not_done(self) -> None:
        by_id = {i["id"]: i for i in self.items}
        self.set_ticked({i for i in leaves(self.items) if not by_id[i].get("done")})

    def _apply_filter(self, text: str) -> None:
        t = text.strip().lower()
        by_id = {i["id"]: i for i in self.items}
        show = {iid for iid in self._nodes
                if not t or t in iid.lower() or t in (by_id[iid].get("detail") or "").lower()}
        for iid in list(show):                       # keep the parents of what matches
            p = by_id[iid].get("parent")
            while p in by_id:
                show.add(p)
                p = by_id[p].get("parent")
        for iid in list(show):                       # and the children of a matching parent
            if t and t in iid.lower():
                show |= {c for c in self._nodes if c.lower().startswith(iid.lower() + "/")}
        for iid, node in self._nodes.items():
            node.setHidden(iid not in show)

    # ---------------------------------------------------------------- result
    def result_ids(self) -> list[str]:
        """--only ids for the ticked items; [] when they are just what a run does anyway."""
        t = self.ticked()
        if t == default_ticks(self.items) or t == set(leaves(self.items)):
            return []
        return collapse(self.items, t)

    def _accept(self) -> None:
        if self.items and not self.ticked():
            self.status.setText(f"<span style='color:{ERROR}'>⚠ Tick at least one item (or Cancel).</span>")
            return
        self.chosen = self.result_ids()
        self.accept()

    def done(self, r) -> None:          # closing in any way stops a list that is still running
        self.run.cancel()
        super().done(r)

    def eventFilter(self, obj, ev) -> bool:      # noqa: N802 (Qt name)
        if obj is self.filter and ev.type() == QEvent.Type.KeyPress and ev.key() in (Qt.Key.Key_Return,
                                                                                     Qt.Key.Key_Enter):
            self.tree.setFocus()
            return True
        return super().eventFilter(obj, ev)
