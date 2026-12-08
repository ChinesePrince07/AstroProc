# deepskyproc — deep-sky (nebula, galaxy, cluster) processing

Point it at your photo library and it finds every deep-sky target, splits its
frames into nights, sorts and grades them, picks calibration frames from the
same night or your calibration library, and stacks them. Then it combines all
nights (and all exposure lengths, as HDR) into one linear image per optics and
finishes it: crop, light-pollution gradient removal, colour calibration, noise
reduction and four stretched pictures (natural, HDR core, enhanced, and eye:
stars in their true colour). The
linear files are kept too, for your own processing in Siril, PixInsight,
GraXpert etc. Your original files are only ever read.

Stages: **inventory** (sort, grade, plan calibration) → **calibrate** (master
bias/dark/flat) → **stack** (register and stack each light group of a night) →
**integrate** (all nights of a target together, per optics, HDR) →
**finish** (crop, gradient, colour, noise, stretches; fully automatic).

## Setup (Windows, once)

deepskyproc's building blocks (frames, stars, calibration, stacking, finishing) are in
**astrocore**, shared with cometproc, so keep both in `_tools`:

```
<your AstroProc folder>\_tools\
  astrocore\       (shared code; no command of its own)
  deepskyproc\     (this folder)
```

deepskyproc finds astrocore beside it (or through `ASTROCORE_PATH`); its own `.venv` needs
nothing extra. Use Python 3.13, 64-bit (3.10–3.12 still work). After updating to a new
version, run the `pip install` line again.

```powershell
cd D:\AstroProc\_tools\deepskyproc
py -3.13 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Or install it as a package (any folder, any OS), which also gives a
`deepskyproc` command:

```powershell
py -3.13 -m venv .venv
.venv\Scripts\python.exe -m pip install ..\astrocore ".[exif]"
.venv\Scripts\deepskyproc.exe run --root "D:\My astro photos" --review
```

**Cameras.** Any DSLR or mirrorless camera whose raw files LibRaw reads: Canon
CR2/CR3, Nikon NEF, Sony ARW, Fujifilm RAF (X-Trans too), Olympus ORF,
Panasonic RW2, Pentax PEF, DNG. Fujifilm X-Trans sensors are binned 3×3 into
an ordinary colour mosaic, so their results are 2/3 the size (no X-Trans
colour artefacts, and calibration stays exact). `exifread` is optional: without
it a built-in reader takes the date, exposure, ISO, camera and focal length
from the raw file.

**Your gear** (since 0.11): the pixel size and focal length behind the image
scale in the reports, the plate-solve hints and the chart come only from the
shared gear file, `_tools\astro_gear.json`, which you fill in once in
AstroProc's **Gear** tab (cameras, telescopes and lenses, reducers and Barlows,
named setups). Each night's light groups (they already split by optics) are
matched to a setup: a folder assigned a setup in the Gear tab, else a lens setup
whose focal length agrees with the EXIF one, else a telescope setup whose
focal length (with or without its reducer or Barlow) agrees with the one an
astronomy camera's FITS header carries (`FOCALLEN`; 1.0.2), else, for frames
with no focal length (a DSLR on a telescope), the camera's locked setup, or its only
telescope setup; with several and none locked (0.18), the stack's
plate solve chooses the nearest (within 35 %; two that fit about equally take the
nearest, no plate solve takes the first setup listed in the Gear tab), and the run
pauses after stacking, listing them, only when none fits. Or name one
for the run: `--gear-setup "SCT + reducer 1280 mm"`. Without a gear file (or with
no setups in it) the focal length comes from EXIF and the pixel size from the
built-in camera list, as before, and nothing pauses. The old settings
`camera.pixel_um` and `platesolve.focal_mm` are no longer used; in a settings
file they are ignored with a warning. See **Gear check** below.

**Astronomy cameras, phones, video** (since 0.8). FITS subs (.fit/.fits/.fts from
NINA, SharpCap, ASIAIR, APT …) are read like raw files: colour from `BAYERPAT`,
exposure, time (UTC `DATE-OBS`), gain, camera and focal length from the header,
and `IMAGETYP` says which frames are darks, flats or bias when no folder name
does. A target folder holding only JPEG/TIFF/PNG pictures (a phone, a camera
without raw) is processed from those, turned back into linear light. Videos
(SER, AVI, MP4) in a target folder are averaged into frames of
`video.seconds_per_frame` (10 s) under `_processed\<object>\_video_frames\`,
then processed like FITS subs. FITS and JPEG frames have no camera colour
matrix: their colour comes from the stars (photometric or star balance).

## Run

In AstroProc, pick deepskyproc, the library folder and Run; with *pause at review points* on it stops at
each checkpoint and you click **Continue**. From PowerShell (`--review` stops at each checkpoint and
prints the command to continue):

```powershell
.venv\Scripts\python.exe -m deepskyproc run --root "D:\Astrophotography" --review
```

**Targets** are folders whose names start with a catalogue designation:
`M42 - Great Orion Nebula`, `NGC 7000`, `IC 434`, `Sh2-155`, `B33` … (planets,
the Moon, comets and eclipses are left alone). Add other folders with
`general.target_include` (e.g. `["Night Sky"]`). **Other folder names**:
with `--set general.target_mode=any` every folder at the top of the library
that holds raw files is a target, whatever it is called (planets, Moon,
comets and eclipse folders, and folders named like Darks/Flats/Bias/Calibration,
are still left out). A target with only a few frames (fewer than 5 on every
night) is still processed, even a single frame (`general.small_sets`).
Folders of your own processing are never searched (`general.skip_folders`: names
containing "manual", "process", "edit", "export", "final", "backup", or `Temp`), so a
DSS or Siril result in `Manual Processing\M42 - …` is not taken for a night of
frames; if two target folders still share a name, the one nearest the top of the
library is used and the log says which was left out.
**Nights** come from each
frame's EXIF time, whatever subfolders the frames are in: frames before noon
belong to the night that began the evening before. `--target DIR` and
`--night YYYY-MM-DD` pick out one target or night.

**Choosing exactly what to process.** `deepskyproc list --root DIR` shows every
target and night a run would process (and the newest run folder of each);
`--only "M42 - Great Orion Nebula/2025-01-03"` (repeatable; a target's name alone
for all its nights) processes exactly those. Unlike `--target` with `--night`,
which combine every target with every night, `--only` takes each pair as named.
A target with only some of its nights named is **combined from those nights
alone** (its `session.json` lists them with `"nights_chosen": true`). In
AstroProc, **Choose…** next to the folder does this with tick boxes.

Results go into the library's shared output folder, sorted by object and date:

```
D:\Astrophotography\_processed\
  Jupiter\2025-01-10\<capture>_processed-...\                       (planetproc)
  Solar Eclipse\2024-04-08_processed-...\                            (eclipseproc)
  M42 - Great Orion Nebula\2025-01-05_processed-20250106-2130_v1.0.0\   (deepskyproc, one night)
  M42 - Great Orion Nebula\combined_processed-20261112-2135_v0.12.0\telescope\   (all nights)
  _calibration\deepskyproc\                     shared calibration masters, EXIF cache
```

**Every run gets its own folder, and earlier results are never overwritten.**
Each run of a night (or of `combined`) writes a new folder stamped with the
processing date/time and the tool version, the first run too
(`2025-01-05_processed-20250106-2130_v1.0.0`, `combined_processed-...`).
Folders with the plain name (`2025-01-05`, `combined`) hold results from before
0.12 and count as the oldest run. `--out DIR` writes its first run to `DIR`
as named. A re-run starting at a later stage (`--from stack`) reuses the earlier stages
from the newest folder: the manifest and plan are copied (so hand edits carry
over), the calibration masters are used where they are. A finish-only re-run
(`--from finish`) makes a new combined folder holding just the finished
pictures and refers to the newest integration. Resuming after a review, or
adding a stage that hasn't run yet, continues in the same folder. Add
`--overwrite` to write into the newest folder instead.

**Resuming across the whole library is safe**: with `--from calibrate` or
`--from stack`, a night that has no results of an earlier stage yet (a target
you added since the last run) runs those stages first instead of failing.

| command | what it does |
|---|---|
| `deepskyproc run --root DIR --review` | all stages, pausing after the inventory and after stacking |
| `deepskyproc run --root DIR` | all stages, hands-off |
| `deepskyproc run --root DIR --from calibrate --review` | resume after checking the sorting |
| `deepskyproc run --root DIR --from integrate` | resume after checking the stacks (integrate, then finish) |
| `deepskyproc run --root DIR --from finish` | finish again (e.g. with other settings), new folder |
| `deepskyproc run --root DIR --from stack --night 2025-01-12` | restack one night (new folder), keeping its sorting and masters |
| `deepskyproc inventory/calibrate/stack/integrate/finish --root DIR` | one stage only |
| `deepskyproc init-config my.json` | write every setting to an editable file; use with `--config my.json` |
| `deepskyproc info` | describe the tool as JSON (for a GUI) |

Common options: `--target DIR`, `--night YYYY-MM-DD`, `--only ID`, `--out DIR` (single
night only), `--config FILE`, `--workers N`, `--json`, `--overwrite`,
`--gear-setup NAME` (default `auto`), `--gear-confirmed`, and
`--set SECTION.KEY=VALUE` to change any one setting without a config file
(e.g. `--set stack.clip_sigma=2.5`). Inventory only: `--no-folder-hints`,
`--no-sheets`.

**Time and memory.** Every frame is read three times while stacking (measure,
then two passes), so a night of 400 frames takes roughly 20–30 minutes with 3
worker processes. Each stacking worker holds about 145 bytes per sensor pixel
(1.2 GB for an 8-megapixel camera, 2.6 GB for 18 megapixels); the default number
of workers allows for the memory that is free when the stack starts, and
`--workers 2` sets it by hand.

**Large sensors** (since 0.17). When even one stacking worker wouldn't fit with
the frame whole, each group is stacked in **bands of rows** (`stack.bands`,
"auto"; a number forces it, 1 = never): a worker warps and sums only its band's
rows (about 62 + 82/bands bytes per pixel), and the main process needs the larger
of about 108 and 28 + 120/bands. The stack is exactly the same as stacking the
frame whole (checked on the synthetic nights). Each band reads every frame
again, so it takes longer; the log says when bands are used. With 16 GB free a
61-megapixel camera stacks in a few bands.

## Getting cleaner data at the telescope

The tool can repair a lot, but these make the biggest difference at capture:

- **Dither**: move the mount a few pixels (10–20 px) between exposures in a
  random direction. It turns the sensor's fixed pattern into random noise that
  stacking averages away; steady drift in one direction is what makes streaks.
- **Expose the sky well above the read noise.** Your telescope frames have the
  sky only 5–10 ADU above black (out of 4095) against 3–5 ADU of noise, so
  read noise, dark current and pattern dominate. Longer subs (or a higher ISO)
  until the sky peak sits about 1/5–1/4 of the way up the histogram help most.
  The capture advice (below) measures this for each night against your camera's read noise
  and says which sub length would do.
- **Darks**: with the scope covered light-tight (or the camera's body cap on),
  at about the same temperature, 15+ frames. The library darks now work well
  too, thanks to dark optimisation.
- **Flats every session**, without moving the camera, focus or filter between
  lights and flats: dust moves, and a flat from another night leaves dust
  shadows (the 200 mm nights used flats from November 2022).

**What happened during the night: the session health report** (since 0.20, astrocore
0.44's `health`; the same in every tool). After the inventory, and again after stacking,
`session_health.md` (to read) and `session_health.json` (the same findings, for AstroProc)
beside `manifest.csv` tell the night as a timeline, from the numbers every frame already
has, per light group:

- *cloud or haze*: the star count fell 40 % or more and the sky rose (or, after stacking,
  the stars dimmed): "star count fell 45 % and the sky rose 1.8x from 02:10 to 02:40";
- *trailing*: elongation above the grading limit (1.6, or 1.3x the group's usual) for a
  stretch: trailing, wind or a cable snag;
- *soft stars*: star size 1.5x the group's sharp level for a stretch (focus, dew, seeing);
- *the sky brightening* 1.5x or more: dawn or moonrise at the end, twilight at the start;
- *the optics cooling*: star size falling over the first 10 minutes or more, then settling;
- *focus drift*: star size growing steadily, 20 % or more over an hour or more;
- *gaps* of 5 minutes or more with no frames;
- after stacking, from the registration: *drift in one direction without dithering*
  ("85 px toward the top-right over 3 h, never dithered: dither next time"), frames that
  *hardly moved*, *jumps* (re-framed, a bump, a meridian flip), or that the frames *were
  dithered*.

It is rule-based and only reports: a single bad frame is the inventory's reject (with its
reason in `manifest.csv`); a stretch of them is a finding here. The log lists the findings
too.

**What to change next time: the capture advice** (since 0.22, astrocore 0.46's `advisor`; the
same in every tool). After stacking, `capture_advice.md` (to read) and `capture_advice.json`
beside `manifest.csv` turn the night's numbers into advice, per light group:

- *the sub length*: each calibrated frame's noise against the read noise of the group's master
  bias (else its dark). When the sky's noise is not well above the read noise, longer subs
  are advised, up to where the sky's noise variance is 10x the read noise's (read noise then
  adds under 5 %): "subs of 4 s: the sky's noise is 0.7x the read noise (read-noise limited),
  so read noise adds 68 % to each frame's noise. Subs of 30 s would lift the sky's noise to 2.0x
  the read noise: the same hours would count as about 127 % more exposure (at most 8x at once)".
  The longer subs stop where the sky would pass 15 % of full scale (room for stars) and at 8x at
  once; when they would gain under 15 % it is only worth knowing, not a change; already elongated stars add
  a note that longer subs need better tracking, so a higher ISO may be easier. With the sky
  well above the read noise it says so, and how short subs could go at no cost. With no
  master bias or dark for the ISO it asks for about 20 bias frames;
- *dithering*: from the registration, whether the frames were dithered, and by how much to
  dither (at least 10 px and 3 star widths);
- *the sampling*: the measured star size in pixels (and arcseconds, with the image scale):
  under 1.5 px undersampled, over 4 px oversampled, with the reducer or Barlow factor that
  would give about 3 px.

Advice only: no result changes. The things to change are in the log too. astroplan warns
about the sampling before shooting, from the seeing setting, with the same rules.

**Your setups across nights: the optics history** (since 0.23, astrocore 0.47's `history`; cometproc
does the same). After stacking, each light group of the night becomes one row of the library's
`_processed\_calibration\optics_history.csv`: the night, target, gear setup, ISO and exposure, the
accepted lights' median star size (pixels, and arcseconds with the image scale), elongation, star
count and sky level, the target's altitude and the Moon (lit share, altitude, distance from the
target; from the shared site file, blank without one) and the run folder. A re-run of a night
replaces that night's row; earlier run folders are never touched. Once a setup has 4 nights, its
newest 2 are compared with the earlier ones, and a change is flagged in the log and in
`optics_history.md` / `.json` beside `manifest.csv`: "star size up 29 % since October 2026 on this
setup (3.09" against 2.40" over 3 earlier nights): check focus, collimation and spacing (or a spell of
poor seeing)", stars less round (tilt, collimation, tracking), or fewer stars at the same exposure
(dew, haze); a lower target than before is noted, since it alone swells stars. AstroProc's Results
tab draws each setup's nights (**Optics history**). Only reports: no result changes.

## Upgrading results made with an earlier version

Version 0.3 changes how frames are sorted (lit darks), calibrated (dark
optimisation, dark choice) and stacked (fixed pattern), so re-run from the
beginning: `run --root "D:\Astrophotography" --review`. Every night
gets a new stamped folder (the old ones stay); your hand edits in
`manifest.csv` and `calibration_plan.csv` are carried into the new folders.
The calibration masters are reused, but every night is stacked again, so
allow a few hours for all targets.

Version 0.5 changes integration (saturation hand-over, edge fading) and
finishing (sky colour, banding, noise, colour balance) but not the nights'
stacks: `run --root "D:\Astrophotography" --from integrate` redoes
those two stages for every target in a few minutes each, into new stamped
`combined_processed-...` folders.

Version 0.6 adds cameras, folder layouts and small sets; for your existing
library nothing changes except the image scale in new stack reports, so there
is no need to re-run.

Version 0.7 moves the building blocks to astrocore (shared with cometproc) without
changing what they do: no need to re-run. New folders are stamped `_v0.7.0`.

Version 0.10 removes the large colour blotches in the faint sky (`finish.sky_colour`);
the night-to-night comparison is made while integrating, so run
`--from integrate` (a few minutes per target); a finish of an older integration
uses `smooth` instead.

Version 0.16 changes stacking (each frame's row banding removed before the
frames are added) and records each frame's focal length: `run --from stack`
re-stacks every night (the slow stage) and redoes integration and the finish.

Version 0.15 changes integration and the finish (short stacks aligned, colour
corners, row banding): `run --from integrate` redoes both for every target.

Version 0.14 changes only the finish (a darker, cleaner sky, pale stars, edge
tints and the telescope's colour balance; see the CHANGELOG): `run --root
"D:\Astrophotography" --from finish` re-finishes every target in about a
minute each.

Version 0.8 adds photometric colour and `chart.jpg` (with ASTAP), and 0.9 the
picture options (star colour, star size, stretch, noise; see *Choosing how the
pictures look*): `run --root "D:\Astrophotography" --from finish` makes
new finished pictures for every target in about a minute each (`--from integrate` also redoes the integration).

## Review checkpoints

**1. After the inventory** (each night's folder):

- `contact_sheets\light*.jpg` — every light, with time, exposure, star size
  (FWHM) and star count; `reject.jpg` — frames graded out, with the reason in
  red; `dark.jpg`, `flat.jpg` … — calibration frames found in the night's own folder.
- `manifest.csv` — change a frame's `cls` to fix it: `light`, `reject`,
  `skip`, `bias`, `dark`, `flat`. Hand edits survive re-running the inventory.
- `calibration_plan.csv` — per light group, the bias / dark / flat (and the
  flat's own dark flat or bias) it will use, with the flat-fit scores of the
  other flats (`flat_alternatives`) and notes (missing darks, scaled darks,
  no flats). To change one, paste another set's id (as listed in
  `calibration_sets.json` or the alternatives) into the column, or write
  `none`. Hand edits survive re-running the inventory.

**2. After stacking**: look at `stacks\<group>\preview.jpg` (and
`preview_hdr.jpg`), and set `use` to `no` in `stacks\stacks.csv` for any stack
that should stay out of the combined image.

### Gear check

The run also stops, even without `--review`, when the gear doesn't fit the
frames. The stage finishes first (other nights carry on; a target waits with
its integration until all its nights are confirmed), then `review_needed` says
what disagrees and gives the command to continue, and the run ends with exit
code 3:

- **after the inventory**, from the light frames' EXIF: a different camera; a
  lens focal length that isn't the setup's (5 %, or outside a zoom's range); a
  FITS focal length that fits neither the telescope setup's effective focal
  length nor the telescope's own, or none on a lens setup; frames no
  setup matches; frames of one light group that match different setups;
- **after stacking**, measured: each stack is plate-solved (when ASTAP is
  installed; `platesolve.check_stacks`) and its image scale compared with the
  setup's. More than 10 % off gives the focal length the measurement implies,
  e.g. *"the effective focal length is about 800 mm (a reducer or Barlow missing
  from the setup, or the wrong setup?)"*;
- **each frame's focal length** (since 0.16, a note, never a pause): from how
  much its stars had to be scaled to line up with the stack's reference frame,
  whose focal length is the plate-solved one (else the setup's or EXIF's), in
  `stacks\focal_lengths.csv` (frame, group, time, scale, focal length) and as
  `frame_focal` per group in gear.json. A change of more than 1 % over the night
  (refocused, spacing slipped, a zoom lens knocked) gives a warning. Frames more
  than 3 % off the reference's scale don't align at all.

Fix the setup in the Gear tab (or choose another with `--gear-setup`) and run
again, or keep the gear as it is with the command given, which ends in
`--gear-confirmed`, e.g.

```powershell
deepskyproc run --root "D:\Astrophotography" --from calibrate --gear-setup "SCT 2000 mm" --gear-confirmed
```

Continuing like this skips nights that already got as far as the run goes and
targets already finished since their nights were stacked. A confirmed check
stays confirmed for later runs of that night while nothing new disagrees. The
check is kept in each night's `gear.json` and `session.json` (setup, how it was
matched, expected and measured image scale, the implied focal length, what
disagreed, whether it was confirmed), and the stack reports name the setup
(`gear_setup`, `image_scale_arcsec_px`).

## How frames are sorted and graded (stage 1)

- **Folder names first**: frames under a folder named bias/dark/flat take that class.
- **light**: at least 12 stars, or a few stars plus bright structure (short
  exposures of a nebula core).
- **flat**: starless, lit at least 5x above its noise, exposure up to 5 s.
- **dark / bias**: any other starless frame (bias if 1/1000 s or shorter).
  A starless frame taken between two lights with the same settings is a light
  under cloud. A "dark" that is brighter in the middle than in the corners
  (more than `inventory.dark_max_lit_adu`, 0.3 ADU) caught light through the
  optics — a leaky cover, cloud, twilight — and becomes `reject` with a note:
  subtracting it would take real sky away in a vignetted pattern (negative sky,
  colour casts, dark corners). On real M42 nights, darks shot under a leaky cover
  had 9–18 ADU of light in them, more than the whole sky signal
  of the telescope frames.
- **Light groups**: same optics, ISO and exposure (exposures within 15% stack
  together). Optics come from the EXIF focal length: a camera lens reports it
  ("200mm"), a telescope doesn't ("telescope").
- **Grading** within each group, against the group's medians:
  star size over 1.5x (focus, seeing, shake), elongation over 1.6 or 1.3x
  (trailing, wind), under half the stars (cloud, haze, dew), sky over 2.5x
  (twilight, Moon). Graded-out frames become `reject`; nothing is deleted.

## How calibration is chosen (stage 1) and made (stage 2)

- **Library**: `Cameras\<camera>\Bias|Darks|Flats|Dark Flats\<description>\...`.
  ISO, exposure, date and camera come from EXIF; words in the description
  (`200mm`, `1250mm`, `FocRed`, `Lpro`, `13C`, dates) are kept as tags.
  Top-level library folders named like `Darks`, `Flats`, `Bias` or
  `Calibration` are libraries too (`general.calibration_auto_dirs`), in any
  layout; a folder whose path doesn't say bias/dark/flat is classified from
  its frames (exposure, and how much light they caught).
- **Bias**: same camera and ISO. **Dark**: same ISO and exposure (±15%); with
  none, bias + dark current scaled from the nearest exposure. A night's own
  frames come first, then the library, nearest in date — but a set of fewer
  than `calibrate.min_dark_frames` (5) frames loses to a larger set scaled to
  the exposure: a master from one or two frames carries their noise into every
  light, where stacking can't average it away.
- **Dark optimisation** (`calibrate.dark_optimise`): each light gets bias +
  k × dark current, with k fitted to that light's own hot/warm-pixel pattern.
  It follows the sensor's temperature through the night and makes library
  darks shot at another temperature fit (real lights have come out at
  about 2x the dark current the library's 20 s dark predicts for 10 s). `k`
  is listed per frame in each stack's `report.json` (`dark_k`).
- **Flat**: same optics; each candidate (up to 6) is scored by how well it
  explains the lights' own vignetting (the lights' median background divided by
  the flat should leave only a smooth sky gradient). Among flats that fit about
  equally well (within 15%) the one nearest in date wins. "no flat" is scored
  too, and a CHECK note appears if no flat beats it. On a real night with a 200 mm
  lens this picked flats from a later session over the night's own, whose
  underexposure left banding (checked by stacking with both).
- **The flat's own calibration**: a dark flat with its ISO and exposure, else
  a bias at its ISO, else the camera black level.
- **Masters**: sigma-clipped means in two streaming passes (at most 64 frames
  each). Masters from the library are built once into
  `_processed\_calibration\deepskyproc\masters\` and shared by every night that
  uses them; they are named by a hash of their inputs, so a changed set makes a
  new master instead of overwriting one.
- **Hot pixels** come from the dark (else from the median of the lights) and
  are replaced by their same-colour neighbours.

## How stacking works (stage 3)

1. Each light is calibrated in memory (dark fitted to the frame, flat, hot
   pixels; nothing is written to disk) and its stars are measured at half
   resolution.
2. Reference: the sharpest frame among those with plenty of stars.
3. Registration: star triangles (shift-, rotation- and scale-free patterns),
   then all matched stars, give each frame's shift and rotation (and tiny scale).
   On the synthetic test the error against the true drift is under 0.1 px.
4. Brightness is matched to the reference with the median flux ratio of
   matched stars (haze, altitude); the sky level per colour by an offset.
5. Two streaming passes: weighted mean and spread, then each frame is compared
   with the mean and spread of the *other* frames (leave-one-out, with
   Student-t limits), so satellite and plane trails are rejected even in small
   stacks without throwing away good data. Weights are 1/noise².
   Before that, the trails are found and masked (since 0.21, see *Satellite and
   plane trails* below).
6. Saturated pixels (raw level ≥ 0.85 of clipping) and the area outside the
   flat's usable field are left out of each frame, so the stack stays linear;
   `maps.npz` records coverage, the saturated fraction and how much light the
   optics delivered (the flat) per pixel.

**Satellite and plane trails** (since 0.21, astrocore 0.45's `trails`). Each
calibrated frame is searched for straight streaks while it is measured (step 1):
the smooth sky taken away, stars taken out, a line search, and each line checked
along its whole length against the sky beside it (a trail is brighter than its
sides almost all the way; a row of stars, a nebula's core or a bright star is not).
A streak at the same place in several frames, on the sky or on the sensor, is a
feature (a diffraction spike, a nebula's edge, a bad column) and is ignored. With
`stack.trails` = `mask` (the default) each trail's pixels, as wide as its light
reaches, are left out of that frame before both passes, so a trail can't leak in
where the clip can't remove it: a stack smaller than `stack.min_clip_frames` (5)
isn't clipped at all, and trails of several frames over the same sky pull the mean
up. Each stack's `report.json` → `trails` lists them per frame (ends, angle, width,
brightness) with the share of pixel values masked, `trails.jpg` draws them on their
frames, and the log says so ("1 of 11 frames carried satellite or plane trails;
0.25 % of pixel values masked before stacking; no frame discarded"). `report` finds
and reports them and leaves them to the clip; `off` skips the search.
`stack.trail_sigma` (2.5) and `stack.trail_min_length` (0.08 of the frame's shorter
side) set how faint and how short a trail may be. A stack with no trails is the same
as before, to the bit.

**Fixed sensor pattern ("walking noise").** Before step 5, when the frames
moved on the sensor (drift or dithering, at least 20 px), whatever stays put on
the sensor is measured from the lights themselves and subtracted from every
frame: up to `stack.pattern_frames` (24) frames are registered into a sky
model, the sky is mapped back onto each frame and taken away, and a robust
mean of what is left at each sensor pixel is the pattern — warm and cold
pixels, dark residues, dust shadows the flat didn't match (scales up to ~1/12
of the frame). Stars and the nebula move with the sky, so they cancel. Without
it, frames that drift the same way all night (no dithering — real 200 mm
nights drifted 3–6 px per frame in one direction) smear that pattern into
streaks. `pattern.npy` keeps the pattern removed. It needs about 25 MB of
memory per frame used (~600 MB at the default).

**Calibration check: dust and flats against the lights** (since 0.19, astrocore
0.43's `calcheck`; the same in cometproc). A flat corrects the lights only as well as
it matches them, and dust moves when the camera comes off or a filter changes. Two
checks say so, as warnings in the log and as `calibration_check` in the night's files:

- *After the inventory* (`summary.json`): the chosen flat's age against the lights
  (a library flat more than 30 days away is a warning), a flat that fits the lights'
  vignetting no better than no flat at all, and a flat in the library that fits it
  clearly better (5 % or more) than the one chosen. The plan picks the flat closest in
  time among flats that fit about as well as the best, so the better one is often
  older: set `flat` in `calibration_plan.csv` to use it.
- *After stacking* (each stack's `report.json`, `stacks\summary.json`): the fixed
  pattern above holds exactly the dust the flat missed. Dark spots in it at least
  1.2 % deep (and 5x its noise) are **dust shadows the flat does not cover**; bright
  ones are **dust the flat carries that the lights no longer have**. Each is named by
  where it is on the frame ("2 dust shadows top-left, up to 3.1 % deep; flat
  Flats/ISO-800, shot 41 days from the lights; Flats/2022-11 fits the vignetting
  better"), and `calibration_check.jpg` shows the pattern with them ringed. Bright
  extended objects in the stack (a nebula's core) and their drift are left out of the
  search, since a small registration error there can look like a shadow. Without
  drift or dithering there is no pattern, and the log says the dust was not checked.

The review pauses after the inventory and after stacking count these warnings. Nothing
is changed by the check: the stack already has the pattern taken out, so a warning
says the flat (or the next night's flats) should be looked at, not that this stack
is spoiled.

**Row banding per frame** (since 0.16, `stack.deband_frames`, on). A DSLR
reads each sensor row with its own small offset, which also drifts along the
row. Averaged over frames it would mostly go — unless the frames drifted along
the rows without dithering: then a sky row sits on the same sensor row in every
frame and the banding adds up to horizontal streaks (the M45 telescope nights).
So each calibrated frame's rows are measured first (per colour, the frame minus
its smooth sky, stars left out, averaged over each eighth of the row) and the
row-to-row part is taken away. Only frames whose rows clearly differ more than
their noise allows are changed; the stack log and `frame_banding` in its
report say how many. About a second per 24 MP frame.

## How integration works (stage 4)

Per target and optics, all nights' stacks (with `use = yes`): aligned to the
stack with the most total exposure (rotation, shift and scale, so the
telescope with and without the focal reducer still line up: on real data one
night's stack came out at 1.434x another's), brightness scaled by
star fluxes measured in matched apertures (and by scale², since a pixel that
covers more sky collects more of a nebula), each stack's sky difference to the
reference removed -- its brightness as a smooth surface (`integrate.gradient_match`;
the nebula cancels in that difference), its colour only as a gentle quadratic
(`integrate.colour_match`: a smooth colour match would copy the reference night's
large colour blotches onto every other night, so averaging couldn't even them out;
until 0.10 that is what happened, and a 200 mm M42's sky colour followed the
reference night at 0.9 correlation) -- then combined weighted by 1/noise², coverage and the square of the light the
optics delivered there (vignetted corners are noisier once flat-fielded: the
telescope's flat falls to 16% in the corners), fading in over 8% of the width
from each stack's field edge (a field's edge often keeps a little vignetting
the flat didn't remove; where another night covers it, that night takes over
gradually). Where a long exposure saturated, its weight falls with the share of
its frames that were saturated there (zero from half of them on), so shorter
exposures take over -- while a hot pixel that read as saturated in one or two
frames of a drifting night costs next to nothing (before 0.5 it dropped the
stack there, leaving streaks of the other nights on a real 200 mm M42). So mixing
exposure lengths gives an HDR result automatically (e.g.
the Trapezium region of M42). `contribution.jpg` shows which stack dominates where.

While combining, each stack's large-scale colour (R-G and B-G over ~1% of the
width, stars left out, judged with the stars made white) is compared: colour all
nights share is real sky, colour that differs between them is not. `maps.npz`
keeps, for every part of the field, how much of the colour the nights agree on
(colour is kept by half where it stands 2x above its night-to-night scatter); the
finish uses it (`finish.sky_colour = "compare"`).

Before anything else, each stack's colour change from the middle of its field to
the edge (`integrate.colour_vignetting`) is measured on its sky and divided out: a
flat from another night leaves the corners a percent or two redder or bluer, which
the colour matrix and the stretch turn into pink corners, and with the nights
rotated against each other those corners overlap. A stack with few stars (a short
group, or frames spread over several pointings) that can't be aligned with the
usual 8 matched stars is accepted with 4 when another stack of the same night
agrees on its rotation and scale.

Where only some nights cover part of the field (a night framed differently),
that part is deeper than the rest. Brightness matches across the boundary, but
the noise level changes, and an automatic stretch can make the noisier side
look a little darker; noise reduction in post-processing evens it out.

## How finishing works (stage 5)

Fully automatic, per target and optics, on the integrated linear image:

1. **Crop** to the largest rectangle where the integration is at least 30% as
   deep as its deepest part (`finish.crop_min_depth`), so edges covered by only
   one night, ragged rotation corners and the faded field edge go. Uses the
   depth map integrate writes since v0.2 (`maps.npz`); for a combined image made
   by v0.1 it can only crop to where data exists and says so: run
   `--from integrate` once (seconds per target, the stacks are reused).
1b. **Banding** (`finish.deband`): rows (or columns) offset from each other —
   the Canon read-out pattern, strong in short exposures — are measured along
   each line (stars left out) and removed, but only when lines differ clearly
   more than they do along diagonals, which share the image's noise and stars but
   not a row pattern (M45 through the telescope: 6x; your other images: none).
   Banding whose level changes along the row (undithered frames that drifted
   along the rows keep it, as on the M45 telescope night) is then measured in
   windows of ~1/16 of the row and removed the same way.
1c. **Colour fringes** (`finish.align_colours`): a lens images red and blue at a
   slightly different scale than green (lateral chromatic aberration), which
   gives stars red and blue edges. Red and blue are matched to green with a
   scale/shift fitted to the centres of a few hundred stars; it is applied
   only when the stars clearly show it (a real 200 mm lens: red 0.9 px off at the
   edges, 0.17 px after).
2. **Gradient removal.** The frame is cut into about 32 cells across; each
   cell's sky level is a median (stars ignored). Starting from the darker cells
   across the whole width and height, a smooth surface (polynomial,
   `finish.background_degree`, default 3) is fitted again and again, each time
   leaving out cells that stand above it (nebula, galaxy) or below it (dust),
   until it settles on the sky; that surface is subtracted per colour.
   `background_samples.jpg` shows which cells were used (green) and left out
   (red), `background_model.jpg` the surface removed. A large nebula that fills
   the frame keeps its outer glow better with degree 2; a steep gradient from
   a city or a flat mismatch needs 3–4. A colour tint the polynomial can't
   follow -- rising over the last few hundred pixels of one edge, as on real
   200 mm M45 and M31 pictures -- is taken from the sky cells' leftover colour
   and removed as colour only (`finish.background_colour_detail`); cells the fit
   rejected (nebula, galaxy) take no part, so their colour stays.
3. **Colour.** The camera's own colour matrix and daylight white balance (read
   from the reference raw file) turn camera RGB into real colour. Then:

   **Photometric colour** (`finish.colour = "auto"`, the default, when it can be
   done): the picture is plate-solved with ASTAP, its stars are matched to Gaia
   DR3, and each star's BP-RP colour gives the colour it should have (its
   temperature, relative to a 5800 K Sun-like star being white,
   `finish.eye_reference_k`). Red and blue gains bring the measured colours to
   those; `colour_calibration.jpg` plots every matched star (on the line =
   right). Unlike making the median star white, this keeps a blue cluster blue
   and dust-reddened stars red. It needs [ASTAP](https://www.hnsky.org/astap.htm)
   with a star database (ASTAP's download page says which suits your field of
   view; D50 is the usual choice) and internet the first time a field is used (Gaia answers are cached
   in `_processed\_calibration\deepskyproc\gaia_cache`). The solve starts from
   the object the folder is named after ("M42 - …" → M 42's position, from the
   bundled NGC/IC catalogue) and the image scale of the gear setup (a DSLR on a
   telescope records no focal length, so the setup is what makes the solve fast).
   A solved scale more than 10 % off the setup's is warned about, with the
   focal length it implies.
   Gaia is asked at VizieR in Strasbourg, then its mirrors at Harvard, Pune and
   Tokyo, a wide field (a camera lens) in ~1.25-degree cones, since one big cone
   takes the server minutes; if none answers (a firewall blocking Python is the usual reason), the
   rest of the run doesn't wait for it again.
   When it can't be done (no ASTAP, no internet, too few stars), the log says
   why and the star balance below is used. `finish.colour = "photometric"`
   warns instead of just noting it; `"matrix"` always uses the star balance.

   **Star balance** (otherwise): the
   median star is made white (aperture photometry on stars over dark sky — stars
   inside a bright nebula take on its colour and are left out) — this
   also removes the L-Pro filter's tint. Each target's balance is recorded per
   camera and optics (`_processed\_calibration\deepskyproc\colour_balance.json`)
   when it rests on at least 40 stars on dark sky; a field that can't be balanced
   on its own stars — few of them on dark sky, or an unusual mix such as the
   Pleiades, whose bright stars are all hot and blue — uses the balance the same
   camera and optics gave on other targets instead, or, when these optics have
   none yet, the one the camera gave with its other optics (the log says so;
   `finish.star_white_balance` = "auto", "image", "equipment" or "none").
   Photometric colour (above) remains the better answer for a telescope field. The darkest sky is set to neutral grey, measured on a smoothed copy
   so the noise can't bias it, and set again after noise reduction.
4. **Noise reduction**: wavelet (à trous) noise reduction of brightness, with the
   noise measured on the faint sky at each scale (in a stacked, resampled image it
   is blotchy, stronger at coarse scales than white noise; up to 2x the white-noise
   level is treated as noise), after small dark specks are filled in. Colour noise is measured at every scale on the faint
   sky (the colour matrix amplifies it, and it is blotchy rather than fine) and
   removed at each scale, then colour is smoothed further where the signal is
   faint, and over ~2% of the width where there is nothing but sky; stars keep
   their own colour, and bright stars don't spread theirs around them. Clipped
   star cores are made neutral.

   **Sky colour** (`finish.sky_colour`): then the large colour blotches of the
   faint sky -- a few hundred pixels across, from each night's light pollution,
   flats and colour noise -- are faded by how much the nights disagree on them
   (the integration's agreement map), or, for a single night, where the sky has
   no brightness to carry colour. Only the large-scale colour changes: the
   brightness, the stars and fine nebula detail stay as they were. On a real 200 mm
   M42 the faint sky's blotches drop to less than half (`compare`) or to a tenth
   (`smooth`/`neutral`), with M42, M43 and NGC 1977 keeping their colour.
4b. **A clean sky for the pictures** (`finish.background_smoothing`; the linear
   files keep the sky as it was): where there is only sky — no nebula, galaxy or
   star, even averaged over ~8 px — brightness and colour are replaced by their
   local average over ~12 px (`finish.sky_smoothing_px`), taken over sky only so
   no light spreads in from the nebula, plus a quarter of the original texture
   (`finish.sky_grain`) so it doesn't look painted. The leftover blotches and the
   dark specks go with it; faint signal fades from untouched to smoothed between
   2 and 6 noise levels. Small stars' colour is averaged over ~2 px, so each is
   one colour instead of having red and blue edges.
5. **Stretches** (16-bit TIFF and JPEG):
   - `natural` — an automatic stretch (as Siril/PixInsight's auto-stretch:
     black point below the sky by its spread) that lifts the faint parts as if
     the sky were at 15 % grey (`finish.stretch_level`), then a curve takes the
     sky down to about 7 % (18 of 255, `finish.sky_level`) while what stands
     above it keeps its brightness: a dark sky without dimming faint nebulosity.
     Colour is kept through the stretch (near the black point colour fades to
     neutral, so the noisiest channel can't tint the sky). Stars are in their true
     colour (below) without the saturation boost, and their cores fade to white.
   - `hdr` — bright regions compressed first (log-brightness above the 90th
     percentile, on a 2% scale), so the core of M42 keeps its structure while
     the faint wings stay bright.
   - `enhanced` — `hdr` plus local contrast and more colour.
   - `eye` — as `natural`, always with every star in its true colour (since 0.14
     the same as `natural` unless `finish.star_colour` is changed; not made by
     default).
   `compare.jpg` puts the integrate preview and the looks side by side.

### Choosing how the pictures look

These options change only the finish, so trying one costs about a minute per
target (nothing is restacked); each try goes into its own new stamped folder,
and `report.json` lists the options used under `options`. In AstroProc they are
drop-down lists in the Settings tab; on the command line use `--set`.

| setting | choices | what it does |
|---|---|---|
| `finish.sky_colour` | `compare` (default), `smooth`, `neutral`, `keep` | large colour blotches in the faint sky: `compare` keeps the colour the nights agree on (real nebulosity, e.g. NGC 1977's blue and Orion's red glow) and fades colour that changes from night to night; `smooth` fades colour where the sky has no brightness to carry it (also used for a single night); `neutral` is stronger -- only clearly bright nebula keeps its large-scale colour; `keep` leaves it as stacked |
| `finish.star_colour` | `true` (default), `measured`, `white` | star colours in the natural, hdr and enhanced pictures: each star's temperature colour (pale, as the eye sees stars), its own average camera colour (vivid), or white |
| `finish.star_saturation` | number (default 1) | colour strength of the stars, separate from the nebula's |
| `finish.star_colour_amount` | 0 … 1.5 (default 1) | how much of that colour: 0 = white, 0.5 = half, 1.5 = stronger |
| `finish.star_reduction` | `off` (default), `light`, `strong` | makes stars smaller and their halos fainter, so the nebula stands out; the nebula itself isn't touched |
| `finish.stretch` | `gentle`, `normal` (default), `strong` | how bright the sky and the faint parts are: sky at about 13, 18 or 23 of 255; `gentle` keeps a darker, quieter sky (best for short total exposures such as M45 and M78); `strong` brings out faint nebulosity |
| `finish.background_smoothing` | number (default 1; 0 = off) | how much the sky-only parts are smoothed (`sky_smoothing_px`, `sky_grain` for the details) |
| `finish.noise_reduction` | `off`, `light`, `normal` (default), `strong` | how much noise is smoothed away |
| `finish.saturation` | number (default 1.25) | colour strength of nebula and sky: 1 = as calibrated, 1.5 = vivid |
| `finish.looks` | list of `natural`, `hdr`, `enhanced`, `eye` (default: the first three) | which pictures to make |

For example, white stars, a little smaller, only the natural picture, for one target:

```powershell
.venv\Scripts\python.exe -m deepskyproc run --root "D:\Astrophotography" --from finish `
    --target "D:\Astrophotography\M42 - Great Orion Nebula" `
    --set finish.star_colour=white --set finish.star_reduction=light --set finish.looks=["natural"]
```

The detailed settings behind the presets (`finish.sky_level`, `finish.stretch_level`, `finish.shadows_mad`,
`finish.denoise`, `finish.colour_denoise`) still work and win over the preset
when they are given.

**Star colours as the eye sees them** (the `eye` look, or
`finish.star_colour = "true"` for all looks; `"eye"` still works). A star's colour is set by its
temperature, and to the eye the colours are gentle: red giants look pale
orange, Sun-like stars cream-white, hot stars pale blue-white. Camera colour
and the saturation boost make them neon instead. Here each star's blue/red
brightness ratio is measured (aperture photometry on the calibrated linear
image; clipped cores are measured from the glow around them), the median star
is taken to be Sun-like (`finish.eye_reference_k`, 5800 K), and each star's
ratio relative to it gives its temperature by comparison with black bodies.
The star's own light (its round profile above the local background, and the
glow around a bright star on dark sky) is then given that temperature's colour
as shown on a screen (Planck's law through the CIE 1931 colour-matching
functions into sRGB with daylight white — e.g. 3500 K = 255,205,140,
5800 K = 255,247,235, 10000 K = 204,222,255), at the same brightness, with no
saturation boost. The nebula and sky keep their colour; knots of nebula and
very faint detections are left alone. Beyond a star's core, light counts as
its glow only where it has the star's colour (scattered starlight does; a
nebula's pink hydrogen glow around a star, like M43 around its star, doesn't),
and a star sitting on a very bright nebula (the core of M42) has only its core
recoloured. On a real M42 telescope image the
Trapezium and the other O/B stars come out at ~25,000–40,000 K (blue-white),
most field stars 4,000–8,100 K. `star_colours.csv` lists every star's
position, measured fluxes, temperature and colour; `stars_compare.jpg` shows a
full-resolution close-up of measured vs eye colours.
`--set finish.eye_colour_scale=0.7` calms the temperature spread (1.3
strengthens it); `--set finish.eye_reference_k=5000` makes all stars a little
warmer. To add the eye look to results you already have, just finish again
(`run --from finish`, a minute per target; nothing is restacked).

**GraXpert (optional).** If [GraXpert](https://github.com/Steffenhir/GraXpert)
is installed, its AI background extraction and noise reduction are used
instead of the built-in ones (`finish.engine = "auto"`). Put the GraXpert folder
in `_tools\GraXpert`, install it to Program Files, or set
`--set finish.graxpert_path="C:\...\GraXpert-win64.exe"`. Any GraXpert
failure falls back to the built-in methods with a warning; `engine = "builtin"`
never calls it.

**Chart** (`chart.jpg`, with a plate solve; `finish.chart`): the natural picture
with a grid of right ascension and declination, every NGC, IC and Messier object
in the field outlined at its catalogue size and labelled (Messier and named
objects first, at most `finish.chart_max_labels`), north and east arrows, a
scale bar, and the centre, field size, scale and orientation. The plate solve is
also written into `linear_calibrated.fits` (WCS keywords), so Siril, PixInsight
or ASTAP know where it points. Object data: OpenNGC by Mattia Verga
(CC BY-SA 4.0; astrocore `data/OPENNGC-LICENSE.txt`).

Everything is set under `finish.*` (see `init-config`); e.g.
`--set finish.looks=["natural"]`, `--set finish.stretch=gentle` for a darker sky,
`--set finish.background_degree=2`.

## Outputs

```
_processed\<object>\<YYYY-MM-DD>\                 one night
  session.json            source, night, tool version, stages run, what was reused
  manifest.csv            one row per raw frame: EXIF, measurements, class, quality, notes
  calibration_plan.csv    per light group: bias/dark/flat sets, flat scores, notes (editable)
  calibration_sets.json   the calibration sets considered, with their files
  summary.json            counts, light groups, plan, calibration check of the flats, warnings
  session_health.md/.json what happened during the night, as a timeline (after the inventory; again after stacking)
  capture_advice.md/.json what to change next time: sub length, dithering, sampling (after stacking; 0.22)
  optics_history.md/.json this night's rows in _processed\_calibration\optics_history.csv and its setups' drift (after stacking; 0.23)
  contact_sheets\*.jpg    labelled thumbnails per class
  calibration\
    calibration.json      per light group: the masters it uses; statistics of each master
    previews\*.png        stretched views of the masters
    hot_*.npy, *.npy      hot-pixel maps; masters from the night's own frames
  stacks\
    stacks.csv            one row per stack (set use = no to leave one out of integrate)
    focal_lengths.csv     each frame's focal length, measured (since 0.16)
    <group>\
      stack_float32.tif   linear RGB (32-bit float) — for Siril/PixInsight/GraXpert
      stack.fits          the same as FITS (R, G, B planes)
      preview.jpg/.tif    automatic stretch (gradient plane removed, star white balance)
      preview_hdr.jpg     asinh stretch that keeps bright cores
      maps.npz            coverage, saturated fraction, rejected fraction, optical throughput,
                          the share masked as trails (when there were some)
      pattern.npy         the fixed sensor pattern removed from each frame (if measured)
      calibration_check.jpg  that pattern with the dust the flat missed ringed (when there is some)
      trails.jpg          the frames that carried satellite or plane trails, each trail drawn (when there are some)
      report.json         frames used/left out, alignment, brightness, weights, noise, calibration check, trails

_processed\<object>\combined\                     all nights
  integrate.json, finish.json, session.json
  <optics>\
    combined_float32.tif, combined.fits   linear, as integrated
    preview.jpg/.tif, preview_hdr.jpg, contribution.jpg, report.json
    maps.npz              integration depth per pixel (for the finish crop)
    finished\
      natural.jpg/.tif, hdr.jpg/.tif, enhanced.jpg/.tif, eye.jpg/.tif   the finished pictures
      star_colours.csv, stars_compare.jpg   eye look: each star's temperature and colour; close-up
      linear_calibrated_float32.tif, .fits   cropped, gradient removed, colour
                                             calibrated, noise reduced, still linear
      chart.jpg                       with a plate solve: grid, NGC/IC/Messier objects, N/E, scale
      colour_calibration.jpg          photometric colour: Gaia vs measured colour of every matched star
      compare.jpg, background_model.jpg, background_samples.jpg
      report.json         crop, engine, background fit, colour matrix and star gains, noise, stretch
```

The stack and integrate previews are only a first look (camera colour, a plane
of gradient removed); the `finished` pictures are the result. If you prefer to
finish by hand, start from `linear_calibrated_float32.tif` (or from
`combined_float32.tif` to do everything yourself).

## For a GUI wrapper

Follows the shared astro-pipeline interface (`_tools\astro-pipeline-interface.md`,
same as eclipseproc and planetproc): `info` describes the tool, its stages,
review points and settings. `--json` streams one event per line (`run_start`,
`session_start`, `stage_start`, `progress`, `message`, `stage_done`,
`review_needed`, `session_done`, `run_done`, `error`); every event inside a
night carries `session` ("<object> <date>", or "<object> combined" for the
integrate and finish stages). Exit codes: 0 ok, 1 nothing to process, 2 bad arguments,
3 paused for review, 4 stage failed. `__main__.py` calls `freeze_support()`,
so it can be frozen with PyInstaller.

## Tests (Windows, Linux, macOS)

`tests/inputs_check.py`: a FITS target (lights, header-typed darks and bias in a
folder whose name says nothing) through every stage, a JPEG-only folder and a SER
video, with the real readers.

One command runs every tool's tests, each with its own Python: `run_all_tests.bat` in `_tools`
(double-click; `run_all_tests.sh` on macOS/Linux), or `python run_all_tests.py --quick` to skip
the slow end-to-end runs. pytest is needed for the astrocore and cometproc suites
(`--install-pytest` adds it).

```powershell
.venv\Scripts\python.exe tests\unit_check.py        # seconds
.venv\Scripts\python.exe tests\synthetic_check.py   # 10-20 minutes
```

`tests/unit_check.py`: X-Trans binning (colours, black levels, linearity),
CR3 and RAF metadata without exifread, the camera table and image scale, free
memory and worker counts, target folders in both modes and calibration
folders classified from their frames.

`tests/synthetic_check.py`: two synthetic nights at 300 mm with known truth —
tracking drift, rotation between nights, changing transparency, a light
pollution gradient, vignetting and dust, hot pixels, a nebula core that
saturates the long exposures, a trailed frame, a cloudy frame, satellite trails
in an 11-frame, a 6-frame and a 3-frame stack (too small to clip: only the trail
mask removes it), darks shot in the target folder, and a
calibration library with a decoy flat. Runs the real command line through
review, resume, integration, finishing and archival re-runs, and checks
classes, rejections, the flat choice, scaled darks, registration against the
true drift (< 0.15 px), trail removal and the trail report (no trail found
on the night that has none), noise reduction, rotation between
nights, the HDR core brightness against the truth, the light-pollution
gradient removed (sky range down ~150x), star colours against the true ones
(within 1%), the depth-aware crop, a finish-only re-run, resuming with a
target that was never inventoried, "darks" with a light leak rejected, the
dark current fitted to a night warmer than the library darks (x1.50, truth
x1.5), a fixed sensor pattern (pixel offsets plus a dust shadow) found in
drifting frames and removed, and the eye look's star temperatures following
the true star colours (correlation 0.97), and a library with other folder
names (`target_mode any`): a 3-frame target stacked and finished with darks
from an unlabelled `Calibration` folder. The fake raw files hold their frame's
recipe as JSON and are rendered when read, so the tests run the same way on
Windows (where worker processes start fresh) as elsewhere.

`tests/gear_check.py`: the gear check with a test gear file — light groups
matched to setups (lens focal length, the camera's locked setup), named setups
with a reducer, the image-scale check and the focal length it implies, the old
gear settings ignored with one warning, a wrong setup pausing after the
inventory with the command to continue, continuing with `--gear-confirmed`
(the stack reports' scale from the setup; finished nights skipped), and a
plate solve (a stand-in) measuring a scale 20 % off pausing after stacking.
Every test script uses a gear file of its own (`ASTRO_GEAR`; `tests/conftest.py`
does it for pytest), never yours.

`tests/unit_check.py` also checks that the old module names (`deepskyproc.frames`,
`deepskyproc.stack` …) are the astrocore modules and that the settings are unchanged.
astrocore has its own tests (`python -m pytest ..\astrocore\tests`).

## Contributing

Bug reports and pull requests are welcome. Please run both test scripts
before sending a change (the repository's `.github/workflows/tests.yml` runs the suite on every
push; see the root `CONTRIBUTING.md`), keep
results reproducible (never overwrite a user's earlier results, never write
into their photo folders), and add a check to `tests/` for new behaviour. A
problem with a particular camera is easiest to fix with one raw light and one
raw dark from it.

## Licence

MIT — see the suite's [`LICENSE`](../../LICENSE).
