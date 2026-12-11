# Eclipse processing (eclipseproc)

Eclipse processing turns photos of a solar or lunar eclipse into finished pictures. It finds the
eclipse sessions in your photo library and sorts their frames, then calibrates them. From a total
eclipse it builds a high-dynamic-range (HDR) corona and the diamond rings; from an annular eclipse, the
ring of fire and Baily's beads; from a lunar eclipse, the HDR Moon. Every eclipse also gets a composite
of its phases and two timelapse videos. It is for anyone who photographed an eclipse with a camera on a
lens or a telescope.

How each step works, with its sources and the tests that check it, is in
[How eclipse processing works](HOW-IT-WORKS.md). The words used here are in the
[glossary](../docs/GLOSSARY.md).

## Before you start

- **Install AstroProc** and let it set up its tools ([Install](../docs/INSTALL.md)).
- **Keep the eclipse's frames in one folder,** anywhere in your photo library. A name with "eclipse"
  finds it, and so does the date alone (see [What it finds](#what-it-finds)).
  [Library folders](../docs/LIBRARY.md#eclipses) says where darks, flats and bias frames go.
- **Set your observing site** in AstroProc's **Site** tab, or let the camera's GPS give it (see
  [Your site](#your-site)). Without a site the phase composite still runs, but without the Sun's real
  track or exact contact times.
- **Describe your gear** in AstroProc's **Gear** tab: the camera, the lens or telescope, and any
  reducer, Barlow lens or star diagonal. The pixel size and focal length come only from there [1].

## Quick start

**In AstroProc:** pick **Eclipse processing** on the left, keep **All stages**, and press **Run now**.
With **Pause at the review points** on, the run stops after sorting so that you can check it (see
[Review](#review)); press **Continue**.

**From the command line**, in the `_tools/eclipseproc` folder:

| System | Command |
|---|---|
| Windows | `.venv\Scripts\python.exe -m eclipseproc run --root "D:\Astrophotography"` |
| macOS and Linux | `.venv/bin/python -m eclipseproc run --root /data/astro` |

**When it has worked**, each eclipse has a folder such as
`_processed/Solar Eclipse/2024-04-08_processed-<date and time>_v<version>/`, with `hdr/`, `composite/`
and `timelapse/` inside [2].

## What it finds

- **Solar eclipses:**
  - every folder whose name contains "eclipse", but not "lunar", and holds raw files;
  - any other folder whose frames were taken during a solar eclipse and show the Sun, whatever it is
    called, such as `Sun/2024-04-08` or `Backyard`. Daylight photos and night-sky frames from the same
    day are left alone. `general.solar_by_date` turns this off [3][4].
- **Lunar eclipses:** any folder of short exposures, 8 s or less, taken during a lunar eclipse. A
  deep-sky folder from the same night, with long exposures, is left alone, and so is a Moon folder from
  an ordinary night. `general.lunar_sessions` turns this off [3][5].
- **Subfolders** named like a session's parts (`lights`, `darks`, `flats`, `bias`) belong to it.
- **Other outings in the same folder,** such as the Sun a week later, are set aside as `other`, with a
  note. Calibration frames from other days stay, since flats are often taken the next day [6].

`eclipseproc list --root DIR` shows every eclipse a run would process, and its newest run folder.
`--only "Solar Eclipse/2024-04-08"` (repeatable) picks eclipses by their results folder;
`--only "Lunar Eclipse"` picks every lunar eclipse. In AstroProc, **Choose…** next to the folder does the
same with tick boxes [7].

## Eclipse types

| | Total | Annular | Partial only |
|---|---|---|---|
| Frames sorted into | partial, contact, totality | partial, contact, annular | partial |
| Stage 3 makes | the HDR corona and diamond rings | the ring of fire and Baily's beads | nothing |
| The composite's centre | the corona | the ring of fire | the deepest phase |
| The camera clock is set by | the middle of totality | greatest eclipse | the frames showing the least Sun |

The type comes from `general.eclipse_type` when set, else from the ephemeris at your site, else from the
frames themselves [8]. The tests run the whole tool on a synthetic annular eclipse and a
partial-only one [9].

## Your site

The phase composite needs to know where you were, to draw the Sun's track and find the exact contact
times [10]. In order, the site comes from:

1. a site set in a config file or on the command line, such as
   `--set general.site_lat=51.48 --set general.site_lon=0.0` (latitude north positive, longitude east
   positive; the example is the Royal Observatory, Greenwich);
2. a site you locked in AstroProc's **Site** tab;
3. the saved site nearest the frames' GPS, within 25 km;
4. the camera's GPS itself, when no site is set;
5. the first saved site, with a warning to add the place [11].

When a site is set and the frames' GPS is more than 25 km away, the set site is kept, with a warning
giving the distance. `general.site_from_gps` changes this: `auto` (the default) as described, `prefer`
for the GPS over the set site, `off` to ignore the GPS [11][12]. Each eclipse's `session.json`
records the site used and where it came from.

## Your gear

Each eclipse is matched to a gear setup: a folder assigned to it in the Gear tab, else a lens setup for
the EXIF focal length, else the camera's locked setup, else its only telescope setup. With several and
none locked, the image scale measured from the eclipse chooses, within 35 % [13]. `--gear-setup`
names one for a run.

The run **pauses** when the gear and the frames disagree [14]:

- **After sorting:** another camera, a lens focal length that isn't the setup's, or frames no setup
  matches; and the image scale. The Moon's radius in totality, or the Sun's in the partial phases,
  against its size from the ephemeris gives the scale, and more than 10 % off the setup's pauses.
- **After stage 3, for a lunar eclipse:** the Moon's size in every frame, the same way.
- **After the composite:** mirroring. The composite finds from the eclipse's geometry whether the
  pictures are mirrored, as through a star diagonal. Clearly mirrored on a setup not ticked **Mirrored**
  pauses; clearly not mirrored on one that is ticked only warns [15].

The message says what disagrees and the focal length the measurement implies, such as "about 800 mm".
It ends with the command that carries on anyway, which uses `--gear-confirmed`; AstroProc's **Continue**
runs it. Or fix the setup in the Gear tab and run again.

Each frame's own focal length, from the Sun's or the Moon's size in it, goes in `focal_lengths.csv`. A
change of more than 1 % over the session gives a warning [16].

## Review

With `--review`, or **Pause at the review points** in AstroProc, the run stops after sorting. Look at
`contact_sheets/` in the eclipse's folder. To correct a frame, change its `cls` cell in `manifest.csv`;
`skip` leaves it out. Then press **Continue**, or run the command the pause printed. Hand edits survive
sorting again [17].

## What it makes

Each eclipse's folder, `_processed/Solar Eclipse/<date>_processed-<date and time>_v<version>/`, holds
[2]:

| File | What it is |
|---|---|
| `manifest.csv` | One row per frame: its EXIF, measurements, class and notes. You can edit it. |
| `summary.json` | Counts, the totality window, exposure runs and the image scale |
| `gear.json`, `focal_lengths.csv` | The gear check and each frame's focal length |
| `session_health.md`, `capture_advice.md` | Cloud and gaps during the session; exposure advice for next time |
| `contact_sheets/` | Thumbnails of every frame, by class |
| `hdr/corona_natural_black-moon.jpg` and `_earthshine.jpg` | The corona as the eye saw it, with a black Moon or the Moon lit by earthshine |
| `hdr/corona_enhanced_*.jpg` | The corona's fine structure brought out |
| `hdr/corona_linear_float32.tif` | The linear HDR data, for Siril or PixInsight |
| `hdr/contacts/` | The diamond rings and Baily's beads |
| `ring/ring_natural.jpg`, `ring_enhanced.jpg`, `beads_C2.jpg`, `beads_C3.jpg` | An annular eclipse's ring of fire and beads |
| `composite/phases_sky.jpg` | The phases along the Sun's real track across your sky |
| `composite/phases_arc.jpg` | The phases on an arc around the centre |
| `timelapse/*_stepping.mp4` and `.gif` | Photographs only, the gaps between bursts cut out |
| `timelapse/*_smooth.mp4` and `.gif` | An even clock, with frames rendered where no photograph is near |

A lunar eclipse's folder, under `_processed/Lunar Eclipse/`, has `lunar/` in place of `hdr/`:
`moon_totality_natural.jpg`, `moon_totality_enhanced.jpg`, `moon_partial_*`, and every merged moment in
`moments/` [2].

**Every run writes a new folder,** stamped with its date, time and version, and earlier results are
never overwritten [18]. A run from a later stage (`--from hdr`) reuses the earlier stages'
sorting and calibration masters, and records which folder they came from. `--overwrite` writes into the
newest folder instead. Calibrated frames are never written to disk; the masters, about 1 GB, are all
that is kept.

## Choosing how the pictures look

These settings change only the stage that makes the picture, so rerun from that stage, such as
`--from hdr`. On the command line use `--set`, as in `--set hdr.natural_gamma=0.9`; in AstroProc they are
in the **Settings** tab [19]:

| To change | Setting |
|---|---|
| How far out the natural corona keeps its inner structure | `hdr.natural_compression_radius` (in lunar radii) and `hdr.natural_radial_compression` |
| The enhanced corona's strength and colour | `hdr.enhanced_strength`, `hdr.enhanced_saturation` |
| Where the corona fades out at the edge of the data | `hdr.fade_snr`, `hdr.fade_edge` |
| Which pictures, and which Moon | `hdr.looks`, `hdr.moon` |
| How the phases are laid out and turned | `composite.layouts`, `composite.orientation` (`zenith`, `north` or `camera`) |
| A lunar eclipse's phases: each toned on its own, or on one scale | `composite.lunar_brightness` (`each` or `true`) |
| How dark the umbra is beside the sunlit Moon | `lunar.shadow_level` |
| Which videos, and their size | `timelapse.versions`, `timelapse.width`, `timelapse.height`, `timelapse.fps` |

`--resolution half` makes the HDR stage faster and lighter, at half the resolution.

For local times in a lunar eclipse's labels, with daylight saving, set `general.timezone` to a name
such as `America/New_York`; without it the camera's own zone is used.

## Other commands

- **`list`** shows every eclipse a run would process.
- **`inventory`**, **`calibrate`**, **`hdr`**, **`composite`** and **`timelapse`** run one stage.
- **`init-config FILE`** writes every setting to a file you can edit and pass with `--config FILE`.
- **`info`** describes the tool as JSON, for AstroProc.

## Options

The options of `run`, written from the tool's own help:

<!-- options run: start -->
| Option | What it does |
|---|---|
| `--root DIR` | Photo library (eclipse folders are found automatically) or one eclipse folder |
| `--session DIR` | Process only this eclipse folder (repeatable) |
| `--only ID` | Process exactly this eclipse, e.g. "Solar Eclipse/2024-04-08", or every one of a kind ("Lunar Eclipse") (repeatable; see the list command) |
| `--out DIR` | Results folder for a single session (default <library>/_processed/<object>/<date>) |
| `--config FILE` | JSON settings file |
| `--workers N` | Parallel processes |
| `--json` | JSON-lines events on stdout |
| `--overwrite` | Write into the newest existing output folder instead of creating a new one |
| `--set SECTION.KEY=VALUE` | Change one setting, e.g. --set hdr.save_run_maps=true; the value is JSON, else text (repeatable) |
| `--gear-setup SETUP` | The gear setup from the shared gear file (AstroProc's Gear tab); auto = the one matched for each session (folder, lens focal length, the camera's locked setup) |
| `--gear-confirmed` | Carry on when the frames' EXIF or the measured image scale disagree with the gear setup |
| `--site-name NAME` | Use this saved site (a name from AstroProc's Site tab) for this run, over the locked one |
| `--review` | Pause after the inventory for review |
| `--from {inventory,calibrate,hdr,composite,timelapse}` | First stage to run (e.g. resume after a review) |
<!-- options run: end -->

## Settings

Every setting, written from the tool's own `info`. Change one for a single run with
`--set SECTION.KEY=VALUE`, or keep a set in a file made by `init-config`:

<!-- settings: start -->
**`general`**

| Setting | Default | What it does |
|---|---|---|
| `general.workers` | `0` | Parallel processes for the whole run; 0 = CPU count - 1. |
| `general.eclipse_type` | `"auto"` | Auto: from the observing site if set, else from the frames (corona or ring of fire). Or force total, annular or partial (outside the central path). Choices: `"auto"`, `"total"`, `"annular"`, `"partial"`. |
| `general.review_after_inventory` | `false` | Pause after sorting the frames so you can check contact sheets and manifest.csv. |
| `general.output_dirname` | `"_processed"` | Shared results folder in the photo library. |
| `general.object_name` | `"Solar Eclipse"` | Results go to <library>\_processed\<this name>\<date>. |
| `general.session_match` | `["eclipse"]` | Folders whose name contains any of these words are eclipse sessions. |
| `general.session_exclude` | `["lunar"]` | ...unless their name contains any of these words. |
| `general.lunar_sessions` | `true` | Also process folders (any name) whose raw frames were taken during a lunar eclipse (checked against the ephemeris). |
| `general.solar_by_date` | `true` | Also process folders (any name) whose raw frames were taken during a solar eclipse (seen anywhere on Earth, from the ephemeris) and show the Sun; a folder whose path says sun, solar or eclipse needs only the dates. |
| `general.lunar_object_name` | `"Lunar Eclipse"` | Lunar eclipse results go to <library>\_processed\<this name>\<date>. |
| `general.min_session_files` | `10` | A session needs at least this many raw files. |
| `general.site_lat` | `null` | Observing site latitude, degrees north. Needed for the Sun's sky track, contact times and zenith-up pictures. |
| `general.site_lon` | `null` | Observing site longitude, degrees east (west is negative). |
| `general.site_height_m` | `0.0` | Observing site height above sea level, metres. |
| `general.site_from_gps` | `"auto"` | Where the frames' own GPS (phones, cameras with GPS) is used: auto = when no site is set, and a warning when it is more than 25 km from the site that is set; prefer = the GPS wins over the settings' site; off = never. Choices: `"auto"`, `"prefer"`, `"off"`. |
| `general.site_name` | `""` | Use this saved site (a name from AstroProc's Site tab) for the run, over the locked site and the GPS matching; empty = automatic (the locked site, else the saved site nearest the frames' GPS, else the first). |
| `general.timezone` | `null` | Time zone of the site (IANA name, e.g. America/New_York) for the time labels, daylight saving included; empty = the camera clock's zone. |

**`inventory`**

| Setting | Default | What it does |
|---|---|---|
| `inventory.folder_hints` | `true` | Trust 'bias', 'dark' and 'flat' in folder names when sorting frames. |
| `inventory.bias_max_exposure` | `0.0005` | Dark-looking frames this short (seconds) count as bias frames. |
| `inventory.max_run_gap` | `5.0` | Seconds between frames of one exposure run (bracket); a longer gap starts a new run. |
| `inventory.contact_pad` | `10.0` | Seconds inside each end of totality still treated as contact (diamond ring, beads). |
| `inventory.contact_margin` | `20.0` | Seconds outside each end of totality treated as contact. |
| `inventory.contact_sheets` | `true` | Make contact sheets (thumbnail pages) of each class of frame for the review. |

**`calibrate`**

| Setting | Default | What it does |
|---|---|---|
| `calibrate.clip_sigma` | `3.0` | Outlier rejection (sigma) when combining calibration frames. |
| `calibrate.max_frames` | `64` | Use at most this many frames per master (evenly spaced). |
| `calibrate.dark_exposure_tolerance` | `0.15` | A dark matches a light frame within this fraction of its exposure (0.15 = +/-15%). |
| `calibrate.flat_min_level` | `0.1` | Flat below this fraction of its peak counts as outside the image circle. |
| `calibrate.flat_iso_match` | `false` | On: use flats with the light frame's ISO. Off: the most uniform flat for all. |
| `calibrate.workers` | `0` | Parallel processes for calibration; 0 = min(4, CPU count - 1). Each holds about 1 GB. |

**`hdr`**

| Setting | Default | What it does |
|---|---|---|
| `hdr.resolution` | `"full"` | Full: demosaiced, full detail. half: 2x2 superpixels, faster and less memory. Choices: `"full"`, `"half"`. |
| `hdr.looks` | `["natural", "enhanced"]` | Corona pictures to make: natural (as seen) and/or enhanced (fine structure brought out). Choices: `["natural", "enhanced"]`, `["natural"]`, `["enhanced"]`. |
| `hdr.moon` | `["black", "earthshine"]` | Moon in the corona pictures: black, and/or showing earthshine detail. Choices: `["black", "earthshine"]`, `["black"]`, `["earthshine"]`. |
| `hdr.outputs` | `{"tiff16": true, "jpeg": true, "float32": true}` | File types: 16-bit TIFF, JPEG and 32-bit float TIFF (linear data). |
| `hdr.contacts` | `true` | Also make diamond-ring and Baily's-beads pictures from the contact frames. |
| `hdr.crop` | `"auto"` | Auto: crop to the area with data. none: keep the full frame. Choices: `"auto"`, `"none"`. |
| `hdr.min_cc` | `0.5` | Frames aligning worse than this correlation (0-1) are left out. |
| `hdr.moon_tol_px` | `1.5` | Frames whose Moon disagrees with the Moon's track by more than this (pixels) are left out. |
| `hdr.moon_margin_px` | `4` | Extra pixels excluded around the Moon's edge when stacking. |
| `hdr.min_flat` | `0.35` | Ignore pixels where the flat is below this (the fringe of the image circle). |
| `hdr.saturation_taper` | `[0.5, 0.85]` | Raw levels [from, to] over which a pixel's weight falls from 1 to 0 as it nears saturation. |
| `hdr.edge_feather_px` | `96` | Weights ramp up over this many pixels from any edge of a frame's coverage (hides seams). |
| `hdr.linearity_check` | `true` | Find where each exposure run's response bends and hand over to shorter exposures below that. |
| `hdr.gain_match_scale` | `0.08` | Smoothing (lunar radii) of the brightness matching between exposure runs; 0 = off. |
| `hdr.natural_radial_compression` | `0.3` | Natural look: 0 = pure tone curve; higher evens out the corona's steep radial falloff. |
| `hdr.natural_compression_radius` | `2.2` | Natural look: the radial compression stops here (lunar radii), so the sky stays dark. |
| `hdr.fade_snr` | `[6.0, 25.0]` | Pictures fade to black as the signal-to-noise ratio falls from the 2nd value to the 1st. |
| `hdr.fade_edge` | `0.04` | ...and over this distance (lunar radii) from the edge of the data. |
| `hdr.clip_sigma` | `2.5` | Outlier rejection (sigma) within each exposure run (satellites, hot pixels). |
| `hdr.alpha_adu_per_e_iso100` | `0.42` | Sensor gain at ISO 100 (ADU per electron), for noise weighting. |
| `hdr.natural_softness` | `1.0` | Natural look: above 1 brighter outer corona, below 1 more contrast. |
| `hdr.natural_gamma` | `1.0` | Natural look: gamma on the final tones (above 1 darker midtones, below 1 brighter). |
| `hdr.natural_saturation` | `1.0` | Natural look: colour saturation (0 = grey). |
| `hdr.enhanced_strength` | `1.0` | Enhanced look: how strongly fine structure is brought out. |
| `hdr.enhanced_scales` | `[2, 6, 18]` | Enhanced look: structure sizes (pixels) brought out. |
| `hdr.enhanced_saturation` | `0.5` | Enhanced look: colour saturation (0 = grey). |
| `hdr.earthshine_runs` | `3` | The longest exposure runs used for the earthshine Moon. |
| `hdr.earthshine_levels` | `[0.02, 0.22]` | Earthshine Moon: picture brightness (0-1) of its darkest and brightest parts. |
| `hdr.jpeg_quality` | `95` | JPEG quality (1-100). |
| `hdr.keep_work` | `false` | Keep the per-run stacks in hdr\_work (large; for diagnosis). |
| `hdr.save_run_maps` | `false` | Save small per-run maps (brightness, coverage, level, gain) for diagnosis. |
| `hdr.workers` | `0` | Parallel processes for the HDR stage; 0 = min(2, CPU count - 1). Each holds about 1.5 GB at full resolution. |

**`ring`**

| Setting | Default | What it does |
|---|---|---|
| `ring.max_frames` | `12` | Annular eclipse: the sharpest this many frames are stacked into the ring of fire. |
| `ring.max_motion_px` | `1.0` | ...all taken while the Moon moves at most this far across the Sun (full-resolution pixels), so its edge stays sharp. |
| `ring.bead_frames` | `6` | Frames shown around each internal contact (Baily's beads) in beads_C2/beads_C3. |
| `ring.enhanced_strength` | `1.0` | Ring_enhanced: how strongly sunspots and faculae are brought out (limb darkening is divided out). |
| `ring.colour` | `null` | Colour of the Sun in the ring pictures; empty = the composite's colour. Choices: `null`, `"orange"`, `"yellow"`, `"white"`. |

**`lunar`**

| Setting | Default | What it does |
|---|---|---|
| `lunar.bracket_gap_s` | `30.0` | Lunar eclipse: frames taken closer together than this (seconds) are one moment, merged into one HDR picture. |
| `lunar.max_bracket_s` | `120.0` | ...and one moment spans at most this many seconds (the shadow moves). |
| `lunar.shadow_level` | `0.18` | Display brightness of the deepest shadow, with the sunlit part at 1: higher shows more of the umbra, lower keeps the contrast. |
| `lunar.saturation` | `1.25` | Natural look: colour saturation (1 = as merged, white-balanced on the sunlit Moon). |
| `lunar.enhanced_saturation` | `1.6` | Enhanced look: colour saturation, to bring out the umbra's red. |
| `lunar.enhanced_detail` | `0.6` | Enhanced look: how strongly fine detail (craters, maria) is brought out. |
| `lunar.partial_coverage` | `0.7` | The partial-phase picture is the moment with the umbra over about this fraction of the Moon. |

**`composite`**

| Setting | Default | What it does |
|---|---|---|
| `composite.phases` | `10` | Number of partial phases in the composites (half before totality, half after). |
| `composite.layouts` | `["sky", "arc"]` | Sky: suns along the Sun's track across the sky. arc: suns in an arc around totality. Choices: `["sky", "arc"]`, `["sky"]`, `["arc"]`. |
| `composite.orientation` | `"zenith"` | Zenith: as seen, zenith up. north: celestial north up. camera: as the camera was turned. Choices: `"zenith"`, `"north"`, `"camera"`. |
| `composite.lunar_brightness` | `"each"` | Lunar eclipse: each phase shown as its own HDR picture (each), or all on one brightness scale so the Moon darkens as it did (true). Choices: `"each"`, `"true"`. |
| `composite.centre` | `"auto"` | Auto: the HDR corona (total eclipse), the ring of fire (annular), the greatest-eclipse phase (partial only) or mid-totality (lunar) in the centre. none: leave it out. Choices: `"auto"`, `"none"`. |
| `composite.colour` | `"orange"` | Colour of the Sun's disc in the partial phases. Choices: `"orange"`, `"yellow"`, `"white"`. |
| `composite.disk_radius_px` | `200` | The Sun's radius in the composites, pixels. |
| `composite.spacing` | `1.25` | Sky layout: distance between neighbouring suns, in Sun diameters. |
| `composite.corona_clearance` | `2.4` | Free space kept for the corona, in Sun radii from its centre. |
| `composite.arc_radius` | `4.3` | Arc layout: distance of the suns from the centre, in Sun radii. |
| `composite.labels` | `true` | Print the local time under each sun. |
| `composite.stack_window_s` | `30` | Frames within this many seconds of each chosen time are stacked. |
| `composite.max_frames` | `10` | ...at most this many (both x2.5 where frames are faint). |
| `composite.sample_points` | `[0.12, 0.9]` | First and last phase as a fraction of the way from first contact to totality (and back). |
| `composite.camera_utc_offset_hours` | `null` | Camera clock's UTC offset; only needed when there are no totality frames to set the clock. |
| `composite.jpeg_quality` | `95` | JPEG quality (1-100). |
| `composite.workers` | `0` | Parallel processes for the composite stage; 0 = min(4, CPU count - 1). |

**`timelapse`**

| Setting | Default | What it does |
|---|---|---|
| `timelapse.versions` | `["stepping", "smooth"]` | Stepping: photographs only, gaps between bursts cut out. smooth: even clock, gaps rendered (and marked). Choices: `["stepping", "smooth"]`, `["stepping"]`, `["smooth"]`. |
| `timelapse.width` | `1920` | Video width, pixels. |
| `timelapse.height` | `1080` | Video height, pixels. |
| `timelapse.fps` | `24` | Video frames per second. |
| `timelapse.partial_seconds` | `24` | Smooth version: video seconds for the partial phases (both sides together). |
| `timelapse.totality_seconds` | `12` | Video seconds from shortly before second contact to shortly after third (totality, or the ring of fire). |
| `timelapse.totality_pad_s` | `20` | Totality section starts and ends this many seconds of eclipse outside totality. |
| `timelapse.step_hold_frames` | `3` | Stepping version: video frames each short stack is shown. |
| `timelapse.step_dissolve_frames` | `3` | Stepping version: video frames dissolving into the next stack (0 = hard cut). |
| `timelapse.frames_per_step` | `6` | Photographs stacked into each short stack (less noise, less detail in motion). |
| `timelapse.centre_stack_s` | `4.0` | Annular eclipse: ring-of-fire and contact frames taken within this many seconds are stacked together (the ring changes quickly near the contacts). |
| `timelapse.lunar_dissolve` | `0.25` | Lunar eclipse, smooth version: each photo is held and dissolves into the next over this fraction of the time between them (1 = a continuous cross-fade). |
| `timelapse.max_steps_per_burst` | `4` | A burst of partial-phase frames gives at most this many stacks. |
| `timelapse.burst_gap_s` | `30` | Frames further apart than this many seconds start a new burst. |
| `timelapse.sun_radius` | `0.18` | The Sun's radius as a fraction of the video's height. |
| `timelapse.corona_fade` | `"auto"` | Auto: the corona fades out in a circle where it stops being complete all around. Or [from, to] in Sun radii, e.g. [2.3, 2.9]. |
| `timelapse.orientation` | `"zenith-fixed"` | Zenith-fixed: zenith up at mid-eclipse, held (sunspots don't turn). zenith: turning with the sky. north: celestial north up. camera: as shot. Choices: `"zenith-fixed"`, `"zenith"`, `"north"`, `"camera"`. |
| `timelapse.colour` | `null` | Colour of the Sun's disc in the partial phases; empty = the composite's colour. Choices: `null`, `"orange"`, `"yellow"`, `"white"`. |
| `timelapse.overlay` | `"time+phase"` | Text on the video: local time and phase, time only, or none. Choices: `"time+phase"`, `"time"`, `"none"`. |
| `timelapse.mp4` | `true` | Write MP4 (H.264) videos. |
| `timelapse.gif` | `true` | Write animated GIFs. |
| `timelapse.gif_width` | `640` | GIF width, pixels. |
| `timelapse.gif_fps` | `12` | GIF frames per second. |
| `timelapse.frame_images` | `false` | Also save every video frame as PNG (many files). |
| `timelapse.workers` | `0` | Parallel processes for the timelapse stage; 0 = min(4, CPU count - 1). |
<!-- settings: end -->

## Limits

- **The camera clock** is found from the eclipse itself, but a lunar eclipse's is checked only to within
  a minute, against a solar eclipse's few seconds [20][21].
- **Mirroring** on a central total or annular eclipse can't be told from the photographs: the gear
  setup's **Mirrored** box decides [15].

## References

1. Code: [`eclipseproc/gearcheck.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/eclipseproc/gearcheck.py). Test: [`eclipseproc/tests/gear_check.py, old camera settings ignored`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/tests/gear_check.py#L184).
2. Code: [`eclipseproc/cli.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/eclipseproc/cli.py#L1-L31). Test: [`eclipseproc/tests/calibration_check.py, the run folder`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/tests/calibration_check.py#L228).
3. Code: [`eclipseproc/sessions.py, find_sessions`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/eclipseproc/sessions.py#L79), [`solar_session`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/eclipseproc/sessions.py#L242) and [`lunar_session`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/eclipseproc/sessions.py#L119).
4. Test: [`eclipseproc/tests/solar_date_check.py, sessions found by date`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/tests/solar_date_check.py#L172-L173).
5. Test: [`eclipseproc/tests/lunar_check.py, one lunar session among other nights`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/tests/lunar_check.py#L95).
6. Code: [`eclipseproc/inventory.py, set_aside_other_days`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/eclipseproc/inventory.py#L182). Test: [`eclipseproc/tests/mixed_dates_check.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/tests/mixed_dates_check.py).
7. Code: [`eclipseproc/cli.py, list and --only`]({{_tools/eclipseproc/eclipseproc/cli.py|"choose": \{"command": "list"}}).
8. Code: [`eclipseproc/inventory.py, eclipse_type`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/eclipseproc/inventory.py#L239).
9. Test: [`eclipseproc/tests/annular_check.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/tests/annular_check.py).
10. Code: [`eclipseproc/composite.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/eclipseproc/composite.py#L1-L23).
11. Code: [`eclipseproc/site.py, session_site`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/eclipseproc/site.py#L84).
12. Test: [`eclipseproc/tests/site_gps_check.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/tests/site_gps_check.py) and [`site_saved_check.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/tests/site_saved_check.py).
13. Code: [`eclipseproc/gearcheck.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/eclipseproc/gearcheck.py) and [`astrocore/gearframes.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/gearframes.py).
14. Test: [`eclipseproc/tests/gear_check.py, a pause after sorting`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/tests/gear_check.py#L131-L145).
15. Test: [`eclipseproc/tests/mirror_check.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/tests/mirror_check.py).
16. Test: [`eclipseproc/tests/frame_focal_check.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/tests/frame_focal_check.py).
17. Code: [`eclipseproc/inventory.py, load_overrides`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/eclipseproc/inventory.py#L349). Test: [`eclipseproc/tests/synthetic_check.py, a hand override`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/tests/synthetic_check.py#L191).
18. Test: [`eclipseproc/tests/calibration_check.py, a re-run in a new folder`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/tests/calibration_check.py#L249).
19. Code: [`eclipseproc/config.py, the settings' help`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/eclipseproc/config.py#L179).
20. Test: [`eclipseproc/tests/lunar_check.py, the clock`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/tests/lunar_check.py#L142).
21. Test: [`eclipseproc/tests/composite_check.py, the clock`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/tests/composite_check.py#L170).
