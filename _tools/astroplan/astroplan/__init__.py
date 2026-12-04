"""astroplan: when and how to photograph a target (comets, asteroids, planets, the Moon, deep-sky
objects) from your site with your gear. Built on astrocore; the planner began as cometproc's."""
__version__ = "1.0.1"


def _find_astrocore() -> bool:
    """Make astrocore importable without installing it. It is a folder next to this tool's in
    _tools (a frozen exe looks next to itself too), or ASTROCORE_PATH names the folder that
    holds the astrocore package. Nothing is imported here, so `info` starts quickly. The same
    function is in every tool (astrocore/tests/test_bootstrap.py keeps the copies identical)."""
    import importlib.util
    import os
    import sys
    from pathlib import Path
    if importlib.util.find_spec("astrocore") is not None:
        return True
    here = Path(__file__).resolve()
    cands = [os.environ.get("ASTROCORE_PATH", ""), here.parents[2] / "astrocore", here.parents[1] / "astrocore"]
    if getattr(sys, "frozen", False):
        exe = Path(sys.executable).resolve()
        cands += [exe.parent / "astrocore", exe.parents[1] / "astrocore", exe.parents[2] / "astrocore"]
    for c in cands:
        if c and (Path(c) / "astrocore" / "__init__.py").exists():
            sys.path.insert(0, str(Path(c)))
            return True
    return False


if not _find_astrocore():
    raise ImportError("astroplan needs astrocore: keep the astrocore folder next to astroplan in _tools "
                      "(or set ASTROCORE_PATH to the folder that contains the astrocore package)")

import astrocore as _astrocore  # noqa: E402

_astrocore.require("astroplan", "1.0")
_astrocore.set_program("astroplan")     # default reporter name
