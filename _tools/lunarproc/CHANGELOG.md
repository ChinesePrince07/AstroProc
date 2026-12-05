# lunarproc changelog

## 0.2.7

- **Fix** ([#13](https://github.com/mayersjd/AstroProc/issues/13)): a capture in a folder named for an eclipse ("Lunar Eclipse"; not "Solar") within 17 h of a lunar eclipse goes to eclipseproc, as eclipseproc claims such folders, even when its time falls outside the penumbral contacts (a camera clock in another zone). Needs astrocore 1.1.1.

## 0.2.6

- **Fix**: no SyntaxWarning for an invalid escape in `cli.py`'s docstring on Python 3.12+ (`--help` unchanged).

## 0.2.5

- Needs astrocore 1.0. lunarproc stays at 0.x until it has been run on real captures.

## 0.2.4 (2026-12-01)

- **Settings through astrocore**: loading, checking, the non-default settings, the site and the targets are astrocore's `lucky.discconfig`, shared with solarproc; `config.py` keeps the defaults, the allowed values and the checks of its own finishing options. Nothing in any result changes. Needs astrocore 0.48.

## 0.2.3 (2026-11-27)

- **Capture advice: what to change next time** (astrocore 0.46's `advisor`, through `lucky.disctool`, as planetproc): each capture's folder gains `capture_advice.md` and `.json` (and `report.json` `capture_advice`): the f-ratio against the pixel size and against the blur the stack measured, clipping or a dim Moon, long single frames, few frames and the frame rate. Nothing in any result changes. Needs astrocore 0.46.

## 0.2.2 (2026-11-27)

- **Session health report** (astrocore 0.44's `health`, through `lucky.disctool`): each capture's folder gains `session_health.md` and `.json` (and `report.json` `session_health`): cloud passing, frames where the Moon was lost, the seeing worsening or changing steadily through the capture, drift across the frame and jumps, in m:ss from the first frame. In the log. Results unchanged. Needs astrocore 0.44.

## 0.2.1 (2026-11-27)

- **Calibration check of the flat** (astrocore 0.43's `calcheck`, through `lucky.disctool`): a capture's `report.json` `flat` gains `check`, the flat's dust spots (named by where they are) and its session; a flat from another session that carries dust is a warning. Results unchanged. Needs astrocore 0.43.

## 0.2.0 (2026-11-21)

- `--site-name NAME`: use that saved site (from AstroProc's Site tab) for the run, over the locked site; setting `general.site_name`. An unknown name stops the run listing the saved sites. Needs astrocore 0.39.

## 0.1.7 (2026-11-19)

- The argument parser, the settings from the arguments and `main` are astrocore's (`astrocore.lucky.discargs`), shared with the other Sun/Moon tool; `cli.py` keeps `info` and the finishing options. Needs astrocore 0.37. Every `--help` text unchanged.

## 0.1.6 (2026-11-19)

- Settings are merged, written and described by astrocore.settings, not copies of it: settings, init-config files and the settings list (with its help lines) are unchanged. A bad setting's message reads like the other tools' ("Unknown setting 'x' in config").

## 0.1.5 (2026-11-19)

- Finds astrocore with the same `_find_astrocore` as every other tool and checks its version with `astrocore.require`: needs astrocore 0.36 (`info`, pyproject and README agree). Results unchanged.

## 0.1.4 (2026-11-19)

- Its events come from `astrocore.lucky.events`, as planetproc's do; its own 134-line copy is gone. Events and results unchanged; `info` still needs no numpy or OpenCV.

## 0.1.3 (2026-11-19)

- The gear and site lookup next to a frozen exe is gone: lunarproc has no exe build, so it never ran. Results unchanged.

## 0.1.2 (2026-11-19)

- The camera's "default" setup is now **locked** (astrocore 0.35; `--gear-setup` help and the hold message).

## 0.1.1 (2026-11-18)

- No site in its own settings: the site from the **shared site file** (`astro_site.json`,
  AstroProc's Site tab, astrocore 0.27's `astrocore.site`). A site in its settings profile, or
  given for one run, still wins. Needs astrocore 0.27.

## 0.1.0 (2026-11-18)

First version: the roadmap's first version, with three more queued items brought into it
(filters and colour from a mono camera; the "mineral Moon"; the report of phase, libration and
colongitude) and lunar eclipse frames handed to eclipseproc, as solarproc does solar ones. Needs
astrocore 0.26, whose shared Sun and Moon pipeline (`astrocore.lucky.disctool` and `disccli`) runs
both tools.

- **scan:** every Moon capture under folders named Moon or Lunar: SER, AVI, MP4/MOV, bursts of
  JPEG/TIFF/PNG, camera raw or FITS files, single raws and FITS cubes; darks, bias, flats and
  flat-darks by folder name, SharpCap's frame type or IMAGETYP. Each capture is a whole disc or a
  close-up; its filter from FITS, a capture program's settings, or its file name.
  `_processed\Moon\catalog.csv` (process = no leaves a capture out), with mosaics and colour sets.
- **process:** darks or bias, hot pixels and flats; the lucky-imaging stack (a whole disc at any
  phase followed frame by frame, a close-up registered on its craters); the gear check from the
  Moon's size; sharpening by the blur measured on the lit limb only (on synthetic captures 1.5 px
  measured for 1.5 px true); the stretch (`finish.terminator_lift`): the light's fall-off towards the
  terminator lifted on a log scale, the craters' own shading and the dark night side kept; crater
  contrast; the setup's mirroring undone.
- **Colour:** a colour camera's capture neutral grey (default), natural, mineral (raised by
  `finish.saturation`, the colour smoothed first) or as shot.
- **Colour sets:** a mono camera's R, G and B captures (with L or IR) one after another, each
  processed, registered onto the luminance (turned and shifted, then a smoothed optical flow: on
  synthetic sets 0.3-0.6 px left after the turn and shift, under 0.1 px after), combined (L's detail,
  RGB's colour) and finished as mineral or natural colour.
- **Report:** the phase, libration, colongitude, the axis's and bright limb's position angles, size
  and distance (`report.json`'s `moon`), and the lit share measured against the ephemeris.
- **Orientation:** the Moon's north up from its axis (P), celestial north up, or as shot; north from
  the camera's angle, else the disc's drift with tracking off less the Moon's own motion among the
  stars (about a degree: astrocore's `orient.drift_offset_deg`), else where the lit side lies against
  the bright limb's position angle (any phase but full; mosaics and colour sets too). Synthetic:
  within 0.1 deg from the drift, 0.1 deg from the lit side of a camera turned 25 deg.
- **Mosaics:** close-ups taken one after another, assembled (astrocore.mosaic), checked against the
  ephemeris disc and finished like a whole disc.
- **Lunar eclipses:** a capture taken between the penumbral contacts is handed to eclipseproc with a
  warning (`general.eclipse_frames = handoff`), or processed anyway (`process`).
- The interface: `info`, `init-config`, `scan`, `process`, `run` (`--review`, `--from`), `list` and
  `--only` (folders, captures, mosaics, colour sets), `file`; `--gear-setup`, `--gear-confirmed`;
  `--orientation`, `--terminator-lift`, `--colour`, `--saturation`; every run in its own stamped
  folder; `--json` events (`capture_done` with status ok, failed, no_target, handoff or gear_check).
- Tests: `tests/test_lunarproc.py` (8) and `tests/synthetic_check.py` (end to end, ALL OK).
