import inspect

MESSAGES = []          # (kind, title, text) of every message box shown


class _Any:
    """Accepts any attribute access and call. Attributes are cached so enum values compare equal."""

    def __init__(self, *a, **k):
        pass

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        v = _Any()
        object.__setattr__(self, name, v)
        return v

    def __call__(self, *a, **k):
        return _Any()

    def __or__(self, o):
        return self

    __ror__ = __and__ = __rand__ = __or__

    def __bool__(self):
        return True

    def __iter__(self):
        return iter(())

    def __int__(self):
        return 0

    __index__ = __int__

    def __str__(self):
        return ""


class _Meta(type):
    def __getattr__(cls, name):
        if name.startswith("__"):
            raise AttributeError(name)
        v = _Any()
        type.__setattr__(cls, name, v)
        return v


class Stub(_Any, metaclass=_Meta):
    pass


def _call(fn, args):
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return fn(*args)
    params = list(sig.parameters.values())
    if any(p.kind == p.VAR_POSITIONAL for p in params):
        return fn(*args)
    n = len([p for p in params if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)])
    return fn(*args[:n])


class _Bound:
    def __init__(self):
        self.slots = []
        self.blocked_by = None

    def connect(self, fn, *a):
        self.slots.append(fn)

    def disconnect(self, *a):
        self.slots.clear()

    def emit(self, *args):
        if self.blocked_by is not None and getattr(self.blocked_by, "_blocked", False):
            return
        for fn in list(self.slots):
            if isinstance(fn, _Bound):
                fn.emit(*args)
            else:
                _call(fn, args)


class Signal:
    def __init__(self, *types, **kw):
        self.name = None

    def __set_name__(self, owner, name):
        self.name = name

    def __get__(self, obj, owner):
        if obj is None:
            return self
        key = "_sig_" + self.name
        d = obj.__dict__
        if key not in d:
            b = _Bound()
            b.blocked_by = obj
            d[key] = b
        return d[key]
