"""Deep-space (DSO) image processing pipeline.

The building blocks (frames, stars, calibration, stacking, finishing, rendering, run folders)
are in astrocore (_tools\\astrocore); deepskyproc keeps its command line, settings
and multi-night integration. The old module names (deepskyproc.frames, deepskyproc.stack ...)
still work: they are the astrocore modules.
"""
__version__ = "1.0.3"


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


_MOVED = ("calib_library", "calibrate", "events", "exifcache", "finish", "frames", "inventory",
          "render", "sessions", "stack", "starcolour", "stars")


def _aliases():
    """deepskyproc.<module> for the modules that moved to astrocore: the same module objects, found
    on demand (also while one of them is still being imported, as in the test suite)."""
    import importlib
    import importlib.abc
    import importlib.util
    import sys

    class _Alias(importlib.abc.MetaPathFinder, importlib.abc.Loader):
        def find_spec(self, fullname, path=None, target=None):
            pkg, _, name = fullname.rpartition(".")
            if pkg == __name__ and name in _MOVED:
                return importlib.util.spec_from_loader(fullname, self)
            return None

        def create_module(self, spec):
            return importlib.import_module("astrocore." + spec.name.rpartition(".")[2])

        def exec_module(self, module):
            pass                      # already run as astrocore.<name>

    if not any(type(f).__name__ == "_Alias" for f in sys.meta_path):
        sys.meta_path.insert(0, _Alias())


if not _find_astrocore():
    raise ImportError("deepskyproc needs astrocore: keep the astrocore folder next to deepskyproc in _tools "
                      "(or set ASTROCORE_PATH to the folder that contains the astrocore package)")
_aliases()

import astrocore as _astrocore  # noqa: E402

_astrocore.require("deepskyproc", "1.1.3")
_astrocore.set_program("deepskyproc")   # default reporter name and FITS PROGRAM key

from astrocore import readers as _readers  # noqa: E402

_readers.install()                 # FITS subs, JPEG/TIFF/PNG-only folders and video frames
