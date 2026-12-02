"""Shared settings helpers: merging, describing (help from source comments, choices)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from astrocore import defaults, settings  # noqa: E402

SRC = '''DEFAULTS = {
    "stack": {
        "sigma": 3.0,                 # clipping threshold
                                      # in noise units
        "method": "mean",
        # a comment line of its own
        "frames": 10,                 # at most this many
    },
}
_INV.update({
    "min_stars": 3,                   # few stars are fine
})
'''


def test_comments(tmp_path):
    p = tmp_path / "cfg.py"
    p.write_text(SRC)
    c = settings.comments(p)
    assert c[("stack", "sigma")] == "clipping threshold in noise units"
    assert ("stack", "method") not in c
    assert c[("stack", "frames")] == "at most this many"
    assert c[("inventory", "min_stars")] == "few stars are fine"


def test_merge_and_describe(tmp_path):
    base = {"stack": {"sigma": 3.0, "method": "mean"}}
    assert settings.merge(base, {"stack": {"sigma": 2.0}, "_comment": "x"}) == {"stack": {"sigma": 2.0, "method": "mean"}}
    with pytest.raises(ValueError):
        settings.merge(base, {"stack": {"nope": 1}})
    p = tmp_path / "cfg.py"
    p.write_text(SRC)
    d = settings.describe_settings(base, [p], {"stack.method": ["mean", "median"]}, {"stack.method": "how"})
    assert d[0] == {"key": "stack.sigma", "default": 3.0, "type": "float", "help": "clipping threshold in noise units"}
    assert d[1]["choices"] == ["mean", "median"] and d[1]["help"] == "how"


def test_shared_defaults_have_help():
    import inspect
    d = settings.describe_settings(defaults.DEFAULTS, [Path(inspect.getsourcefile(defaults))])
    with_help = sum(1 for x in d if x.get("help"))
    assert len(d) > 80 and with_help > 0.8 * len(d)
