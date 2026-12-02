from ._base import Stub


class QFont(Stub):
    def __init__(self, *a):
        self._bold = False

    def setBold(self, b):
        self._bold = b

    def bold(self):
        return self._bold


class QColor(Stub):
    pass


class QImage(Stub):
    def isNull(self):
        return True


class QImageReader(Stub):
    @staticmethod
    def supportedImageFormats():
        return []


class QTextCursor(Stub):
    """A cursor on the stub text box's document: new blocks and text become entries of its `lines`."""
    def __init__(self, doc=None, *a):
        self.doc = doc

    def insertBlock(self, *a):
        self.doc.owner.lines.append("")

    def insertText(self, text, *a):
        lines = self.doc.owner.lines
        if not lines:
            lines.append("")
        lines[-1] += text


def __getattr__(name):
    cls = type(name, (Stub,), {})
    globals()[name] = cls
    return cls
