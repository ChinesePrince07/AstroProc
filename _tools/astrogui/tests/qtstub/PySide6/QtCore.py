from ._base import Signal, Stub


class Qt(Stub):
    pass


class QObject(Stub):
    def __init__(self, parent=None, *a, **k):
        self._blocked = False

    def blockSignals(self, b):
        old = getattr(self, "_blocked", False)
        self._blocked = b
        return old


class QByteArray(Stub):
    def __init__(self, data=b""):
        self._d = data

    def data(self):
        return b"AAAA"

    @staticmethod
    def fromBase64(b):
        return QByteArray(b)

    def toBase64(self):
        return QByteArray(b"AAAA")

    def __bytes__(self):
        return b"AAAA"


class QSize(Stub):
    def __init__(self, w=0, h=0):
        self._w, self._h = w, h

    def width(self):
        return self._w

    def height(self):
        return self._h

    def isValid(self):
        return self._w > 0


class QRunnable(Stub):
    def __init__(self, *a):
        pass


class QThreadPool(QObject):
    started = []

    def start(self, r):
        QThreadPool.started.append(r)

    def setMaxThreadCount(self, n):
        pass


class QDir(Stub):
    pass


class QUrl(Stub):
    """Just enough of a URL for the Help tab: a local file, or a string."""

    def __init__(self, s=""):
        self._s = str(s)
        self._p = ""

    @staticmethod
    def fromLocalFile(p):
        u = QUrl()
        u._p = str(p)
        return u

    def toLocalFile(self):
        return self._p

    def isLocalFile(self):
        return bool(self._p)

    def toString(self, *a):
        return self._p or self._s


__all__ = ["Qt", "Signal", "QObject", "QByteArray", "QSize", "QRunnable", "QThreadPool", "QDir", "QUrl"]


def __getattr__(name):
    cls = type(name, (Stub,), {})
    globals()[name] = cls
    return cls
