"""planetproc - automated planetary video/image processing.

Stages: scan (catalogue every capture) -> process (calibrate, detect/crop, grade, align, stack,
post-process, per capture). Follows the shared astro-pipeline interface (info, --json events,
review/resume, archival run folders). Needs numpy and opencv, plus astrocore 1.1.8 or newer for the stacker and
sharpening (astrocore.lucky), the shared gear file (astrocore.gear) and JPL Horizons (astrocore.horizons);
planetproc can still be frozen into a single executable with astrocore inside.
"""
__version__ = "1.2.3"

import sys as _sys
from pathlib import Path as _Path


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


_find_astrocore()
import astrocore as _astrocore  # noqa: E402  (found just above; light, no numpy)
_astrocore.require("planetproc", "1.1.8")

if getattr(_sys, "frozen", False):
    # a frozen planetproc.exe carries astrocore inside it, so astrocore can't find the gear file next
    # to itself: use the one beside the exe (or above it) unless ASTRO_GEAR names one (AstroProc does)
    import os as _os
    if not _os.environ.get("ASTRO_GEAR"):
        _exe = _Path(_sys.executable).resolve()
        for _d in (_exe.parent, *list(_exe.parents)[:3]):
            if (_d / "astro_gear.json").is_file():
                _os.environ["ASTRO_GEAR"] = str(_d / "astro_gear.json")
                break
