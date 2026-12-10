"""astrocore: the building blocks the astrophotography tools share.

Frames (camera raw, FITS, JPEG, video), stars, calibration and the calibration library, stacking,
finishing and rendering, the shared output layout and run folders, JSON events, settings, ASTAP
plate solving and memory planning. deepskyproc and cometproc are built on it, and the other tools
use parts of it (the gear file, Horizons, settings); it has no command line of its own.

It holds what the tools share: from deepskyproc (frames, stars, calibrate, calib_library, stack,
finish, render, starcolour, inventory, sessions, events, exifcache, cameras, its default settings),
cometproc (readers, platesolve, resources), eclipseproc (the Sun and Moon parts: sunmoon, disks) and
planetproc (the lucky-imaging stacker, lucky). Folder names and settings are unchanged, so results,
calibration masters and caches written before keep working.

Optional formats plug in through registries rather than replacing functions:
frames.register_reader (by file extension) and sessions.register_file_source (extra places
frames come from); astrocore.readers.install() registers FITS, JPEG/TIFF/PNG and video.
"""
__version__ = "1.1.10"

# The tool using astrocore, for default event reporters and the PROGRAM key of FITS files it
# writes. Each tool calls set_program() when it is imported.
PROGRAM = "astrocore"

# Shared calibration masters and colour balances live in <library>\_processed\_calibration\<this>.
# The name comes from deepskyproc, where they were first written; it stays so existing masters are found.
SHARED_CALIBRATION_DIR = "deepskyproc"


def set_program(name: str) -> None:
    global PROGRAM
    PROGRAM = name


def program() -> str:
    return PROGRAM


def require(tool: str, minimum: str) -> None:
    """Fail with what to do when this astrocore is older than `minimum` ("0.35") for `tool`.
    Every tool checks once, when it first needs astrocore; _tools always holds a
    new enough astrocore, so this only fires on a mixed-up copy. Compare all three
    version parts, treating a missing minor or patch number as zero."""
    def parts(v: str) -> tuple[int, ...]:
        numbers = tuple(int(x) for x in str(v).split(".")[:3] if x.isdigit())
        return numbers + (0,) * (3 - len(numbers))
    if parts(__version__) < parts(minimum):
        raise ImportError(f"{tool} needs astrocore {minimum} or newer (found {__version__} in "
                          f"{__file__.rsplit('astrocore', 1)[0]}): use the astrocore folder that comes "
                          "with these tools in _tools, or set ASTROCORE_PATH to it")
