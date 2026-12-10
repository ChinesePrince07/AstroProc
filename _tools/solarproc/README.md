# solarproc — automated solar processing (white light)

Hands-off lucky imaging for the Sun in white light. Point it at your photo library and it finds
every Sun capture, calibrates, stacks, sharpens and finishes it, and assembles close-ups taken one
after another into a full-disc mosaic. Originals are never modified and earlier results are never
overwritten.

solarproc follows the shared tool interface (`astro-pipeline-interface.md`), so **AstroProc** runs it
like the other tools. Your gear (camera, telescope, Barlow or reducer, diagonal, solar filter) comes
from the shared gear file that AstroProc's **Gear** tab edits, and solarproc checks it against every
capture.

> **Safety:** never point a telescope or camera at the Sun without a proper solar filter over the
> front of the optics (or a Herschel wedge). solarproc only processes the pictures.

## Setup (Windows, once)

Run `setup.bat` (`setup.command` or `./setup.sh` on macOS and Linux) in the AstroProc folder, or use
AstroProc's **Set up environment…** for this tool alone. solarproc also needs
**astrocore 1.1.1 or newer** next to it in `_tools` (`_tools\astrocore`): the Sun and Moon pipeline
(shared with lunarproc, settings included), the stacker, the frame readers, the gear file, the Sun's ephemeris, disc
finding and mosaics are astrocore's, shared with planetproc and lunarproc.

## Running it

- **AstroProc**: pick solarproc, the library folder, and Run.
- **Command line** (from this folder):

```bat
.venv\Scripts\python.exe -m solarproc run --root D:\Astrophotography --review
.venv\Scripts\python.exe -m solarproc run --root D:\Astrophotography --from process
.venv\Scripts\python.exe -m solarproc list --root D:\Astrophotography
.venv\Scripts\python.exe -m solarproc file D:\Astrophotography\capture.ser
```

### Commands and options

| Command | What it does |
|---|---|
| `run` | Both stages, `scan` then `process` |
| `scan` | Stage 1: catalogue the captures (`catalog.csv`, `catalog.json`) |
| `process` | Stage 2: stack and finish each capture |
| `list` | The folders, captures and mosaics a run would process, to pick from with `--only` |
| `file FILE…` | One capture file, or several images as one burst, outside the library |
| `info` | The tool described as JSON (what AstroProc reads) |
| `init-config FILE` | Write every setting with its default to a JSON file |

Options of `run`, `scan` and `process` (`file` and `list` take the ones that apply to them; `--help` after
any command lists its own):

| Option | What it does |
|---|---|
| `--root DIR` | The photo library (Sun folders are found by name) or one folder in it; only ever read |
| `--out DIR` | The results folder for a single capture (choose it with `--only`) |
| `--output-dir DIR` | The shared output folder, a name inside the library or an absolute path (default `_processed`) |
| `--config FILE` | A JSON settings file (see `init-config`) |
| `--set SECTION.KEY=VALUE` | Change one setting, e.g. `--set finish.flatten_limb=0.7` (repeatable) |
| `--json` | Events as JSON lines on stdout (for AstroProc) |
| `--skip-done` | Leave out captures that already have a result (by default each run makes a new stamped folder) |
| `--overwrite` | Write into a capture's newest result folder instead of a new one |
| `--only ID` | Process exactly this folder, capture or mosaic (repeatable; ids from `list`), even one `catalog.csv` set to `process = no` |
| `--match TEXT` | Only captures whose id contains this text, e.g. `2026-05` |
| `--keep-work` | Keep the temporary frame crops (for debugging) |
| `--gear-setup SETUP` | The gear setup from the shared gear file; `auto` (default) uses the folder's setup, else the camera's locked one |
| `--gear-confirmed` | Carry on when a capture's camera or the Sun's measured size disagrees with the gear setup |
| `--site-name NAME` | Use this saved site (from AstroProc's Site tab) for this run, over the locked one |
| `--orientation` | `solar` (the Sun's north up; default), `celestial` (north up, east left) or `as-shot` |
| `--flatten-limb X` | How much limb darkening is divided out: 0 (as it looks; default) to 1 (an evenly lit disc) |
| `--colour` | `neutral` grey (default), `solar` (a warm tint) or `as-shot` (the camera's colour) |
| `--review` | `run` only: pause after the scan so you can check `catalog.csv` |
| `--from STAGE` | `run` only: the first stage to run (`scan` or `process`), e.g. to resume after a review |

## What it finds

Folders whose name says **Sun** or **Solar** (also Sonne, Soleil; `general.targets`), and inside them:

- videos: SER, AVI (raw or compressed), MP4/MOV from a DSLR or mirrorless camera or a phone;
- still bursts: JPEG/TIFF/PNG, camera raw (CR2, CR3, NEF, ARW, DNG ...) or FITS files of the same
  size and exposure, taken within `burst.max_gap_s` of each other; a single raw is a capture too;
- FITS cubes (many frames in one file);
- calibration: darks, bias, flats and flat-darks, in folders named so (`darks`, `flats`, `dark
  flats` ...) or under `Cameras\`, or marked by SharpCap's FrameType or a FITS file's IMAGETYP.

Each capture is looked at once: a **whole disc** (the Sun all in the frame) or a **close-up**.

## What it does with each capture

| step | |
|---|---|
| calibrate | a dark (same camera, size, gain, exposure) or bias, hot pixels, and a flat from the same session (less its flat-dark): dust, vignetting and a filter's rings taken out; the flat's own dust spots and session checked (`report.json` `flat.check`, a warning for a dusty flat from another session; since 0.2.1) |
| stack | whole disc: followed frame by frame, the best frames kept per alignment point; close-up: registered on its granulation |
| gear check | the disc's measured size against the setup's image scale and the ephemeris (pauses on a mismatch; `--gear-confirmed` carries on) |
| sharpen | the blur measured across the limb (with the limb darkening divided out) undone as far as the noise allows |
| limb darkening | always measured (the quadratic law's `a` and `b` in `report.json`); `finish.flatten_limb` divides it out, 0 to 1 |
| contrast | sunspots, faculae and granulation (`finish.contrast`) |
| colour | `neutral` grey, a warm `solar` tint, or `as-shot` |
| orientation | `solar` (the Sun's north up, from the P angle), `celestial` (north up, east left) or `as-shot`; north from `finish.camera_pa_deg`, else from the disc's drift with tracking off |

The setup's mirroring (a diagonal, a Herschel wedge) is undone first. The setup's filter decides the
processing path; with no filter in the setup the picture's colour is looked at. This version
finishes everything as white light: H-alpha and Ca-K captures are processed as white light with a
warning until their own finish lands.

## Mosaics

Close-ups taken one after another (each within `mosaic.max_gap_min` of the one before) with the
same camera, frame size and filter are a mosaic. Each panel is processed as a capture, then the
panels are registered on their overlaps, matched in brightness, blended, checked against the Sun's
disc from the ephemeris, and finished like a whole disc, in `<date>\mosaic_HHMM-HHMM_processed-...\`.
A mosaic is turned to north only with `finish.camera_pa_deg` (close-ups have no drift to measure).

## Eclipses

A capture taken during a solar eclipse is **left to eclipseproc**. Where it was taken: the frames' own
GPS when they recorded one (a phone, a camera with GPS), else the site set in AstroProc's **Site** tab
or as `general.site_lat`/`site_lon`; the capture counts between first and last contact there (with no
site at all: within a few hours of greatest eclipse anywhere). Two more cases count, for an eclipse
seen on a trip: frames whose GPS puts them where an eclipse was seen within 17 h (the camera's clock
may be in another zone than the computer's), and a capture in a folder named for an eclipse
("Total Solar Eclipse", "Eclipse 2026"; not "Lunar") within 17 h of one anywhere. An ordinary Sun
capture on an eclipse's day, with no such GPS or folder name, goes by your site only. These captures go
to eclipseproc, which makes the phase composite, timelapse and corona: solarproc says so in a warning
(log, `report.json`, AstroProc) and the capture's status is `handoff`. Set
`general.eclipse_frames = process` to stack it here anyway: the Moon's disc is then left out of the
stack and the limb fit.

## Results

```
_processed\Sun\catalog.csv, catalog.json                       the catalogue (set process = no to leave one out)
_processed\Sun\<date>\<capture>_processed-<YYYYMMDD-HHMM>_v<version>\
    final.png, final.tif (16-bit), final.jpg                   the finished picture
    stack_linear.tif, noise_linear.tif                         the stack and its noise (32-bit float, linear)
    report.json, session.json                                  what was done, the gear, the limb, the Sun's P, B0, L0
    session_health.md, .json                                   what happened during the capture (cloud, lost frames, seeing, drift)
    capture_advice.md, .json                                   what to change next time (f-ratio, exposure, frames)
_processed\Sun\<date>\mosaic_HHMM-HHMM_processed-...\           a mosaic (also coverage.png)
```

The **session health report** (since 0.2.2, astrocore 0.44's `health`, shared with planetproc) tells each
capture as a timeline from its frames' grades, brightness and position: cloud passing, frames where
the Sun was lost, the seeing worsening or changing steadily, drift across the frame (tracking) and
jumps; also in `report.json`'s `session_health` and the log. A close-up of the surface has no disc
to follow, so it gets no drift. It only reports.

The **capture advice** (since 0.2.3, astrocore 0.46's `advisor`, shared with planetproc) says what to
change next time: the f-ratio against the pixel size (3 to 5 times the pixel size in micrometres
samples best; needs the optic's aperture in the Gear tab; a whole disc that a Barlow would no longer
fit gets a note that finer sampling needs a mosaic or close-ups) and against the blur the stack
measured, clipping or a dim Sun (8-bit captures and camera raws), single frames longer than 20 ms,
few frames and a slow frame rate; in
`capture_advice.md` / `.json`, `report.json`'s `capture_advice` and the log. Advice only.

## Tests

```bat
.venv\Scripts\python.exe -m pytest -q tests
.venv\Scripts\python.exe tests\synthetic_check.py
```

`synthetic_check.py` runs the whole tool on a synthetic library (a drifting whole disc with darks and
a flat, four mosaic panels, an eclipse capture, a wrong and a mirrored gear setup) and prints ALL OK.
