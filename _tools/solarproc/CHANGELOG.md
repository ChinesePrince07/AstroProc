# solarproc changelog

## 0.2.7

- **Fix** ([#13](https://github.com/mayersjd/AstroProc/issues/13)): eclipse frames taken away from your saved site go to eclipseproc. A capture counts as an eclipse by where its frames' GPS puts them (over the saved site), by an eclipse seen there within 17 h when the camera's clock is in another zone than the computer's, or by a folder named for an eclipse ("Total Solar Eclipse"; not "Lunar") within 17 h of one anywhere. Before, only the saved site counted, so a trip's eclipse was stacked as ordinary Sun captures and the gear check paused on the corona. An ordinary Sun capture on an eclipse's day with no such GPS or folder name still goes by the saved site. Warnings no longer say "solar solar eclipse". Needs astrocore 1.1.1.

## 0.2.6

- **Fix**: no SyntaxWarning for an invalid escape in `cli.py`'s docstring on Python 3.12+ (`--help` unchanged).

## 0.2.5

- Needs astrocore 1.0. solarproc stays at 0.x until it has been run on real captures.

## 0.2.4 (2026-12-01)

- **Settings through astrocore**: loading, checking, the non-default settings, the site and the targets are astrocore's `lucky.discconfig`, shared with lunarproc; `config.py` keeps the defaults, the allowed values and the checks of its own finishing options. Nothing in any result changes. Needs astrocore 0.48.

## 0.2.3 (2026-11-27)

- **Capture advice: what to change next time** (astrocore 0.46's `advisor`, through `lucky.disctool`, as planetproc): each capture's folder gains `capture_advice.md` and `.json` (and `report.json` `capture_advice`): the f-ratio against the pixel size and against the blur the stack measured, clipping or a dim Sun, long single frames, few frames and the frame rate. Nothing in any result changes. Needs astrocore 0.46.

## 0.2.2 (2026-11-27)

- **Session health report** (astrocore 0.44's `health`, through `lucky.disctool`): each capture's folder gains `session_health.md` and `.json` (and `report.json` `session_health`): cloud passing, frames where the Sun was lost, the seeing worsening or changing steadily through the capture, drift across the frame and jumps, in m:ss from the first frame. In the log. Results unchanged. Needs astrocore 0.44.

## 0.2.1 (2026-11-27)

- **Calibration check of the flat** (astrocore 0.43's `calcheck`, through `lucky.disctool`): a capture's `report.json` `flat` gains `check`, the flat's dust spots (named by where they are) and its session; a flat from another session that carries dust is a warning. Results unchanged. Needs astrocore 0.43.

## 0.2.0 (2026-11-21)

- `--site-name NAME`: use that saved site (from AstroProc's Site tab) for the run, over the locked site; setting `general.site_name`. An unknown name stops the run listing the saved sites. Needs astrocore 0.39.

## 0.1.8 (2026-11-19)

- The argument parser, the settings from the arguments and `main` are astrocore's (`astrocore.lucky.discargs`), shared with the other Sun/Moon tool; `cli.py` keeps `info` and the finishing options. Needs astrocore 0.37. Every `--help` text unchanged.

## 0.1.7 (2026-11-19)

- Settings are merged, written and described by astrocore.settings, not copies of it: settings, init-config files and the settings list (with its help lines) are unchanged. A bad setting's message reads like the other tools' ("Unknown setting 'x' in config").

## 0.1.6 (2026-11-19)

- Finds astrocore with the same `_find_astrocore` as every other tool and checks its version with `astrocore.require`: needs astrocore 0.36 (`info`, pyproject and README agree). Results unchanged.

## 0.1.5 (2026-11-19)

- Its events come from `astrocore.lucky.events`, as planetproc's do; its own 134-line copy is gone. Events and results unchanged; `info` still needs no numpy or OpenCV.

## 0.1.4 (2026-11-19)

- The gear and site lookup next to a frozen exe is gone: solarproc has no exe build, so it never ran. Results unchanged.

## 0.1.3 (2026-11-19)

- The camera's "default" setup is now **locked** (astrocore 0.35; `--gear-setup` help and the hold message).

## 0.1.2 (2026-11-18)

- No site in its own settings: the site from the **shared site file** (`astro_site.json`,
  AstroProc's Site tab, astrocore 0.27's `astrocore.site`). A site in its settings profile, or
  given for one run, still wins. Needs astrocore 0.27.

## 0.1.1 (2026-11-18)

On astrocore 0.26's shared Sun and Moon pipeline (with lunarproc 0.1): the stages
(`astrocore.lucky.disctool`), the commands (`astrocore.lucky.disccli`), the sharpening
(`lucky.sharpen.sharpen_disc`) and the turn and crop (`lucky.orient.rotate_crop`) are astrocore's
now, made general from solarproc 0.1's own code; solarproc keeps its settings, its parser and `info`,
and its finish. Results unchanged: the synthetic check's 42 outputs (every picture, stack, report and
session file of all its runs) compared byte for byte before and after. Needs astrocore 0.26.

A video's filter is now also read from a SharpCap or FireCapture settings file (`Filter=`) or a colour
filter named in its file name, so a filter wheel's filter is picked by the gear check (astrocore 0.26).

## 0.1.0 (2026-11-18)

First version: the Sun in white light, with two items brought forward from the roadmap
(eclipse frames go to eclipseproc; full-disc mosaics). Needs astrocore 0.25.

- **scan:** every Sun capture under folders named Sun or Solar: SER, AVI, MP4/MOV, bursts of
  JPEG/TIFF/PNG, camera raw or FITS files, single raws and FITS cubes; darks, bias, flats and
  flat-darks by folder name, SharpCap's frame type or IMAGETYP. Each capture is a whole disc or a
  close-up. `_processed\Sun\catalog.csv` (process = no leaves a capture out).
- **process:** darks or bias, hot pixels and flats (matched by camera, size, gain, exposure and
  session); the lucky-imaging stack (a whole disc followed frame by frame, a close-up registered on its
  granulation); the gear check from the disc's size; sharpening by the blur measured at the limb with
  the limb darkening divided out (on synthetic captures 1.5 px measured, against 3.3 px with it left
  in, which over-sharpened and ringed); limb darkening measured (`a` within 0.05 of the truth) and
  optionally flattened; spot, facula and granulation contrast; neutral, solar or as-shot colour;
  the Sun's north up from the P angle, celestial north up, or as shot (north from the camera's angle,
  or the disc's drift with tracking off); the setup's mirroring undone.
- **Mosaics:** close-ups taken one after another, assembled (astrocore.mosaic), checked against the
  ephemeris disc and finished like a whole disc.
- **Eclipses:** a capture taken during a solar eclipse is handed to eclipseproc with a warning
  (`general.eclipse_frames = handoff`), or processed with the Moon masked (`process`).
- The interface: `info`, `init-config`, `scan`, `process`, `run` (`--review`, `--from`), `list` and
  `--only` (folders, captures, mosaics), `file`; `--gear-setup`, `--gear-confirmed`; every run in its
  own stamped folder; `--json` events (`capture_done` with status ok, failed, no_target, handoff or
  gear_check).
- Tests: `tests/test_solarproc.py` (7) and `tests/synthetic_check.py` (end to end, ALL OK).
