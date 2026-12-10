# lunarproc — automated lunar processing

Hands-off lucky imaging for the Moon. Point it at your photo library and it finds every Moon
capture, calibrates, stacks, sharpens and finishes it, reports the Moon's phase, libration and
colongitude, assembles close-ups taken one after another into a full-disc mosaic, and combines a mono
camera's red, green and blue captures into colour. Originals are never modified and earlier results
are never overwritten.

lunarproc follows the shared tool interface (`astro-pipeline-interface.md`), so **AstroProc** runs it
like the other tools. Your gear (camera, telescope, Barlow or reducer, diagonal, filters) comes from
the shared gear file that AstroProc's **Gear** tab edits, and lunarproc checks it against every
capture.

## Setup (Windows, once)

Run `setup.bat` (`setup.command` or `./setup.sh` on macOS and Linux) in the AstroProc folder, or use
AstroProc's **Set up environment…** for this tool alone. lunarproc also needs
**astrocore 1.1.1 or newer** next to it in `_tools` (`_tools\astrocore`): the Sun and Moon pipeline
it shares with solarproc (settings included), the stacker, the frame readers, the gear file, the Moon's ephemeris, disc
finding, mosaics and colour are astrocore's.

## Running it

- **AstroProc**: pick lunarproc, the library folder, and Run.
- **Command line** (from this folder):

```bat
.venv\Scripts\python.exe -m lunarproc run --root D:\Astrophotography --review
.venv\Scripts\python.exe -m lunarproc run --root D:\Astrophotography --from process
.venv\Scripts\python.exe -m lunarproc list --root D:\Astrophotography
.venv\Scripts\python.exe -m lunarproc file D:\Astrophotography\capture.ser --colour mineral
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
| `--root DIR` | The photo library (Moon folders are found by name) or one folder in it; only ever read |
| `--out DIR` | The results folder for a single capture (choose it with `--only`) |
| `--output-dir DIR` | The shared output folder, a name inside the library or an absolute path (default `_processed`) |
| `--config FILE` | A JSON settings file (see `init-config`) |
| `--set SECTION.KEY=VALUE` | Change one setting, e.g. `--set finish.terminator_lift=0.3` (repeatable) |
| `--json` | Events as JSON lines on stdout (for AstroProc) |
| `--skip-done` | Leave out captures that already have a result (by default each run makes a new stamped folder) |
| `--overwrite` | Write into a capture's newest result folder instead of a new one |
| `--only ID` | Process exactly this folder, capture or mosaic (repeatable; ids from `list`), even one `catalog.csv` set to `process = no` |
| `--match TEXT` | Only captures whose id contains this text, e.g. `2026-05` |
| `--keep-work` | Keep the temporary frame crops (for debugging) |
| `--gear-setup SETUP` | The gear setup from the shared gear file; `auto` (default) uses the folder's setup, else the camera's locked one |
| `--gear-confirmed` | Carry on when a capture's camera or the Moon's measured size disagrees with the gear setup |
| `--site-name NAME` | Use this saved site (from AstroProc's Site tab) for this run, over the locked one |
| `--orientation` | `lunar` (the Moon's north up; default), `celestial` (north up, east left) or `as-shot` |
| `--terminator-lift X` | How far the dim ground near the terminator is brought up: 0 (as it is) to 1 (default 0.5) |
| `--colour` | A colour camera's capture: `neutral` grey (default), `natural`, `mineral` (raised colour) or `as-shot` |
| `--saturation X` | How much `mineral` raises the colour (default 3) |
| `--review` | `run` only: pause after the scan so you can check `catalog.csv` |
| `--from STAGE` | `run` only: the first stage to run (`scan` or `process`), e.g. to resume after a review |

## What it finds

Folders whose name says **Moon** or **Lunar** (also Luna, Mond, Lune; `general.targets`), and inside
them:

- videos: SER, AVI (raw or compressed), MP4/MOV from a DSLR or mirrorless camera or a phone;
- still bursts: JPEG/TIFF/PNG, camera raw (CR2, CR3, NEF, ARW, DNG ...) or FITS files of the same
  size and exposure, taken within `burst.max_gap_s` of each other; a single raw is a capture too;
- FITS cubes (many frames in one file);
- calibration: darks, bias, flats and flat-darks, in folders named so (`darks`, `flats`, `dark
  flats` ...) or under `Cameras\`, or marked by SharpCap's FrameType or a FITS file's IMAGETYP.

Each capture is looked at once: a **whole disc** (all of the Moon in the frame, at any phase) or a
**close-up**. Its filter comes from a FITS file's FILTER, a SharpCap or FireCapture settings file
(`Filter=`), or a word of its file name that names a colour filter (`Moon_221015_R.ser`,
`moon-blue.ser`, `moon_IR685.ser`).

## What it does with each capture

| step | |
|---|---|
| calibrate | a dark (same camera, size, gain, exposure) or bias, hot pixels, and a flat from the same session (less its flat-dark): dust and vignetting taken out; the flat's own dust spots and session checked (`report.json` `flat.check`, a warning for a dusty flat from another session; since 0.2.1) |
| stack | whole disc: followed frame by frame (a crescent too), the best frames kept per alignment point; close-up: registered on its craters |
| gear check | the Moon's measured size against the setup's image scale and the ephemeris, crescents too (pauses on a mismatch; `--gear-confirmed` carries on) |
| sharpen | the blur measured across the **lit** limb (the dark limb and the terminator are no edge of the blur) undone as far as the noise allows |
| stretch | `finish.terminator_lift` (0 to 1, default 0.5): the light's slow fall-off towards the terminator lifted on a log scale, each crater's own shading kept, so the bright limb and the terminator both read; the night side stays dark |
| contrast | crater and mare detail (`finish.contrast`) |
| colour | a colour camera's capture: `neutral` grey (default), `natural` (its faint true colour), `mineral` (that colour raised by `finish.saturation`: the "mineral Moon"), or `as-shot` |
| orientation | `lunar` (the Moon's north up, from its axis), `celestial` (north up, east left) or `as-shot`; north from `finish.camera_pa_deg`, else from the disc's drift with tracking off (less the Moon's own motion among the stars, about a degree), else from where the lit side lies against the bright limb's position angle (any phase but full) |
| report | the phase (waxing gibbous, 76 % lit ...), libration in longitude and latitude, colongitude, the axis's and the bright limb's position angles, size and distance, in `report.json`; and the lit share measured against the ephemeris (a warning when they disagree: is the capture's time right?) |

The setup's mirroring (a diagonal) is undone first. The setup's filters decide the processing path:
IR-pass, red, ND and polariser captures are finished as they are (grey); with no filter in the setup
the picture's colour is looked at (deep red alone is a red or IR-pass filter on a colour camera).

The **mineral Moon**: the colour channels aligned (the atmosphere's dispersion), balanced so the
Moon's average is grey, the colour smoothed (colour noise; `finish.colour_smooth_px`, by default
0.8 px per unit of saturation), then raised by `finish.saturation` (default 3). The brightness isn't
touched: all of the detail stays.

## Colour from a mono camera

A mono camera's captures through **red, green and blue** filters (and optionally a **luminance** —
clear, UV/IR-cut — or an **IR-pass** one), taken one after another (each within
`colour_sets.max_gap_min` of the one before) with the same camera and frame size, are a **colour
set**. Each channel is processed as a capture of its own (grey), then the channels are registered
onto the luminance (else green): turned and shifted (field rotation between filters on an alt-az
mount), then what is left between them taken out by a smoothed optical flow so crater rims don't come
out coloured. RGB is balanced on the Moon; with L (or IR) the brightness and detail are the
luminance's and the colour RGB's (`colour_sets.lum_weight`). The set is finished as
`colour_sets.colour` (`mineral` by default, or `natural`) in `<date>\colour_HHMM-HHMM_processed-...\`.

## Mosaics

Close-ups taken one after another (each within `mosaic.max_gap_min` of the one before) with the
same camera, frame size and filter are a mosaic. Each panel is processed as a capture, then the
panels are registered on their overlaps, matched in brightness, blended, checked against the Moon's
disc from the ephemeris, and finished like a whole disc, in `<date>\mosaic_HHMM-HHMM_processed-...\`.
A mosaic is turned to north from its lit side (or `finish.camera_pa_deg`).

## Lunar eclipses

A capture taken during a lunar eclipse (between its penumbral contacts, the same wherever the Moon is
up), or in a folder named for an eclipse ("Lunar Eclipse"; not "Solar") within 17 h of one, is **left to
eclipseproc**,
which makes the composite of the Earth's shadow and the timelapse: lunarproc says so in a warning
(log, `report.json`, AstroProc) and the capture's status is `handoff`. Set
`general.eclipse_frames = process` to stack it here anyway.

## Results

```
_processed\Moon\catalog.csv, catalog.json                      the catalogue (set process = no to leave one out)
_processed\Moon\<date>\<capture>_processed-<YYYYMMDD-HHMM>_v<version>\
    final.png, final.tif (16-bit), final.jpg                   the finished picture
    stack_linear.tif, noise_linear.tif                         the stack and its noise (32-bit float, linear)
    report.json, session.json                                  what was done, the gear, the limb, the Moon's
                                                               phase, libration and colongitude
    session_health.md, .json                                   what happened during the capture (cloud, lost frames, seeing, drift)
    capture_advice.md, .json                                   what to change next time (f-ratio, exposure, frames)
_processed\Moon\<date>\mosaic_HHMM-HHMM_processed-...\          a mosaic (also coverage.png)
_processed\Moon\<date>\colour_HHMM-HHMM_processed-...\          a colour set
```

Set your site in AstroProc's **Site** tab (the shared site file, `astro_site.json`), or
`general.site_lat` and `site_lon` for lunarproc only (`lunarproc_settings.json` is a profile for that), and the
Moon's size, libration and drift are worked out as seen from your site rather than from Earth's
centre (up to about 2 % and a degree apart).

## Limitations (0.1)

- Synthetic data only so far: there are no real Moon captures in the library yet. The first real
  ones are its real-data check.
- No feature labels yet (the roadmap's *report and labels* item), no earthshine HDR, no finish
  taught from hand-processed pictures (planetproc's `fit`).
- A colour set must be whole discs or close-ups of the same field; mosaics of colour sets aren't
  assembled.
- The Moon's ephemeris is the built-in one (Meeus), offline; Horizons isn't asked.

The **session health report** (since 0.2.2, astrocore 0.44's `health`, shared with planetproc) tells each
capture as a timeline from its frames' grades, brightness and position: cloud passing, frames where
the Moon was lost, the seeing worsening or changing steadily, drift across the frame (tracking) and
jumps; also in `report.json`'s `session_health` and the log. A close-up of the surface has no disc
to follow, so it gets no drift. It only reports.

The **capture advice** (since 0.2.3, astrocore 0.46's `advisor`, shared with planetproc) says what to
change next time: the f-ratio against the pixel size (3 to 5 times the pixel size in micrometres
samples best; needs the optic's aperture in the Gear tab; a whole disc that a Barlow would no longer
fit gets a note that finer sampling needs a mosaic or close-ups) and against the blur the stack
measured, clipping or a dim Moon (8-bit captures and camera raws), single frames longer than 20 ms,
few frames and a slow frame rate; in
`capture_advice.md` / `.json`, `report.json`'s `capture_advice` and the log. Advice only.

## Tests

```bat
.venv\Scripts\python.exe -m pytest -q tests
.venv\Scripts\python.exe tests\synthetic_check.py
```

`synthetic_check.py` runs the whole tool on a synthetic library (a drifting gibbous Moon with darks
and a flat, a colour camera turned 25°, four mosaic panels, an LRGB set with field rotation, a lunar
eclipse capture, a wrong gear setup) and prints ALL OK.
