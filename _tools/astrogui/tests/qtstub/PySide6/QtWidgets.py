from ._base import MESSAGES, Signal, Stub, _Any
from .QtCore import QObject
from .QtGui import QFont


class _FontMetrics:
    """Every character 7 px wide and 16 px tall."""

    def height(self):
        return 16

    def horizontalAdvance(self, t):
        return 7 * len(t)

    def elidedText(self, t, mode, width):
        return t if 7 * len(t) <= width else t[:max(width // 7 - 1, 0)] + "…"


class QWidget(QObject):
    def __init__(self, *a, **k):
        super().__init__()
        self._visible = True
        self._enabled = True
        self._tip = ""

    def width(self):
        return 0            # not laid out: there is no geometry in the stand-in

    def height(self):
        return 0

    def fontMetrics(self):
        return _FontMetrics()

    def setVisible(self, v):
        self._visible = bool(v)

    def show(self):
        self._visible = True

    def hide(self):
        self._visible = False

    def isVisible(self):
        return self._visible

    def isHidden(self):
        return not self._visible

    def setEnabled(self, v):
        self._enabled = bool(v)

    def isEnabled(self):
        return self._enabled

    def setToolTip(self, t):
        self._tip = t

    def toolTip(self):
        return self._tip

    def setProperty(self, name, value):
        self.__dict__.setdefault("_props", {})[name] = value

    def property(self, name):
        return self.__dict__.get("_props", {}).get(name)

    def findChildren(self, *a):
        return []


class QMainWindow(QWidget):
    def saveGeometry(self):
        from .QtCore import QByteArray
        return QByteArray()

    def statusBar(self):
        if not hasattr(self, "_sb"):
            self._sb = _StatusBar()
        return self._sb


class _StatusBar(Stub):
    last = ""

    def showMessage(self, m, *a):
        _StatusBar.last = m


class QDialog(QWidget):
    class DialogCode:
        Accepted = 1
        Rejected = 0

    def exec(self):
        return 1


class QLabel(QWidget):
    def __init__(self, text="", *a):
        super().__init__()
        self._text = text

    def setText(self, t):
        self._text = t

    def text(self):
        return self._text


class QLineEdit(QWidget):
    textChanged = Signal(str)
    editingFinished = Signal()

    def __init__(self, text="", *a):
        super().__init__()
        self._text = text

    def setText(self, t):
        self._text = t
        self.textChanged.emit(t)

    def text(self):
        return self._text


class QAbstractButton(QWidget):
    clicked = Signal(bool)
    toggled = Signal(bool)

    def __init__(self, text="", *a):
        super().__init__()
        self._text = text
        self._checked = False

    def setText(self, t):
        self._text = t

    def text(self):
        return self._text

    def setChecked(self, v):
        v = bool(v)
        if v != self._checked:
            self._checked = v
            self.toggled.emit(v)

    def isChecked(self):
        return self._checked

    def click(self):
        self.clicked.emit(False)


class QPushButton(QAbstractButton):
    pass


class QCheckBox(QAbstractButton):
    pass


class QRadioButton(QAbstractButton):
    def setChecked(self, v):
        if v and getattr(self, "_group", None):
            for b in self._group._buttons:
                if b is not self and b._checked:
                    b._checked = False
                    b.toggled.emit(False)
        super().setChecked(v)


class QButtonGroup(QObject):
    def __init__(self, *a):
        super().__init__()
        self._buttons = []

    def addButton(self, b, *a):
        self._buttons.append(b)
        b._group = self


class QComboBox(QWidget):
    currentIndexChanged = Signal(int)
    activated = Signal(int)

    def __init__(self, *a):
        super().__init__()
        self._items = []     # (text, data)
        self._idx = -1

    def addItem(self, text, data=None):
        self._items.append((text, data))
        if self._idx < 0:
            self._idx = 0
            self.currentIndexChanged.emit(0)

    def addItems(self, texts):
        for t in texts:
            self.addItem(t)

    def clear(self):
        self._items = []
        self._idx = -1
        self.currentIndexChanged.emit(-1)

    def count(self):
        return len(self._items)

    def currentText(self):
        return self._items[self._idx][0] if 0 <= self._idx < len(self._items) else ""

    def currentData(self):
        return self._items[self._idx][1] if 0 <= self._idx < len(self._items) else None

    def currentIndex(self):
        return self._idx

    def setCurrentIndex(self, i):
        if i != self._idx:
            self._idx = i
            self.currentIndexChanged.emit(i)

    def findText(self, t):
        return next((i for i, (x, _) in enumerate(self._items) if x == t), -1)

    def findData(self, d):
        return next((i for i, (_, x) in enumerate(self._items) if x == d), -1)

    def itemData(self, i):
        return self._items[i][1] if 0 <= i < len(self._items) else None


class QSpinBox(QWidget):
    valueChanged = Signal(int)

    def __init__(self, *a):
        super().__init__()
        self._v = 0

    def setValue(self, v):
        self._v = int(v)
        self.valueChanged.emit(self._v)

    def value(self):
        return self._v


class _Layout(Stub):
    def __init__(self, *a):
        self._rows = []

    def addRow(self, *a):
        self._rows.append(a)

    def rowCount(self):
        return len(self._rows)

    def removeRow(self, i):
        self._rows.pop(i)

    def count(self):
        return 0


class QVBoxLayout(_Layout):
    pass


class QHBoxLayout(_Layout):
    pass


class QFormLayout(_Layout):
    pass


class QListWidgetItem(Stub):
    def __init__(self, text="", *a):
        self._text = text
        self._data = {}
        self._font = QFont()

    def text(self):
        return self._text

    def setText(self, text):
        self._text = text

    def setData(self, role, value):
        self._data[id(role)] = value

    def data(self, role):
        return self._data.get(id(role))

    def font(self):
        return self._font

    def setFont(self, f):
        self._font = f


class QListWidget(QWidget):
    currentItemChanged = Signal(object, object)
    itemDoubleClicked = Signal(object)

    class ViewMode(Stub):
        pass

    class ResizeMode(Stub):
        pass

    class Movement(Stub):
        pass

    def __init__(self, *a):
        super().__init__()
        self._items = []
        self._cur = None

    def addItem(self, it):
        if isinstance(it, str):
            it = QListWidgetItem(it)
        self._items.append(it)

    def clear(self):
        self._items = []
        self._cur = None

    def count(self):
        return len(self._items)

    def item(self, i):
        return self._items[i]

    def currentItem(self):
        return self._cur

    def currentRow(self):
        return self._items.index(self._cur) if self._cur in self._items else -1

    def setCurrentRow(self, i):
        prev = self._cur
        self._cur = self._items[i] if 0 <= i < len(self._items) else None
        if self._cur is not prev:
            self.currentItemChanged.emit(self._cur, prev)


class QTreeWidgetItem(Stub):
    def __init__(self, texts=None, *a):
        self._texts = list(texts or [])
        self._children = []
        self._data = {}
        self._hidden = False
        self._selected = False
        self._fonts = {}

    def text(self, c):
        return self._texts[c] if c < len(self._texts) else ""

    def addChild(self, it):
        self._children.append(it)

    def child(self, i):
        return self._children[i]

    def childCount(self):
        return len(self._children)

    def setData(self, col, role, value):
        self._data[(col, id(role))] = value

    def data(self, col, role):
        return self._data.get((col, id(role)))

    def setHidden(self, h):
        self._hidden = bool(h)

    def isHidden(self):
        return self._hidden

    def setSelected(self, s):
        self._selected = s

    def font(self, c):
        return self._fonts.get(c, QFont())

    def setFont(self, c, f):
        self._fonts[c] = f


class QTreeWidget(QWidget):
    itemSelectionChanged = Signal()
    itemDoubleClicked = Signal(object, int)

    def __init__(self, *a):
        super().__init__()
        self._top = []
        self._widgets = {}

    def clear(self):
        self._top = []
        self._widgets = {}

    def addTopLevelItem(self, it):
        self._top.append(it)

    def topLevelItemCount(self):
        return len(self._top)

    def topLevelItem(self, i):
        return self._top[i]

    def selectedItems(self):
        return [t for t in self._top if t._selected]

    def setItemWidget(self, item, col, w):
        self._widgets[(id(item), col)] = w

    def itemWidget(self, item, col):
        return self._widgets.get((id(item), col))

    def select(self, i):
        for t in self._top:
            t._selected = False
        self._top[i]._selected = True
        self.itemSelectionChanged.emit()


class QScrollArea(QWidget):
    def __init__(self, *a):
        super().__init__()
        self._w = None

    def horizontalScrollBar(self):
        from .QtCore import QSize
        sb = _ScrollBar()
        sb.sizeHint = lambda: QSize(14, 14)
        return sb

    def setWidget(self, w):
        self._w = w

    def widget(self):
        return self._w


class QTabWidget(QWidget):
    currentChanged = Signal(int)

    def __init__(self, *a):
        super().__init__()
        self._tabs = []
        self._cur = 0

    def addTab(self, w, title):
        self._tabs.append(w)

    def widget(self, i):
        return self._tabs[i] if 0 <= i < len(self._tabs) else None

    def count(self):
        return len(self._tabs)

    def indexOf(self, w):
        return self._tabs.index(w) if w in self._tabs else -1

    def currentWidget(self):
        return self.widget(self._cur)

    def setCurrentWidget(self, w):
        self._cur = self._tabs.index(w)
        self.currentChanged.emit(self._cur)


class QPlainTextEdit(QWidget):
    class LineWrapMode(Stub):
        pass

    def __init__(self, *a):
        super().__init__()
        self.lines = []

    def verticalScrollBar(self):
        return _ScrollBar()

    def moveCursor(self, *a):
        pass

    def appendHtml(self, h):
        self.lines.append(h)

    def appendPlainText(self, t):
        self.lines.append(t)

    def clear(self):
        self.lines = []


class _TextDoc(Stub):
    """The text box's document, enough for the progress panel's log: blocks are the box's `lines`."""
    def __init__(self, owner):
        self.owner = owner

    def isEmpty(self):
        return not self.owner.lines

    def setMaximumBlockCount(self, n):
        pass


class QTextEdit(QPlainTextEdit):
    """What the progress panel's log is: lines come in through a QTextCursor (see QtGui's stub)."""
    def __init__(self, *a):
        super().__init__()
        self._doc = _TextDoc(self)

    def document(self):
        return self._doc

    def toPlainText(self):
        return "\n".join(self.lines)


class QTextBrowser(QWidget):
    """Reads the file given to setSource into plain text, so a test can see what the reader holds."""
    anchorClicked = Signal(object)
    sourceChanged = Signal(object)
    backwardAvailable = Signal(bool)
    forwardAvailable = Signal(bool)

    def __init__(self, *a):
        super().__init__()
        self._text = ""
        self.source_path = None
        self.anchors = []

    def setSource(self, url, *a):
        self.source_path = url.toLocalFile()
        try:
            self._text = open(self.source_path, encoding="utf-8", errors="replace").read()
        except OSError:
            self._text = ""
        self.sourceChanged.emit(url)

    def toPlainText(self):
        return self._text

    def find(self, text, *a):
        return text.lower() in self._text.lower()

    def scrollToAnchor(self, name):
        self.anchors.append(name)


class _ScrollBar(Stub):
    def value(self):
        return 0

    def maximum(self):
        return 0

    def setValue(self, v):
        pass


class QProgressBar(QWidget):
    def __init__(self, *a):
        super().__init__()
        self.range = (0, 100)
        self.v = 0
        self.fmt = ""

    def setRange(self, a, b):
        self.range = (a, b)

    def setValue(self, v):
        self.v = v

    def setFormat(self, f):
        self.fmt = f


class QMessageBox(Stub):
    @staticmethod
    def question(parent, title, text, *a):
        MESSAGES.append(("question", title, text))
        return QMessageBox.StandardButton.Yes

    @staticmethod
    def warning(parent, title, text, *a):
        MESSAGES.append(("warning", title, text))

    @staticmethod
    def information(parent, title, text, *a):
        MESSAGES.append(("information", title, text))

    @staticmethod
    def critical(parent, title, text, *a):
        MESSAGES.append(("critical", title, text))


class QInputDialog(Stub):
    answer = ("My profile", True)

    @staticmethod
    def getText(*a, **k):
        return QInputDialog.answer


class QFileDialog(Stub):
    @staticmethod
    def getExistingDirectory(*a, **k):
        return ""

    @staticmethod
    def getOpenFileName(*a, **k):
        return ("", "")


class QApplication(QObject):
    @staticmethod
    def alert(*a):
        pass


class QDialogButtonBox(QWidget):
    accepted = Signal()
    rejected = Signal()


def __getattr__(name):
    cls = type(name, (QWidget,), {})
    globals()[name] = cls
    return cls


_ = _Any
