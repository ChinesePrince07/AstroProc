"""lunarproc - automated processing of the Moon.

Stages: scan (catalogue every Moon capture: videos, raw/FITS/image bursts, calibration) -> process
(per capture: darks and flats, lucky-imaging stack of the whole disc at any phase or a close-up,
sharpening by the blur measured at the lit limb, a stretch that keeps the bright limb and the
terminator both readable, neutral, natural or "mineral Moon" colour, orientation to the Moon's north;
the phase, libration and colongitude reported; close-ups taken one after another assembled into a
full-disc mosaic; a mono camera's red, green and blue (and luminance or IR) captures combined into
colour). Frames taken during a lunar eclipse go to eclipseproc. Follows the shared astro-pipeline
interface (info, --json events, list/--only, review/resume, archival run folders). Needs numpy and
OpenCV, and astrocore 1.0 or newer next to it in _tools (the shared Sun and Moon pipeline, the stacker,
the frame sources, the gear file, the Moon's ephemeris, discs, mosaics and colour); `info` works
without numpy and OpenCV.
"""
__version__ = "0.2.7"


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
    raise ImportError("lunarproc needs astrocore: keep the astrocore folder next to lunarproc in _tools "
                      "(or set ASTROCORE_PATH to the folder that contains the astrocore package)")


def need_astrocore():
    """astrocore, checked new enough for lunarproc (ImportError saying what to do otherwise)."""
    import astrocore
    astrocore.require("lunarproc", "1.1.1")
    astrocore.set_program("lunarproc")
    return astrocore
