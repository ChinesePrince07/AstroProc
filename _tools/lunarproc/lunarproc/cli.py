r"""Command-line entry point (also the contract AstroProc uses; see astro-pipeline-interface.md).

Commands
  info                      describe this tool as JSON (stages, review points, settings) for a GUI
  init-config FILE          write every setting with its default to a JSON file
  scan --root DIR           stage 1: catalogue the Moon captures -> _processed\Moon\catalog.csv / catalog.json
  process --root DIR        stage 2: calibrate, stack, sharpen and finish each capture, then the mosaics and
                            colour sets
  run --root DIR            both stages; --review pauses after the scan; --from STAGE resumes
  list --root DIR           what a run would process (pick some with --only)
  file FILE [FILE ...]      one capture (or several images as one burst), outside the library layout

Gear (pixel size, focal length, Barlows/reducers, mirroring, filters) comes only from the shared gear
file (AstroProc's Gear tab): --gear-setup NAME, or auto. When a capture disagrees with it (its camera,
or the Moon's measured disc against the setup's image scale) the run pauses (exit 3); --gear-confirmed
carries on. Frames taken during a lunar eclipse are left to eclipseproc (general.eclipse_frames).

Results never overwrite earlier ones: every run writes new folders,
<capture>_processed-<YYYYMMDD-HHMM>_v<version> (the first run too); --skip-done leaves out captures
that already have a result; --overwrite writes into the newest folder.

Exit codes: 0 ok, 1 nothing to process, 2 bad arguments or config, 3 paused for review, 4 stage failed.

The commands that need astrocore (list, scan, process, run, file) are astrocore's
(astrocore.lucky.disccli, shared with solarproc), and so are the parser and the settings from the
arguments (astrocore.lucky.discargs, standard library only, so `info` runs without numpy or OpenCV).
What is lunarproc's own is here: `info` and the finishing options.
"""
import sys

from astrocore.lucky import discargs as _D
from astrocore.lucky.discargs import EXIT_ARGS, EXIT_FAILED, EXIT_NOTHING, EXIT_OK, EXIT_PAUSED, STAGES  # noqa: F401

from . import __version__
from .config import describe_settings, load_config, write_default_config
from .events import TOOL, Reporter


def tool_info() -> dict:
    return {
        "tool": TOOL, "version": __version__, "title": "Lunar processing",
        "category": "lunar",
        "description": "Lucky imaging for the Moon: finds every Moon capture in the library (planetary-camera "
                       "SER/AVI, DSLR or mirrorless video, still bursts of JPEG/TIFF/PNG, camera raw or FITS, "
                       "single raws), applies darks and flats, stacks the whole disc at any phase or a close-up "
                       "(registered on its craters), sharpens by the blur measured at the lit limb as far as the "
                       "noise allows, and stretches it so the bright limb and the terminator's shadows both read. "
                       "Colour cameras give grey, natural or 'mineral Moon' colour; a mono camera's red, green "
                       "and blue captures (with a luminance or IR one) taken one after another are combined into "
                       "colour. Each capture's phase, libration and colongitude are reported, and the picture "
                       "is turned to the Moon's north (from its axis) when the camera's angle, the disc's drift "
                       "or the lit side says where north is. Close-ups taken one after another are assembled into "
                       "a full-disc mosaic. Frames taken during a lunar eclipse are left to eclipseproc. The gear "
                       "comes from the shared gear file and is checked against each capture (camera, and the "
                       "Moon's size against the setup's image scale, crescents too).",
        "requires": ["astrocore >= 1.0 (next to lunarproc in _tools)"],
        "input": {"kind": "folder",
                  "contains": "folders named Moon or Lunar holding SER/AVI/MP4/MOV videos, or bursts of JPEG/TIFF/"
                              "PNG, camera raw (CR2, CR3, NEF, ARW ...) or FITS files; darks, bias and flats in "
                              "folders named so (or Cameras\\), or marked by SharpCap's frame type or IMAGETYP"},
        "default_out": "<library>/_processed/Moon/<date>/<capture>_processed-<YYYYMMDD-HHMM>_v<version> "
                       "(catalog.csv and catalog.json in <library>/_processed/Moon)",
        "rerun_out": "every run gets its own folder (the first one too); earlier results are kept; --skip-done "
                     "leaves out captures that already have a result; --overwrite reuses the newest",
        "stages": STAGES,
        "review_points": ["scan"],
        "commands": ["info", "init-config", "scan", "process", "run", "list", "file"],
        "extra_commands": [
            {"name": "list", "title": "List captures",
             "description": "What a run would process: every folder, capture, mosaic and colour set, and which "
                            "have results already. Pick some with --only.", "root": "required",
             "outputs": "printed only (nothing is written)"},
            {"name": "file", "title": "Process one capture file",
             "description": "One capture (or several images as one burst), anywhere.", "root": "none",
             "outputs": "lunarproc_<name>_processed-<date-time>_v<version> next to the file"}],
        "choose": {"command": "list", "option": "--only", "title": "Choose captures",
                   "help": "Tick folders, single captures, mosaics or colour sets."},
        "events": ["run_start", "session_start", "stage_start", "progress", "message", "stage_done",
                   "capture_done", "review_needed", "session_done", "run_done", "error"],
        "exit_codes": {"0": "ok", "1": "nothing to process", "2": "bad arguments", "3": "paused for review",
                       "4": "stage failed"},
        "settings": describe_settings(),
    }


# --------------------------------------------------------------------------- arguments
def _finishing(sp):
    sp.add_argument("--orientation", choices=["lunar", "celestial", "as-shot"],
                    help="lunar (the Moon's north up; default), celestial (north up, east left) or as-shot")
    sp.add_argument("--terminator-lift", type=float, metavar="X",
                    help="how far the dim ground near the terminator is brought up, 0 (as it is) to 1 (default 0.5)")
    sp.add_argument("--colour", choices=["neutral", "natural", "mineral", "as-shot"],
                    help="a colour camera's capture: neutral grey (default), natural, mineral (raised colour) or as shot")
    sp.add_argument("--saturation", type=float, metavar="X",
                    help="how much 'mineral' raises the colour (default 3)")


CLI = _D.DiscCli(
    tool=TOOL, version=__version__, body="Moon", description="Automated lunar image processing.",
    set_example="finish.terminator_lift=0.7",
    only_help=("process exactly this: a folder (Moon/2026-05-01), a capture (Moon/2026-05-01/moon_2130), a "
               "mosaic (Moon/2026-05-01/mosaic_2130-2145, with its panels) or a colour set "
               "(Moon/2026-05-01/colour_2200-2206, with its channels); a capture named here is "
               "processed even if catalog.csv says process = no (repeatable; see the list command)"),
    list_help="list the folders, captures, mosaics and colour sets a run would process (pick some with --only)",
    finishing=_finishing,
    finishing_settings=[         # (argument, section, key, a number?)
        ("orientation", "finish", "orientation", False),
        ("terminator_lift", "finish", "terminator_lift", True),
        ("colour", "finish", "colour", False),
        ("saturation", "finish", "saturation", True),
    ],
)


def build_parser():
    return _D.build_parser(CLI)


# --------------------------------------------------------------------------- commands
def _tool_spec():
    from .pipeline import TOOL_SPEC
    return TOOL_SPEC


def main(argv: list[str] | None = None) -> int:
    from . import need_astrocore
    return _D.main(CLI, argv, tool_info=tool_info, load_config=load_config,
                   write_default_config=write_default_config, reporter=Reporter,
                   need_astrocore=need_astrocore, tool_spec=_tool_spec)


if __name__ == "__main__":
    sys.exit(main())
