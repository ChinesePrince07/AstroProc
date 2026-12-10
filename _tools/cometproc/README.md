# cometproc — comet processing

Point it at your photo library and it finds every comet folder, splits its
frames into nights, sorts and grades them by the comet itself, calibrates them
(the shared calibration library and masters, as deepskyproc's), finds the comet and the stars
in every frame, and stacks the frames twice:

* **on the stars**, with each frame's comet left out → a sharp star field;
* **on the comet**, with the stars left out → a sharp comet.

Then it finishes the pictures: a **composite** (sharp stars + sharp comet), the
**comet without stars**, an **HDR** version, three **coma/tail structure**
images (Larson–Sekanina, 1/ρ, radial), a **chart** with north, east, the
comet's motion and the direction of the Sun (from JPL Horizons), and a
**motion animation** (GIF and MP4). The linear layers are kept for your own
processing. Your original files are only ever read.

Stages: **inventory** (sort, grade, plan calibration) → **calibrate** →
**locate** (comet and stars, both alignments, JPL Horizons) → **stack** →
**finish**.

## Setup (Windows, once)

cometproc is built on **astrocore**, the code it shares with deepskyproc (frames,
calibration, stacking, finishing), so keep both in `_tools`:

```
<your AstroProc folder>\_tools\
  astrocore\        (shared code; no command of its own)
  cometproc\        (this folder)
```

deepskyproc itself isn't needed any more. cometproc finds astrocore beside it (or through
`ASTROCORE_PATH`).

Use Python 3.13, 64-bit (3.10–3.12 still work):

```powershell
cd <your AstroProc folder>\_tools\cometproc
py -3.13 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Or install it as a package (gives a `cometproc` command):
`pip install ..\astrocore -e .`.

## Run

In AstroProc, pick cometproc and Run; with *pause at review points* on it stops after sorting and after
locating the comet, and you click **Continue**. From PowerShell (`--review` stops the same way and prints
the command to continue):

```powershell
.venv\Scripts\python.exe -m cometproc run --root "D:\Astrophotos" --review --site 51.48,-0.01
```

**Comet folders** are folders whose names start with a designation —
`C2020 F3 NEOWISE`, `C-2023 A3 Tsuchinshan-ATLAS`, `12P Pons-Brooks` — or contain
"comet". The designation for JPL Horizons comes from the name
(`C2020 F3 NEOWISE` → `C/2020 F3`); override with `--designation "C/2020 F3"`.

**Settings kept with the photos.** A `cometproc.json` in a comet folder applies
to that folder only, so the same tool serves different cameras, lenses and
observers. Any setting works except the gear (see below); typically:

```json
{"ephemeris": {"designation": "C/2023 A3"},
 "site": {"latitude": 51.48, "longitude": -0.01, "timezone": "Europe/London"}}
```

Precedence: defaults < `--config` < the folder's `cometproc.json` < command line.

Your site is usually set once for every tool in AstroProc's **Site** tab (the shared site file,
`astro_site.json` next to `astro_gear.json`); a site in these settings replaces it for cometproc.

**Your gear comes only from the shared gear file.** Pixel size, focal length (reducers and
Barlows included) and whether the image is mirrored come from AstroProc's **Gear** tab
(`_tools\astro_gear.json`), never from cometproc's settings (old `camera.*` and `optics.*`
settings are ignored, with a warning). Choose the setup for a run in AstroProc's Run tab
(`--gear-setup NAME`), or leave it on *Auto*, which matches each night by:

* a folder you assigned a setup to in the Gear tab's *Folders* (this folder or one above it);
* frames with a lens focal length in EXIF: your lens setup for that camera and focal length;
* FITS frames whose header has the telescope's focal length (`FOCALLEN`, written by NINA, ASIAIR,
  SharpCap): the telescope setup whose focal length, with or without its reducer or Barlow, agrees
  (0.25.8);
* frames without one (a telescope on a T-ring): the camera's locked setup ("(locked)" in the Gear tab), or
  its only telescope setup; with several and none locked, the image scale measured in locate
  chooses the nearest (within 35 %; 0.19). Two that fit about equally take the nearest, and
  nothing measured takes the first setup listed in the Gear tab, both said in the log and in
  `gear.json`; the run pauses after locate, listing them, only when none fits.

**Gear check.** The run pauses for you to confirm when the gear and the frames disagree:

* after the inventory, against the light frames' EXIF: a different camera; a lens focal length
  that isn't the setup's; a FITS focal length that fits neither the telescope setup's effective
  focal length nor the telescope's own (or none on a lens setup);
  frames no setup matches; frames that match different setups;
* after locate, against what was measured: the image scale from the plate solve (or from the
  comet's motion and JPL Horizons) more than 10 % from the setup's. The message gives the
  effective focal length the measurement implies (e.g. "about 800 mm": the reducer is missing
  from the setup).

In AstroProc, **Continue** carries on with the setup (`--gear-confirmed`); or start the run again
with another setup. `gear.json` in the night's folder records the setup, the expected and
measured image scale and what disagreed.

**Focal length per frame** (since 0.15). locate measures how much each frame's stars must be
scaled to line up with the reference frame's, and gives each frame's own focal length in
`focal_lengths.csv` beside `track.csv` (frame, time, scale, focal length, stars matched,
alignment; with only a handful of stars the scale is rougher), with a
summary in `gear.json` (`frame_focal`). The reference frame's focal length is the measured one
(the plate solve, or the comet's motion and Horizons) when there is one, else the setup's. A change
of more than 1 % over the night (refocused, a reducer's spacing that slipped, a zoom lens knocked)
is a warning, not a pause: the frames are still lined up, but stars at the edges of the star stack
may be softer. Frames placed from the comet's path or the sky aren't measured. AstroProc shows the
file from the Results tab.

**What it reads.**

* Camera raw files (CR2, CR3, NEF, ARW, DNG, RAF, ORF, RW2 …), as deepskyproc reads them.
* **FITS subs** from astronomy cameras (N.I.N.A., SharpCap, ASIAIR, KStars …):
  colour (Bayer pattern from `BAYERPAT`) or mono, 8/16/32-bit and float.
  `IMAGETYP` sorts lights, darks, flats and bias; `DATE-OBS` is taken as UTC;
  `EXPTIME`, `GAIN`, `XPIXSZ`, `SITELAT`/`SITELONG` are used when present.
* **Video** (`.ser`, `.avi`, `.mp4`, `.mov`, e.g. from a planetary camera or a
  phone): every `video.seconds_per_frame` (default 5 s) of video is averaged
  into one frame, written once as FITS to `_processed\<comet>\_video_frames\`
  and reused. SER needs nothing extra; other formats need OpenCV's video support.
* **JPEG / TIFF / PNG** (phones, cameras without raw) when a folder has no raw
  files: the sRGB curve is undone so the frames stack linearly. Expect less
  than from raw files: these are already processed in the camera.

**Site and clock.** `--site LAT,LON` (west negative) is where you observed, or `--site-name NAME` for a site
saved in AstroProc's Site tab, used for this run over the locked one (if none is set, the camera's GPS in the
EXIF is used when it recorded one);
the camera clock is taken as this computer's time zone (`site.timezone`, e.g.
`"America/New_York"`, or `"UTC-5"`); `site.clock_offset_s` corrects a camera
clock that was off. Horizons needs internet once per night; its answer is cached
in `_processed\_calibration\cometproc\horizons\`.

**Plate solving (optional).** Install [ASTAP](https://www.hnsky.org/astap.htm)
and one of its star databases (D50 suits most comet fields; D80 for fields
under ~0.3°). cometproc finds it in its usual install folder, on PATH, in
`_tools\astap\`, or at `platesolve.astap_path`, and solves the reference
frame. That gives the image scale, north and whether the image is mirrored
directly (no need for the comet to move), checks that the comet is where the
ephemeris puts it (and warns when the tracked object is something else, or
the comet is outside the field), and reports the effective focal length.
Without ASTAP everything works as before, with scale and north from the
comet's motion. `platesolve.enabled`: `"auto"` (default), `true` (warn if
missing), `false`.

**Per-frame sky checks (with ASTAP).** Besides the reference, locate solves
every frame it couldn't align on the stars and a sample of the others
(`platesolve.frames`: `"auto"`, `"all"`, `"off"`; `platesolve.sample_frames`).
With Horizons, each solved frame's tracked object is compared with where the
comet should be at that moment:

* all frames off by the same amount along the comet's path → the camera clock
  is off; the correction is reported (`site.clock_offset_s`) and positions are
  judged after it;
* one frame's object more than `platesolve.max_offset_arcmin` away → it is
  searched again near the right spot, and if there is no coma there the frame
  is left out as "not the comet" (a star framed by mistake, or the comet
  outside the field).

Frames with too few shared stars are aligned through their sky positions, and
a star alignment that disagrees with the plate solve by more than
`platesolve.max_star_sky_px` is replaced by it. `locate.json` → `sky` →
`sky_checks` summarises what happened; `track.csv` shows each frame's method.

**Science outputs** (finish stage; internet once, then cached). With a plate
solve, stars in the star stack are matched to Gaia DR3 (through VizieR) to get
a V zero point for the camera's green channel; the comet is then measured in
apertures of `science.aperture_arcsec` and, with Horizons, `science.aperture_km`
at the comet, giving V magnitudes (`photometry_comet.csv`, a total-magnitude
estimate) and **Afρ** (A'Hearn et al. 1984; a dust production measure that
doesn't depend on the aperture for a steady coma; not corrected for the phase
angle, which is reported). With Horizons, a **dust-tail model** is drawn over
the composite (`tail_model.jpg`): syndynes (grains of one size, `science.betas`,
β = radiation pressure / gravity, released over the past `science.tail_days`)
and synchrones (grains of all sizes released on one day, `science.synchrone_days`).
Comparing them with the real tail shows how big the grains are and when they
left. `science.txt` summarises everything. A DSLR's green channel is close to,
not equal to, Johnson V: expect magnitudes good to about 0.1-0.2 mag. Gaia's answers are
cached in `_processed\_calibration\cometproc\catalog\`. Without a plate solve there is no
photometry ("photometry needs a plate solve"); without Gaia (no internet, or VizieR blocked by
a firewall) there are no magnitudes and no Afρ ("no zero point" in `science.txt`); the other
pictures are made either way.

**Light curve across nights.** Each night is stacked on its own (the comet changes), but its
magnitudes and Afρ can be followed from night to night. `cometproc lightcurve --root DIR` (AstroProc:
*Other* → *Light curve across nights*) takes each night's newest results and writes
`_processed\<comet>\lightcurve_processed-<date-time>_v<version>\`: `lightcurve.png` (total
magnitude against date with the fitted law, Afρ against date, and the reduced magnitude
m - 5 log Δ against the distance from the Sun), `lightcurve.csv` (one row per night: time, r, Δ,
phase angle, every aperture's magnitude, Afρ), `lightcurve.txt` and `.json`. The law fitted is the
usual one for comets, m = H + 5 log Δ + 2.5 n log r: H is the absolute magnitude, n how steeply
the comet brightens towards the Sun (about 4 on average). Both are fitted with 3 or more nights
spread in distance from the Sun (`lightcurve.fit_min_nights`); otherwise n is held at
`lightcurve.n_fixed` (4) and only H is fitted. A `run` that finished nights makes the light curve of
each of their comets by itself once 2 or more nights have magnitudes (`lightcurve.enabled`,
`lightcurve.min_nights`). The Afρ plotted is the one in a `lightcurve.afrho_aperture_km` (10 000 km)
aperture. Nights without magnitudes (no plate solve, no Gaia) are listed with the reason.

**Tail tools** (finish stage). `tail.jpg` is made for the faint tail: the
comet without stars, smoothed more the further from the coma (`tail.max_smooth_px`),
with a logarithmic stretch that keeps the inner coma and lifts the tail well
above the noise (`tail.noise_steps`). `tail_sun_right.jpg` is the same turned so
the direction away from the Sun points right (needs the orientation). The stack
stage also makes comet-aligned stacks over windows of `stack.tail_series_min`
minutes (nights at least twice that long): `tail_series.gif/.mp4` shows the tail
through the night with one stretch, and `tail_changes.gif` each window minus
the night's median, scaled by the local noise: ion-tail knots and kinks, which
move away from the comet at tens of km/s, show as light/dark pairs. The
rotational-gradient view (Larson–Sekanina) is `structure_ls.jpg`.

**Memory.** The number of parallel workers follows the free memory (a
stacking worker needs about 145 bytes per sensor pixel, ~2.8 GB for an
18-megapixel camera); with little memory the sums switch to single precision
(`stack.sum_precision`). `--workers N` overrides it, with a warning if it won't fit.

**Large sensors** (since 0.18). When even one stacking worker wouldn't fit with
the frame whole, the stack is made in **bands of rows** (`stack.bands`, "auto";
a number forces it, 1 = never). Each band warps and sums only its own rows, so a
worker needs about 64 + 81/bands bytes per pixel and the main process the larger
of about 120 (writing the pictures) and 32 + 132/bands (stacking). The result is
exactly the same as stacking the frame whole: OpenCV's Lanczos warp gives the
same pixels for a band (the masks, and the linear and cubic warps, are warped
whole and the rows taken). Each band reads every frame again, so it takes longer.
With 16 GB free a 61-megapixel camera stacks in 3 bands (about 19 GB without);
with 32 GB, 102 megapixels in 2. The log says when bands are used.

| command | what it does |
|---|---|
| `cometproc run --root DIR --review` | all stages, pausing after the inventory and after locate |
| `cometproc run --root DIR --from calibrate --review` | continue after checking the sorting |
| `cometproc run --root DIR --from stack` | continue after checking `track.jpg` |
| `cometproc run --root DIR --from finish` | finish again with other settings (new folder, stacks reused) |
| `cometproc inventory/calibrate/locate/stack/finish --root DIR` | one stage |
| `cometproc init-config my.json` | every setting in an editable file (`--config my.json`) |
| `cometproc lightcurve --root DIR` | the light curve of each comet across its processed nights |
| `cometproc info` | describe the tool as JSON (for the GUI) |

`cometproc list --root DIR` shows every comet folder and night a run would process (and the
newest run folder of each); `--only "C2020 F3 NEOWISE/2020-07-15"` (repeatable; a folder's name
alone for all its nights) processes exactly those. AstroProc's **Choose…** does this with tick
boxes.

Common options: `--target DIR`, `--night YYYY-MM-DD`, `--only ID`, `--out DIR`, `--config
FILE`, `--workers N`, `--json`, `--overwrite`, `--site`, `--site-name NAME`, `--designation`,
`--set SECTION.KEY=VALUE` (e.g. `--set finish.ls_angle_deg=12`).

Results go to the shared output folder, one folder per comet, night and run, stamped with the
processing date/time and the version (the first run too):
`_processed\C2020 F3 NEOWISE\2020-07-15_processed-<date-time>_v<version>\`. Earlier results are
never overwritten: each run makes its own folder (a plain `2020-07-15\` folder holds results from
before 0.12 and counts as the oldest run; `--out DIR` writes its first run to `DIR` as named).

## Planning a night (before you shoot)

The planner (`cometproc plan` up to 0.8) is now its own tool, **astroplan**, in `_tools\astroplan`
next to cometproc. It plans comets the same way (dark hours, altitude, Moon, exposure limits, bright
stars nearby, from JPL Horizons) and also planets, the Moon, asteroids and deep-sky objects, and
ranks your gear setups for each target:

```powershell
cd <your AstroProc folder>\_tools\astroplan
.venv\Scripts\python.exe -m astroplan plan --target "C/2023 A3" --site 51.48,-0.01 --root "D:\Astrophotos"
```

or use AstroProc's Planner tab. `cometproc plan` now only says where it went.

## Review checkpoints

**1. After the inventory**: `contact_sheets\light*.jpg`, `reject.jpg`;
`manifest.csv` (change `cls` to `light`, `reject`, `skip` …);
`calibration_plan.csv`; `comet.csv` (each frame's comet: position, size,
elongation, saturated pixels). Frames whose *stars* trail (but the comet is
fine) stay lights and are used for the comet stack only.

**2. After locate**: `track.jpg` — the reference frame with where the comet sat
against the stars in every frame (green: aligned on stars, orange: from the
comet's path) and the fitted path (yellow). `track.csv` lists each frame's
method, matched stars, path residual, brightness scale and weight.
`locate.json` → `star_systems` shows the runs of frames that share stars.

## How it works

**Inventory.** deepskyproc's frame measurement (EXIF, sky, noise, stars),
plus the comet: up to five bright *extended* objects (stars removed with a
median filter, a difference of Gaussians at coma scale, at several scales) are
measured; the strongest **comet-like** one wins. Comet-like means its halo
reaches well beyond its core and fades slowly: outside the core a coma falls
off about as 1/r (log-log slope about -1), a bright star's glare as r^-2.5 to
r^-3.5 (`inventory.star_slope`, default -2.2). A small, elongated halo must
also be extended across its long axis (since 0.17): a trailed star in a long
exposure can fade like a coma along its trail, but across it is only as wide
as the seeing. A frame whose only bright object
is star-like is set to `reject` with that reason (aiming at a bright star or
planet, or the comet outside the field). The comet's centre is refined on the
central condensation; its radial profile gives the coma radius, the bright
coma and the saturated core. A frame showing the comet is a light, however few
stars it has. Grading within each light group: comet elongated (trailing)
or soft, comet faint (cloud), sky bright; stars trailed → comet stack only.

**Calibrate** is deepskyproc's (bias/dark/flat from the night or the library,
dark optimisation, shared masters in `_calibration\deepskyproc\masters`).

**Locate.**
1. Each calibrated light: comet centre, saturated core, radial profile; stars
   away from the coma and from the vignetted corners (where the flat amplifies
   noise into false stars). Detections that sit at the same place on the
   sensor in many frames (warm pixels, residue) are dropped.
2. Frames are matched to their neighbours in time, **using the comet as a
   guide**: between frames close in time the stars shift almost exactly as the
   comet does on the sensor, so the star patterns are correlated only near
   that shift — a few real stars among noise are enough. Runs of frames that
   share stars become batches; batches that share stars (also across a
   re-centring, and allowing for field rotation of a mount that doesn't track)
   are joined into one star system. Every match must also have more stars
   than two unrelated fields would share by chance anywhere in the search
   (`locate.chance_alpha`, since 0.16): the comet-guided window widens with
   the time between frames, and a dense field searched far shares a few stars
   with any other by chance. A sparse field still joins on 3 stars; a dense
   one needs many more, which a real match of the same field easily has.
3. The comet's system is the one whose bright object moves against its stars.
   A run of frames whose bright object moves much more slowly (a planet or
   star used for aiming/focusing) is left out, with a note.
4. The comet's path (its position against the stars over time) is fitted;
   a frame whose comet lies off it had a wrong star alignment and gets one from
   the path. Frames that share no stars with the comet's system are used for
   the comet stack only (aligned on the comet, rotation from the fit).
5. Brightness: the coma in a ring outside every frame's saturated core (a
   steady source: follows exposure, cloud, haze); weights 1/noise².
6. With Horizons: the image scale and where north is, from the measured
   motion and Horizons' motion (and a warning if the scale is far from what
   the gear setup predicts).

**Stack.** deepskyproc's two-pass streaming stack with a leave-one-out
Student-t clip; saturated pixels of each frame are left out (so short
exposures fill in a saturated comet centre: HDR). Each frame's fixed sensor
pattern is measured with the comet left out and removed. Star stack: the
comet (1.5 × its bright-coma radius) left out of every frame. Comet stack: the
stars found in the star stack mapped back onto each frame and left out, plus
clipping. Both in the reference frame's coordinates, so they fit together.

**Satellite and plane trails** (since 0.23, astrocore 0.45's `trails`, as deepskyproc 0.21's).
Locate searches each calibrated frame for straight streaks while it measures the comet and
the stars; a streak at the same place in several frames (on the sky through the star
alignment, or on the sensor) is a feature, not a trail. A line through the comet's inner
coma is never one: the comet's tail and its own motion run from its nucleus, so they are
left alone (a satellite crossing right there is left to the clip). `locate.json` → `trails`
lists them per frame, `trails.jpg` draws them, and with `stack.trails` = `mask` (the
default) each trail is left out of its frame in both stacks (`report.json` →
`trails_masked_fraction`, `stacks.json` → `trails`), so it can't leak in where the clip
can't remove it (fewer than `stack.min_clip_frames` frames). `report` only reports;
`off` skips the search; `stack.trail_sigma` and `stack.trail_min_length` as deepskyproc's.

**Calibration check** (since 0.21, astrocore 0.43's `calcheck`, as deepskyproc's). After
the inventory, `summary.json`'s `calibration_check` has each group's flat against its
lights: its age (a library flat over 30 days away is a warning), a flat that fits the
vignetting no better than none, and a library flat that fits clearly better. After
stacking, the fixed pattern (measured with the comet left out) holds the dust the flat
missed: dust shadows the flat does not cover and dust the flat carries that the lights
no longer have, named by where they are ("top-left") and ringed in
`stacks\calibration_check_<group>.jpg`, in `stacks.json`'s `calibration_check` and as
warnings. Bright extended objects in the star stack are left out of the search. The
inventory's review pause counts the warnings. The check changes nothing.

**Session health report** (since 0.22, astrocore 0.44's `health`, as deepskyproc's). After the
inventory, and again after locate, `session_health.md` and `.json` beside `manifest.csv` tell
the night as a timeline from the frames' own numbers: cloud or haze (the star count falling
with the sky rising, or the stars dimming), trailing, soft stars, the sky brightening, the
optics cooling, focus drift, gaps, and, from locate's star alignment, drift without
dithering, jumps and meridian flips. Rule-based; it only reports. The comet itself is not
graded here (its own measures are in `comet.csv` and `track.csv`).

**Capture advice** (since 0.24, astrocore 0.46's `advisor`, as deepskyproc's). After locate,
`capture_advice.md` and `.json` beside `manifest.csv` say what to change next time: the sub
length against the read noise (the calibrated frames' noise against the master bias or dark),
dithering with an amount, the sampling from the measured star size, and the longest sub before
the comet's own motion smears its inner coma ("the comet moved 4.0 px in each 2 min sub against
stars of 3.0 px ...: subs of 45 s or less keep it sharp"); the comet's limit also caps the
longer subs the read noise would want. Advice only.

**Optics history** (since 0.25, astrocore 0.47's `history`, as deepskyproc's). After locate, the
night's row (star size in pixels and, with the measured image scale, arcseconds; elongation, star
count, sky, the field's altitude and the Moon from the shared site file) goes into the library's
`_processed\_calibration\optics_history.csv`, shared with deepskyproc, and `optics_history.md` /
`.json` beside `manifest.csv` say whether the setup's stars have drifted against its earlier nights
(once it has 4 nights). AstroProc's Results tab charts it (**Optics history**). Only reports.

**Finish.** Crop around the comet; sky gradient (deepskyproc's iterative
polynomial, with the coma kept out); camera colour matrix and star white
balance; the comet layer cleaned (holes and leftover star traces filled) and
noise-reduced; the star layer = star stack minus its starless copy; composite;
stretches (deepskyproc's natural and HDR); structure images; chart; animation
(star-aligned runs of frames, one common stretch).

## Outputs (per night)

```
_processed\<comet>\<YYYY-MM-DD>_processed-<date-time>_v<version>\
  manifest.csv, comet.csv, calibration_plan.csv, calibration_sets.json, summary.json, contact_sheets\
  session_health.md/.json      what happened during the night, as a timeline (after the inventory; again after locate)
  capture_advice.md/.json      what to change next time: sub length, dithering, sampling, the comet's motion (after locate)
  optics_history.md/.json      this night's row in _processed\_calibration\optics_history.csv, the setup's drift (after locate)
  gear.json                    the gear setup used, expected and measured image scale, what disagreed
  focal_lengths.csv            each frame's focal length, measured (since 0.15)
  calibration\                 masters used, hot-pixel maps (deepskyproc)
  locate.json, track.csv, track.jpg, ephemeris.json
  trails.jpg                   the frames that carried satellite or plane trails, each drawn (when there are some)
  stacks\
    stars\  comet\             stack_float32.tif, stack.fits, preview.jpg, maps.npz, report.json
    star_mask.npz, pattern_*.npy, calibration_check_*.jpg, animation\frames.npz, tail_series\frames.npz,
    stacks.json
  finished\
    composite.jpg/.tif, comet.jpg/.tif, hdr.jpg/.tif, composite_chart.jpg
    structure_ls.jpg/.tif, structure_rho.jpg/.tif, structure_radial.jpg/.tif
    animation.gif, animation.mp4, compare.jpg, tail_model.jpg
    tail.jpg, tail_sun_right.jpg, tail_series.gif/.mp4, tail_changes.gif
    science.txt, science.json, photometry_comet.csv, photometry_stars.csv
    comet_linear_float32.tif, stars_linear_float32.tif, composite_linear_float32.tif
    finish.json

_processed\<comet>\lightcurve_processed-<date-time>_v<version>\    all nights of the comet
  lightcurve.png, lightcurve.csv, lightcurve.txt, lightcurve.json
```

## Tips at the telescope

* Short exposures help twice: the comet trails less against the stars, and
  its bright centre doesn't saturate. A few exposures at 1/4–1/2 of your
  normal one fill in a saturated centre (cometproc does that automatically).
* Take darks and flats the same night.
* Check the comet is in the frame: near a bright star or planet it is easy to
  frame the bright object instead (cometproc rejects such frames as star-like).
* Keep the comet in roughly the same place and re-centre in steps: each run of
  frames between re-centrings is joined to the others through the stars.

## Limitations

* Checked on synthetic nights and on frames of a bright star only: no real comet night has been
  processed yet. Results on real data may need settings tuned; please report what you see.

* Telling a comet from a star uses the shape of its brightness profile. A
  very condensed comet (tiny coma) can look star-like, and a planet with a big
  glare could look comet-like, as can a faint star trailed in a long exposure
  (the clearest of those are caught since 0.17, not all); then set classes by
  hand in `manifest.csv`.
  locate also warns when the object hardly moves against the stars, or (with
  Horizons and a gear setup) moves far slower than the comet should.
* Without ASTAP, north and the image scale come from the comet's measured
  motion and Horizons, so they need the comet to move a few pixels at least, and
  the image is assumed not mirrored unless the gear setup says so (a star diagonal in it).
  With ASTAP, frames are still aligned on their stars first; the sky is used to
  check them and for frames the stars can't align. Sky checks of the comet's
  position need Horizons (internet).
* With very few stars per frame (long focal length, short exposures, hazy sky)
  some frames can't be aligned on the stars; they still go into the comet stack
  (aligned on the comet, rotation from the fit) but not into the star stack.
* Each night is stacked on its own (the comet changes); nights meet only in the light curve.
* The science outputs need internet once per field (JPL Horizons, Gaia through VizieR).

## For the GUI wrapper

Follows the shared astro-pipeline interface: `info`, `init-config`, `run`,
stage commands, `--json` events (`run_start`, `session_start`, `stage_start`,
`progress`, `message`, `stage_done`, `review_needed`, `session_done`,
`run_done`, `error`), exit codes 0/1/2/3/4, a stamped folder for every run.
`list` / `--only` back AstroProc's *Choose…* (`info.choose`); `lightcurve` is an extra command
(*Other*), and after a run it appears as its own session, "<comet> light curve"; a gear check that disagrees
pauses with `review_needed`, and the resume command adds `--gear-confirmed`.
`__main__.py` calls `freeze_support()`.

## Sharing and contributing

* `pyproject.toml`: `pip install -e .` installs the `cometproc` command.
* cometproc is part of the AstroProc suite repository. Its GitHub workflow (at the repository
  root, `.github/workflows/tests.yml`) runs the quick tests of every tool on every push and the
  full suite, cometproc's end-to-end test included, every week and on demand.
* `python -m pytest tests` runs cometproc's tests locally.
* Settings for a particular observer and gear belong in `--config` files or
  `cometproc.json` beside the photos, never in the code.
* MIT licence (the suite's [`LICENSE`](../../LICENSE)).

## Tests

One command runs every tool's tests, each with its own Python: `run_all_tests.bat` in `_tools`
(double-click; `run_all_tests.sh` on macOS/Linux), or `python run_all_tests.py --quick` to skip
the slow end-to-end runs. pytest is needed for the astrocore and cometproc suites
(`--install-pytest` adds it).

`python -m pytest tests` runs everything: unit tests (comet detection, star
matching guided by the comet, the path fit, the ephemeris, orientation from a
plate solve and the per-frame sky checks with a stand-in ASTAP, orbit propagation, the dust-tail model, Gaia photometry and Afρ, the
tail tools (a moving knot shows in the change series)),
regression checks on small crops of real frames of a bright star
(`tests/data/`), the light curve on made-up night results (`tests/test_lightcurve.py`: the
law's H and n recovered), locate's alignment steps on made-up measurements (`tests/test_night.py`: no
images, so each step can be checked on its own), and the end-to-end synthetic night below, as raw
files and as FITS.
The readers (FITS, JPEG, SER), plate-solve maths and memory planning are tested in
astrocore (`python -m pytest ..\astrocore\tests`).

`tests/synthetic_check.py` (Windows, Linux, macOS): a synthetic comet with a saturating
centre and an ion tail moving against a sparse star field, a drifting,
slightly rotating, re-centred mount, a trailed and a cloudy frame, a satellite trail, short
exposures, frames of a bright star (no comet), settings in the folder's
cometproc.json, a calibration library, a stand-in ASTAP (a Python script; on Windows
started through a small `.cmd`) that solves each frame from its true transform and a
stand-in Gaia catalog of the synthetic stars (comet magnitudes within 0.02 mag of the
truth). Checks classes (the bright-star frames
rejected as star-like), star alignment against the
true transforms (median 0.13 px), the comet's speed, the HDR centre brightness
(within 1%), stars removed from the comet stack, the comet left out of the
star stack, the satellite trail found in its frame only (the comet's tail left
alone), masked in both stacks and gone from the star stack, all finished outputs,
review/resume and an archival re-run.
