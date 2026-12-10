# eclipseproc — solar and lunar eclipse processing

Point it at your photo library and it finds eclipse sessions, then sorts,
calibrates and builds the HDR corona (natural and structure-enhanced, with a
black or earthshine Moon) and the diamond-ring images. Your original files are
only ever read.

Works for total, annular and partial-only solar eclipses (see "Eclipse types")
and for lunar eclipses (see "Lunar eclipses").

Stages: **inventory** (sort and triage) → **calibrate** (master
bias/dark/flat) → **hdr** (corona; for an annular eclipse the ring of fire and
Baily's beads; for a lunar eclipse the HDR Moon) → **composite** (partial
phases) → **timelapse** (videos).

## Setup (Windows, once)

eclipseproc needs **astrocore 1.0 or later** next to it in `_tools` (it reads the shared gear
file through it); nothing to install for that.

Use Python 3.13, 64-bit (3.10–3.12 still work). After updating
to a new version, run the `pip install` line again, since new stages can add packages.

```powershell
cd D:\AstroProc\_tools\eclipseproc
py -3.13 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Run

In AstroProc, pick eclipseproc, the library folder and Run. From PowerShell:

```powershell
.venv\Scripts\python.exe -m eclipseproc run --root "D:\Astrophotography"
```

`--root` can be the whole library, like planetproc. It finds the eclipse sessions in it:

- every folder whose name contains "eclipse" (but not "lunar") and holds raw files: a solar
  eclipse session;
- any other folder whose frames were **taken during a solar eclipse** and show the Sun (a bright
  disc, ring or crescent on a dark sky), whatever it's called, for example `Sun\2024-04-08` or
  `Backyard`. The ephemeris knows every solar eclipse; the frames only need to be within 17 hours of
  one, since the camera's time zone isn't known yet. A folder whose path says sun, solar or eclipse
  needs only the dates. Daylight photos and night-sky frames from the same day are left alone.
  `general.solar_by_date` turns this off;
- lunar eclipse sessions, found by the frames' dates the same way (see "Lunar eclipses").

A folder found by its frames' dates may keep them in subfolders named like a session's parts
(`lights`, `darks`, `flats`, `bias` ...), which then belong to it. You can also point it at a
single eclipse folder, or add
`--session "D:\Astrophotography\Total Eclipse 2024-04-08"` to pick one. `eclipseproc list --root DIR` shows
every eclipse a run would process (and its newest run folder); `--only "Solar Eclipse/2024-04-08"`
(repeatable; `"Lunar Eclipse"` for all of a kind) picks them by the name of their results
folder. AstroProc's **Choose…** does this with tick boxes.

Results go into the library's shared output folder, sorted by object and date
(the date comes from the frames' EXIF):

```
D:\Astrophotography\_processed\
  Jupiter\2025-01-10\<capture>_processed-...\      (planetproc)
  Solar Eclipse\2024-04-08_processed-...\           (eclipseproc)
```

Two eclipse folders from the same date get `<date> - <folder name>`.

**Every run gets its own folder, and earlier results are never overwritten.**
Each run writes a new folder stamped with the processing date/time and the
tool version, the first run too:

```
_processed\Solar Eclipse\
  2024-04-08_processed-20261023-1415_v0.8.0\    a run
  2024-04-08_processed-20261112-2130_v0.15.2\   a later run
  2024-04-08\                                   results from before 0.15.2 (the oldest run)
```

`--out DIR` writes its first run to `DIR` as named.

A re-run that starts at a later stage (`--from hdr`) takes the earlier stages
from the newest folder: `manifest.csv` and `summary.json` are copied (so hand
edits carry over), and the calibration masters are used where they are,
recorded in `session.json` rather than copied (about 1 GB). Resuming after
`--review` continues in the same folder, since nothing is overwritten. Add
`--overwrite` to write into the newest folder instead.

| command | what it does |
|---|---|
| `eclipseproc run --root DIR` | all stages, every eclipse session found under DIR |
| `eclipseproc run --root DIR --review` | pause after sorting so you can check it |
| `eclipseproc run --root DIR --from calibrate` | resume from a stage |
| `eclipseproc run --root DIR --from hdr` | redo only the corona, in a new folder, using the existing sorting and masters |
| `eclipseproc run --root DIR --only "Solar Eclipse/2024-04-08"` | only the eclipses named (repeatable) |
| `eclipseproc list --root DIR` | every eclipse a run would process, and its newest run folder |
| `eclipseproc inventory --root DIR` | stage 1 only |
| `eclipseproc calibrate --root DIR` | stage 2 only (needs stage 1) |
| `eclipseproc hdr --root DIR` | stage 3 only (needs stages 1-2); `--resolution half` is faster and uses less memory |
| `eclipseproc composite --root DIR` | stage 4 only (needs stages 1-3) |
| `eclipseproc timelapse --root DIR` | stage 5 only (needs stages 1-4) |
| `eclipseproc init-config my.json` | write every setting to an editable file; use with `--config my.json` |
| `eclipseproc info` | describe the tool as JSON (for a GUI) |

Common options: `--session DIR`, `--only ID`, `--out DIR` (single session only), `--config FILE`,
`--workers N`, `--json`, `--overwrite`, `--gear-setup SETUP` / `--gear-confirmed` (see "Your gear"),
`--site-name NAME` (a site saved in AstroProc's Site tab, used for this run over the locked one), and `--set SECTION.KEY=VALUE` to change
any one setting without a config file (e.g. `--set hdr.looks=["natural"]`). Folder rules (`object_name`, `session_match`,
`session_exclude`) are in the `general` section of a config file.
Inventory only: `--no-folder-hints`, `--no-sheets`.

### Your observing site

The phase composite needs to know where you were, to compute the Sun's
track and the exact contact times. Set it once for every tool in AstroProc's
**Site** tab (the shared site file, `astro_site.json`), or for eclipseproc
only in a config file (`general` section) or on the command line, which
replace the shared site:

```powershell
--set general.site_lat=51.48 --set general.site_lon=0.0
```

(latitude north positive, longitude east positive; the example is the
Royal Observatory, Greenwich). Without it the composite still runs, with the arc layout
and the crescents as the camera saw them.

`eclipseproc_settings.json` in the tool folder holds that site:
`--config eclipseproc_settings.json` uses it, and AstroProc offers it as a
settings profile.

**Several sites.** The shared site file can hold several named sites (AstroProc's **Site** tab: *Add
site*). When the frames have GPS, the nearest saved site within 25 km is used, by name, with its own
height and time zone. A site you *lock* in the Site tab is always used (GPS matching is skipped, and
a warning says so if the frames are elsewhere); with no saved site near, the first in the list is
used, with a warning to add the place. A site in a config file or on the command line wins over all
of this.

**From the camera's GPS.** A phone or a camera with GPS records where each photo was taken.
When no site is set, eclipseproc takes it from there (the median of a sample of the session's
frames) and says so. When a site *is* set and the frames' GPS is more than 25 km from it (a trip
to the eclipse, with your home site in the settings), it keeps the settings' site and warns,
giving the distance. `general.site_from_gps`:

| value | what happens |
|---|---|
| `auto` (default) | the GPS fills in a site that isn't set; a warning when the two disagree |
| `prefer` | the GPS wins over the settings' site |
| `off` | the GPS is never used |

Each session's `session.json` records the site used (`"site"`: latitude, longitude, height,
and where it came from: `settings` or `EXIF GPS`).

### Your gear

The camera's pixel size and the focal length come **only from the shared gear file**
(`_tools\astro_gear.json`, edited in AstroProc's **Gear** tab); eclipseproc has no settings of
its own for them (an older settings file's `camera.pixel_um` is ignored, with a warning).
Each session's setup is matched automatically (a folder assigned to a setup in the Gear tab,
else a lens setup for the EXIF focal length, else the camera's locked setup), or named for the
run with `--gear-setup "Refractor 400 mm / Canon EOS 90D"` (AstroProc's Run tab: *Gear setup*).
A camera on a telescope records no lens focal length, so its frames match a telescope setup only
through a folder assigned to it, the camera's locked setup, or the camera's only telescope setup.
With several and none locked (0.17), the image scale measured from the eclipse chooses the
nearest (within 35 %): after the inventory for a solar eclipse, after stage 3 for a lunar one.
Two that fit about equally take the nearest, and no measurement takes the first setup listed in the
Gear tab, both said in the log and in `gear.json` (`scale_pick`); none that fits pauses there
and lists the setups with their scales. A locked setup or a folder settles it for good and is never
overruled by the scale: a mismatch with it pauses.

**Gear check.** The setup is compared with the frames, and the run pauses (exit 3, like a review)
when they disagree:
- EXIF: another camera model; a lens focal length that isn't the setup's (5 %, or outside a
  zoom's range); a lens on a telescope setup or none on a lens setup; frames no setup matches,
  or matching different setups;
- the image scale measured from the eclipse itself, more than 10 % from the setup's. The Moon's
  and the Sun's apparent sizes come from the ephemeris, so their radius in pixels gives the
  scale: the Moon during totality or annularity (else the Sun, fitted in partial phases),
  checked right after the inventory; for a lunar eclipse the Moon in every frame, checked after
  stage 3 (each Moon size separately, if you changed lens or telescope during the night);
- mirroring (a star diagonal), checked after stage 4: the composite finds whether the pictures
  are mirrored from the eclipse's own geometry (see "How the phase composite is made"). Clearly
  mirrored on a setup not ticked **Mirrored** pauses; clearly not mirrored on one that is ticked
  only warns, since you ticked it on purpose. Continuing then runs the timelapse.

The message says what disagrees, the effective focal length the measurement implies (for
example "about 895 mm: a reducer or Barlow missing from the setup, a different reducer factor,
or the wrong setup?"), and ends with the command that carries on anyway (`--from <next stage>`,
the `--gear-setup` used, `--gear-confirmed`; AstroProc's Continue button). Sessions that already
finished are skipped when continuing. Or fix the setup in the Gear tab and run again: a run that
starts at a later stage checks the gear file as it is then (what you confirmed before stays
confirmed). The check is recorded in each session's `gear.json` (and `session.json`).

**Focal length per frame.** Each frame's own image scale, so a refocus or spacing that slipped
partway through shows: the Sun's radius in each partial-phase frame (found while the inventory
reads it) or the Moon's in each lunar-eclipse frame (after the composite, which finds the camera
clock, so the Moon's size from your site at that moment counts: it grows by up to 1.7 % as the
Moon climbs), against its apparent size from the ephemeris. The limb is where the brightness is
half-way between the disc just inside it and the sky just outside, in each direction, which
doesn't depend on the exposure or the haze. A frame counts when that was found over at least 180°
of the limb (not a deep crescent) with its points within 0.4 % of the circle (not hazy), and,
for the Moon, nothing saturated. On the 2024 eclipse the frames that count agree to 0.35 %. Each
frame's value is in `focal_lengths.csv`; a change of more than 1 % over the session (5th to 95th
percentile) is a warning, not a pause. A summary (`frame_focal`) is in `gear.json` and
`session.json`.

Without a gear file (or with no setups) eclipseproc runs from EXIF and the built-in camera list,
says so, and doesn't pause.

## Eclipse types

| | total | annular | partial only (outside the central path) |
|---|---|---|---|
| inventory classes | partial, contact, totality | partial, contact, annular | partial |
| stage 3 (`hdr`) | HDR corona, diamond rings | ring of fire (natural, enhanced), Baily's beads | nothing to do (skipped) |
| composite centre | the corona | the ring of fire | the greatest-eclipse phase |
| timelapse middle | totality (real frames, HDR-filled) | annularity (real frames, even clock) | - |
| camera clock from | middle of totality | greatest eclipse of the ring | when the frames show the least Sun |

The type comes from `general.eclipse_type` if set, else from the observing site
(the ephemeris knows what the eclipse was there), else from the frames: a bright
ring around the Moon whose outer edge is as hard as its inner one is the ring
of fire (the Sun's limb outside); one that fades outward is the corona.

For an annular eclipse every frame is taken through the solar filter, so the
ring-of-fire frames are photographs like the partial phases. Stage 3 then:
- fits the Sun and the Moon in every annularity and contact frame and the
  Moon's motion across the Sun (a straight line in time): its speed, greatest
  eclipse and the internal contacts C2/C3 on the camera clock;
- stacks the sharpest frames near greatest eclipse taken while the Moon moved
  at most `ring.max_motion_px` (so its edge stays sharp): `ring_natural`, and
  `ring_enhanced` with limb darkening divided out (sunspots, faculae);
- for each internal contact, a strip of zoomed crops where the ring breaks
  into Baily's beads (`beads_C2.jpg`, `beads_C3.jpg`) and the frame nearest
  the contact (`contact_C2`, `contact_C3`).

## Lunar eclipses

Lunar eclipse sessions are found **by date**, not by folder name: any folder
(for example `Moon\2025-03-14`) whose frames were taken during a lunar eclipse
(the ephemeris knows every one) with short exposures (8 s or less) is a
session. A deep-sky folder from the same night (long exposures) is left alone,
and so is a Moon folder from an ordinary night. Results go to
`_processed\Lunar Eclipse\<date>` (`general.lunar_object_name`);
`general.lunar_sessions` turns the search off.

Set `general.timezone` (an IANA name such as `America/New_York`) in
`eclipseproc_settings.json` so times are labelled in local time with daylight
time; without it the camera's own zone is used.

- **Inventory**: every Moon frame is a `lunar` frame (a short, dark frame of a
  bracket is not mistaken for a dark).
- **hdr** (`lunar\`): frames are grouped into *moments* (brackets, frames less
  than `lunar.bracket_gap_s` apart), aligned on the Moon and merged into one
  HDR picture each, weighted by exposure and how well exposed each pixel is.
  Each moment's umbra coverage and shadow direction are measured. Pictures:
  `moon_totality` (the darkest, deepest moment, merged at full resolution) and
  `moon_partial` (coverage nearest `lunar.partial_coverage`), each natural and
  enhanced (more colour and detail). The umbra is lifted to
  `lunar.shadow_level` so the red Moon shows next to the sunlit part. A change
  of focal length or camera mid-session (a "setup") is handled: the Moon's size
  is fitted per setup.
- **composite**: the camera clock is found by matching each moment's coverage
  against the ephemeris (any time zone, any error up to a few minutes), and
  the camera angle from the direction of Earth's shadow. Phases are laid out
  along the Moon's track across the sky (`phases_sky`) or on an arc
  (`phases_arc`), totality in the middle. `composite.lunar_brightness`: `each`
  (every phase toned on its own, the red Moon visible) or `true` (one scale,
  totality as dark as it was).
- **timelapse**: the Moon held still, zenith-up, while Earth's shadow crosses
  it. `stepping` shows every moment in turn; `smooth` follows an even clock,
  dissolving quickly between moments (`timelapse.lunar_dissolve`). Overlay:
  local time, the phase and how much of the Moon is in the umbra.

Calibration frames are optional; without them the frames are used as they are.

## Reviewing the sorting

`--review` (or `"review_after_inventory": true` in a config) stops after the
inventory. Check each session's `contact_sheets\*.jpg`. To fix a frame, change
its `cls` cell in that session's `manifest.csv` (`skip` excludes it, as `other` does), then
resume with `--from calibrate`. Hand edits survive re-running the inventory.

## Outputs

Each run's folder (`<YYYY-MM-DD>_processed-<when>_v<version>`, see "Run") holds:

```
_processed\Solar Eclipse\<YYYY-MM-DD>_processed-...\
  session.json            source folder, date, tool version, stages run,
                          which earlier folder's sorting/calibration was reused, the gear check
  manifest.csv            one row per raw frame: EXIF, measurements, class, notes
  summary.json            counts, totality window, exposure runs, image scale measured from the
                          Moon's (or Sun's) radius, warnings
  gear.json               the gear setup used, how it was matched, expected and measured image
                          scale, implied focal length, the mirroring, the focal length per
                          frame (summary), what disagreed, whether it was confirmed
  focal_lengths.csv       each frame's focal length: the Sun's radius in it, the limb's arc and
                          scatter, the apparent radius, the image scale (after the inventory; for
                          a lunar eclipse after the composite)
  session_health.md/.json what happened during the session, as a timeline: cloud passing (the Sun
                          dimming for its exposure in the filtered partial phases), gaps of 20
                          minutes or more (since 0.19.4, astrocore's `health`; it only reports)
  capture_advice.md/.json what to change next time (since 0.19.5, astrocore's `advisor`): the
                          partial phases' exposure (frames that clipped the Sun, or the Sun low
                          on the histogram, with the stops to add), the totality bracket (under
                          8 stops wide, the longest frame under 1 s, the shortest one clipped)
  contact_sheets\*.jpg    labelled thumbnails per class
  calibration\
    calibration.json      masters, frame counts, statistics
    plan.json             which masters each light group uses, and the calibration check of the
                          flats used (calibration_check: dust spots, the flats' date against the lights')
    *.npy                 master arrays (raw Bayer, float32) and masks
    previews\*.png        stretched views of each master
  hdr\
    corona_natural_black-moon.tif/.jpg      what the eye saw
    corona_natural_earthshine.tif/.jpg
    corona_enhanced_black-moon.tif/.jpg     fine structure brought out
    corona_enhanced_earthshine.tif/.jpg
    corona_linear_float32.tif               linear HDR data (white-balanced,
                                            inner corona = 1.0) for Siril/PixInsight
    contacts\C2_*_best.tif/.jpg, *_sequence.jpg   diamond ring / beads
    report.json                             alignment, exposure corrections, per-run
                                            brightness matching, geometry, crop
    diagnostics.json                        per frame: Moon fit attempts, alignment method, residuals
    earthshine_*_float32.tif                raw and halo-removed Moon stacks (for checking)
    run_maps.npz                            per-run brightness, coverage, level and
                                            correction maps (only with hdr.save_run_maps)
  composite\
    phases_sky.tif/.jpg                      the partial phases along the Sun's real track
                                            across the sky, totality corona in the middle
    phases_arc.tif/.jpg                      the phases on an arc around the corona
    phases\*.tif                            each stacked phase on its own (linear)
    report.json                             camera clock correction, camera angle,
                                            per-phase times, fits and residuals
  timelapse\
    eclipse_timelapse_stepping.mp4/.gif     photographs only, gaps between bursts cut out
    eclipse_timelapse_smooth.mp4/.gif       even clock, gaps rendered (marked on screen)
    report.json, timeline.json              what each video frame shows and when
  ring\                                    (annular eclipse, instead of hdr\)
    ring_natural.tif/.jpg                   the ring of fire (stacked), Moon black
    ring_natural_linear.tif                 the linear stack (float)
    ring_enhanced.tif/.jpg                  limb darkening divided out, sunspots and faculae
    beads_C2.jpg, beads_C3.jpg              zoomed strips around each internal contact
    contact_C2.tif/.jpg, contact_C3.*       the frame nearest each contact
    report.json                             Moon motion, camera times of C2/C3 and greatest
                                            eclipse, frames used, geometry

_processed\Lunar Eclipse\<YYYY-MM-DD>_processed-...\
  session.json, manifest.csv, summary.json, contact_sheets\, calibration\   (as above;
                          summary.json also holds the eclipse's contact times and magnitudes)
  lunar\                                   (instead of hdr\)
    moon_totality_natural.tif/.jpg          the deepest totality moment
    moon_totality_enhanced.tif/.jpg         more colour and detail
    moon_partial_natural.tif/.jpg, moon_partial_enhanced.*   a partial phase
    moon_*_linear.tif                       linear HDR data (float32)
    moments\NNN_HHMMSS.jpg, NNN.npz         every merged moment (preview, small HDR store)
    report.json                             setups, white balance, per moment: frames,
                                            camera time, umbra coverage, shadow direction
  composite\phases_sky.*, phases_arc.*, report.json    (clock, camera angle, phases)
  timelapse\lunar_timelapse_stepping.mp4/.gif, lunar_timelapse_smooth.mp4/.gif,
            timeline.json, report.json
```

Calibrated light frames are not written to disk. Later stages calibrate each
frame in memory as they load it, so the masters (about 1 GB) are all that is
stored.

## How frames are sorted (stage 1)

- **Folder names first**: frames under a folder whose name contains "bias",
  "dark" or "flat" take that class (`--no-folder-hints` turns this off). The
  manifest notes what the pixels said. They keep it: the steps below that go by
  when a frame was taken never turn them into eclipse frames.
- **other**: light frames from another outing in the eclipse's folder (the Sun a
  week later, a full Moon the month before) are set aside, with a note and a
  warning. The light frames are split wherever more than 12 hours pass with
  none; the eclipse's run is the one at an eclipse (from the date), else the one
  with corona or ring-of-fire frames, else the biggest. Calibration frames from
  other days stay (flats are often taken the next day). To use a set-aside frame,
  give it a class by hand.
- **totality**: a bright region enclosing a dark disk (corona around the Moon).
- **bias / dark**: nothing above the noise (peak under 8x the pixel noise).
  1/2000 s or shorter counts as bias.
- **flat**: an evenly lit frame, or a soft-edged lit image circle.
- **contact**: light frames within 10 s inside, or 20 s outside, either end of
  totality.
- **partial**: other light frames. Signal-free frames taken during the
  eclipse (from its first light frame to its last) with the same settings as
  detected partials become partials marked "faint" (thin crescents near the limb).
- A flat-looking frame taken during totality (saturated corona) becomes
  totality.
- The totality series is reported as **exposure runs** (equal exposures in a
  row), which suits both ladders and interleaved brackets.
- The image scale is measured from the eclipse: the Moon's radius during totality or
  annularity, else the Sun's fitted in the partial phases, against their apparent sizes from the
  ephemeris (`summary.json` `plate_scale`). The gear check compares it with the setup's.

## How calibration works (stage 2)

- **Masters**: bias per ISO, dark per ISO and exposure, flat per ISO. Each is
  a sigma-clipped mean (3σ) computed in two streaming passes, so memory stays
  bounded. At most 64 frames per master, evenly spread.
- **Flats**: bias-subtracted, then each Bayer channel is scaled to 1.0 at its
  95th percentile. Areas below 10% of that are marked unusable (outside the
  image circle).
- **Applying to a light**: subtract a dark matching ISO and exposure (±15%).
  Failing that, bias plus dark current scaled from the nearest dark. Failing
  that, bias only, then the camera black level. Then divide by the flat.
- **Hot pixels**: mapped from the longest dark at each ISO.

## How the HDR corona is made (stage 3)

1. **Prepare**: each totality frame is calibrated, the Moon's limb is fitted
   (saturated pixels count as bright, so this works at every exposure), and a
   small registration image is made: log brightness, band-passed, with the
   Moon, saturated pixels and noise masked by normalised convolution, so masked
   edges create no false features.
2. **Align on the Sun**, not the Moon (it moves about 0.5 px/s against the
   Sun):
   - Frames are aligned to their own exposure run first, and runs are chained
     to their exposure neighbours, each by coarse-to-fine ECC (shift +
     rotation).
   - The Moon's straight-line track and the field rotation are then fitted
     from the trusted frames.
   - Every frame is checked against the Moon's predicted position. Frames that
     disagree or failed ECC (the faintest and the most saturated) are placed
     by the Moon track instead.
   - Frames whose Moon fit fails are retried from the nearest frames' Moon
     positions (the pointing hardly changes in a few seconds). If only part
     of the limb is visible (faint frames), the centre is fitted with the
     radius held at the known value, which needs only a 60° arc.
     Retry images preserve bright calibrated values at full precision.
   - Frames that can be placed by neither (e.g. a run so overexposed that the
     Moon itself is saturated) are placed by time: their position and
     rotation are interpolated from the frames around them, then refined
     against the nearest exposure run where the images agree.
3. **Stack** each run at full resolution: sigma-clipped weighted mean of the
   warped frames, leaving out pixels that were saturated, outside the image
   circle or behind the Moon in that frame (no dark crescent along the limb).
   - Haze or thin cloud changes brightness from frame to frame (by up to 30%
     within a run in the 2024 data). Each frame is scaled to the run's middle
     frame first; otherwise pixels where only the dimmest frames are
     unsaturated come out too dark, drawing wavy lines along brightness
     contours. The log shows each run's spread, and `report.json` has every
     frame's scale (`frame_brightness_within_runs`).
   - Each frame's weight also tapers as its raw level nears clipping.
   - The run's raw level (which the merge uses to hand over between runs) is
     the mean over every frame covering a pixel, saturated frames included,
     so a mostly saturated run hands over instead of carrying on with its
     dimmest frame.
   - Outlier rejection only acts where at least 3 frames (effectively) are
     usable, and never tighter than the expected photon and read noise, so
     it cannot draw thin noisy lines along brightness contours.
4. **Merge**:
   - Each run's true exposure is measured from its overlap with its
     neighbours. This corrects shutter error and also changing haze or thin
     cloud. `report.json` lists each pair's ratio, the pixels it used, and
     whether the overlap criteria had to be relaxed. A run with no usable
     overlap keeps its neighbour's correction.
   - **Brightness matching across the field**: haze that changes across the
     sky between runs, scattered light, or a flat that fits imperfectly near
     the image circle's edge make runs disagree by a few percent in places.
     Where a run's coverage ends, that shows as a seam (faint in the natural
     look, strong in the enhanced one). Each run is compared with all the
     others where both are well exposed, and a smooth correction (scale
     `gain_match_scale`, 0.08 lunar radii) is applied. `report.json` lists
     each run's correction range (`gain_fields`).
   - **Linearity per run**: a sensor's response compresses some way below
     clipping, and how far below can differ between exposures (in the 2024
     data a 0.8 s run read 8% low at 65% of full scale, while the others stayed
     linear to about 75%). Each run is compared with its next-shorter
     neighbour as its raw level rises; where it falls 1.5% behind, that run
     hands over to the shorter one below that level. The log names such runs;
     `report.json` has each run's curve (`linearity`). Without this, the
     compressed values drew thin lines along brightness contours.
   - Runs are combined with noise-optimal weights.
   - Each run's weight tapers smoothly as it nears saturation (raw level 0.5 to
     0.85) and near any edge of its coverage, so exposures hand over without
     seams.
5. **Render**:
   - White balance makes the inner corona neutral.
   - **Edges**: the signal-to-noise is measured across the image. Where it
     falls from 25 to 6 (`fade_snr`), typically the faint fringe of the image
     circle, the image fades to black, and the data's hard edge is softened
     too (`fade_edge`). The crop follows the faded area. Colour is averaged
     over a wider area where the signal is weak (the corona is nearly white;
     bright prominences keep sharp colour), so no coloured speckle remains.
   - *Natural* applies mild radial compression, so the inner corona keeps its
     structure, then a global asinh tone curve with colour kept. The
     compression stops at `natural_compression_radius` (2.2 lunar radii), so
     the outer corona fades naturally, and the sky's black point is set
     from the sky beyond it, so it is not grey.
   - *Enhanced* is radial normalisation (NRGF) plus local-contrast-normalised
     multi-scale detail in log space. The radial profile uses medians of
     well-exposed pixels, smoothed in log radius, so it does not jump where
     the frame edge cuts the corona (that drew rings). The detail contrast
     floor includes the local noise, so noise is not stretched in faint areas.
   - The earthshine Moon is a stack of the longest exposures aligned on the
     Moon itself, composited at its mid-totality position. Like the corona
     stacks, each frame's weight tapers off as it nears saturation (scattered
     light saturates much of the Moon's face in the longest exposures), frames
     are corrected for exposure and haze, and they are averaged, so the edges
     of saturated areas don't draw arcs across the Moon. Light scattered
     from the bright corona (in the air and the optics) lies over the Moon's
     face, brighter toward the limb and the streamers. It is modelled as a
     smooth radial profile plus angular terms and removed. If little real
     detail is left (detail-to-noise under 5), the log warns that the
     earthshine image is mostly scattered light.
   - All exposures use one flat, the most uniform one (`calibrate.flat_iso_match`),
     and pixels where the flat is below `hdr.min_flat` (0.35) are ignored.
     The calibrate stage checks each flat it uses (since 0.19.3, astrocore's `calcheck`):
     its dust spots, named by where they are, and its date against the lights'. A flat
     from another day that carries dust is a warning (dust moves when the camera comes off).
     Coverage edges are feathered over `edge_feather_px` (96 px).

Tune the look in a config file (`hdr` section): `natural_radial_compression`,
`natural_compression_radius`, `fade_snr`, `fade_edge`,
`natural_softness`, `natural_gamma`, `enhanced_strength`, `enhanced_scales`, `earthshine_levels`,
`looks`, `moon`, `outputs`.

Tested on a synthetic eclipse with known truth (drift, field rotation, moving
Moon, 8-run ladder with ±12% shutter errors, ±15% haze from frame to frame,
a different haze gradient across the sky in every run (up to 8%), one run
whose response compresses from 45% of full scale,
skylight, scattered light over the Moon, a run overexposed even inside the
Moon, saturation, noise, vignetting).
The synthetic sensor also has a soft knee (its response compresses before
clipping). The merged radiance matches the truth to within 0.1% (median) at
every distance from 1.0 to 3.0 solar radii, and small-scale scatter stays at
the noise floor (0.2%), with no seams between runs despite the haze. With the
brightness matching switched off, seams reach 0.5%; with the linearity check
off, errors reach 17%. Either way the test fails.

## How the phase composite is made (stage 4)

1. **Clock**: camera clocks are rarely right. The middle of the totality
   frames is matched to mid-totality computed for your site, which sets the
   clock. It is then refined from the partial phases themselves (the
   measured Sun-Moon separation against the ephemeris), robustly: a phase whose Moon fit
   disagrees with the others is left out (and its Moon is shown as photographed), so one bad fit
   cannot shift the clock. The built-in ephemeris (astrocore's `sunmoon`, no extra packages) matches
   published contact times for a site on the 2024 path to within about 5 s.
2. **Phases**: `composite.phases` (10) evenly spaced moments from first
   contact to totality and from totality to last contact. Around each, the
   frames within `stack_window_s` (30 s) are aligned on the Sun's disc and
   stacked; the partial frames through the solar filter are dim.
3. **Discs**: the Sun's and the Moon's limbs are fitted in each stack.
4. **Orientation**: the direction from the Sun to the Moon measured in each
   phase is compared with the ephemeris, which gives the camera's angle on
   the sky and how it drifted (hand-aligned equatorial mounts drift slowly).
   Each phase is then turned so the zenith is up, as it looked at that moment
   (`orientation`: `zenith`, `north` or `camera`).
   **Mirrored or not** (a star diagonal swaps east and west): both are fitted. When the Moon's
   track misses the Sun's centre (a partial-only eclipse, the edge of the path) the wrong one fits
   tens of degrees worse and the eclipse decides. When it crosses near the centre (a central total
   or annular eclipse) its track is nearly a straight line through the Sun, and a mirrored straight
   line looks like a turned one: the two fit within a degree, and the gear setup's **Mirrored** box
   decides (with no gear setup, the slightly better fit). The eclipse decides when the wrong fit is
   at least 3 times and 2 degrees worse. The log and `report.json` (`camera_angle.mirroring`) say
   which. A lunar eclipse decides the same way from the direction of Earth's shadow, which nearly
   always tells.
5. **Layouts** (`layouts`):
   - `sky`: the suns placed along the Sun's real track across your sky
     (altitude/azimuth), evenly spaced along it, with the totality corona in
     the middle.
   - `arc`: the suns on an arc around the corona, in time order.
   Suns are drawn in `colour` (orange by default), with time labels
   (`labels`).

## How the timelapse is made (stage 5)

The Sun is held still in the middle of the frame, turned zenith-up as it was
at mid-eclipse and kept that way (`orientation`), so sunspots don't rotate.
Clock, camera angle and the Sun's size come from the composite stage.

- **Partial phases**: frames are grouped into bursts (a gap over
  `burst_gap_s` starts a new one), each burst into up to
  `max_steps_per_burst` short stacks of `frames_per_step` frames (the
  filtered frames are dim). Each stack is shown as photographed (its own
  Moon, not a fitted circle) and centred on a clean Sun image built from
  all the stacks, by its limb and sunspots: fits on hazy or seeing-blurred
  stacks wobble by several pixels, which made the Moon jump back and forth.
  The centring scans the correlation with the clean Sun over shifts of up to
  4% of the Sun's radius (a gradient search wandered on smooth, featureless
  discs); thin crescents and rings, with little clear Sun, keep their limb fit.
  An annular eclipse's ring-of-fire frames are stacked the same way, a few
  seconds at a time (`centre_stack_s`), and fill the video's middle section.
- **Two versions** (`versions`):
  - `stepping`: photographs only, each stack shown for `step_hold_frames`
    frames and dissolving into the next over `step_dissolve_frames`, the
    gaps between bursts cut out. A dissolve blends the two photographs' Sun
    and draws the Moon on its smooth path at the in-between time, so across
    a gap (where the Moon has moved tens of pixels) it slides instead of
    showing two ghosted edges.
  - `smooth`: an even clock (`partial_seconds` of video for the partial
    phases). Where no photograph is near, the frame is rendered: a clean Sun
    made from all the stacks, with the Moon's disc where the ephemeris puts
    it, corrected by a smooth path fitted through all the Moon positions
    measured in the photographs (one measurement is noisy, the path through
    all of them is not). The rendered Moon's edge is made as soft as the
    photographs' (measured from the clean Sun's limb), so there is no step
    where photographed and rendered frames meet. Rendered frames say so on screen and are
    counted in `report.json`.
  - In both versions the photographs' Moon is cut out along that same smooth
    path, and in a thin band at its edge (`moon_edge_band_px` in the report)
    the clean Sun fills in. Haze scatters sunlight over the Moon, and the
    display brightening would turn that into a grainy glow; each stack's own
    Moon edge also wanders by a few pixels.
- **Totality**: the real frames (`totality_seconds` of video from
  `totality_pad_s` before second contact to after third), each aligned on
  the Sun with the HDR stage's own alignment (`hdr/frames.json`). Each is put
  in the HDR's brightness units; where it is saturated or too faint, the HDR
  result fills in, and one tone curve (the natural look's) is used for all.
  Exposures varying 500-fold then flicker by under 1%. Each video frame
  cross-fades between the photographs either side of its time (the Moon moves
  about a pixel between them), so there is no freeze-then-jump between
  exposure runs. The black Moon in every frame comes from one smooth track
  (straight line in time, robust median radius) through all frames' Moon
  fits, not each frame's own fit: a fit thrown off by the bright limb or
  prominences drew too small a disc, and limb glare showed as a grey ring.
- **Corona edge** (`corona_fade`): by default the corona fades out in a circle
  where it stops being complete all around the Sun (where the frame's edge
  is nearest), so no straight frame edge shows when the picture is turned.
  Give `[from, to]` in Sun radii for a wider or narrower fade.
- **Diamond rings**: the contact frames, placed by fitting the Moon and
  putting the Sun where the ephemeris says relative to it. Saturated glare
  stays white, also where it spills over the Moon's edge.
- **Overlay** (`overlay`): local time (photographs: when taken) and the phase
  (percent of the Sun covered, contact names, time into totality).
- **Output**: H.264 MP4 (`width` x `height`, `fps`) through ffmpeg from the
  `imageio-ffmpeg` package (MPEG-4 through OpenCV if it is missing), and a
  GIF (`gif_width`, `gif_fps`, one palette for all frames). `frame_images`
  also saves every frame as PNG.

## For a GUI wrapper

Follows the shared astro-pipeline interface (`_tools\astro-pipeline-interface.md`, like every
tool in the suite): `info` describes the tool, its stages and settings. `--json` streams one event
per line (`run_start`, `stage_start`, `progress`, `message`, `stage_done`,
`review_needed`, `run_done`, `error`), plus `session_start` and `session_done`, and
every event inside a session carries `session`; `list --json` gives one `items` event. Exit codes: 0 ok, 1 nothing to
process, 2 bad arguments, 3 paused for review (or a gear check), 4 stage failed. `__main__.py`
calls `freeze_support()`, so it can be frozen with PyInstaller.

For AstroProc in particular:
- `info` starts without numpy or scipy (quick to probe) and names the review
  point (`"review_points": ["inventory"]`).
- Every setting has a one-line `help`, and settings with a fixed set of values
  carry `choices` (drop-down lists in the Settings tab).
- Path options use the metavars `DIR` / `FILE`; `--session` and `--set` say
  "(repeatable)"; `--from` has its choices.
- The review message ends with the exact resume command
  (`eclipseproc run --root "..." [--session "..."] [--config "..."] --from calibrate`).
- The timelapse stage reports its GIFs as `images` (animated previews);
  the MP4s are listed under `videos`.
- Gear: `--gear-setup SETUP` / `--gear-confirmed` on `run` and every stage; a gear check pauses
  with `review_needed` (exit 3) whose message ends with the continue command; `info.requires`
  names astrocore >= 1.0.
- Choosing eclipses: `info.choose` names the `list` command and the `--only` option, which
  AstroProc's **Choose…** button uses (tick boxes, one per eclipse).

## Tests (Windows, Linux and macOS)

`run_all_tests.bat` (or `.sh`) in `_tools` runs them all, eclipseproc's included; or run one
with `.venv\Scripts\python.exe tests\gear_check.py` from this folder.

- Every test points `ASTRO_GEAR` at a file of its own (`tests/_testenv.py`; `tests/conftest.py`
  for pytest), so the gear file on your computer never changes the results.
- The tests draw synthetic frames through stand-in raw readers. They reach every worker process
  (`tests/_spawn.py`): the stand-ins and the tables they read are pickled to a file named by
  `ECLIPSEPROC_TEST_READERS`, which each worker loads as it starts (`eclipseproc.workers.pool`).
  Workers start fresh on every system, as they must on Windows, so Linux and GitHub check the
  Windows way too; `ECLIPSEPROC_TEST_START=fork` brings back the old way.

- `tests/synthetic_check.py`: 87 synthetic frames at an APS-C camera's size, checking
  sorting, exposure runs, soft frames, focal length and hand overrides.
- `tests/realistic_check.py`: the same at the signal levels of the real 2024
  data, plus thin crescents and a saturated totality frame (90 frames).
- `tests/calibration_check.py`: masters against a known bias, dark current and
  flat; calibrated lights; the `run --review` → resume flow; and new stamped
  folders on re-runs, with earlier stages reused.
- `tests/interface_check.py`: the shared interface as AstroProc uses it
  (quick `info`, review points, help and choices for every setting, option
  metavars, the settings profile).
- `tests/ephem_check.py`: contact times for a site on the 2024 path against published values,
  plus an annular site (Albuquerque, 2023-10-14) and partial-only sites
  (New York, Miami, 2024-04-08): times, magnitude, obscuration, eclipse type.
- `tests/annular_check.py`: the whole pipeline (`eclipseproc run`) on a
  synthetic annular eclipse (Albuquerque) and a partial-only one (New York),
  from `tests/eclipse_sim.py` (ephemeris-built frames with a bumpy lunar limb,
  seeing, haze, a wrong clock and a drifting camera): type found from the
  frames, sorting, ring and bead pictures, contact times, clock and camera
  angle, and both videos (Sun held still, Moon on its path and black).
- `tests/composite_check.py`: the composite stage against a synthetic
  eclipse built from the ephemeris, with a wrong camera clock and a drifting
  camera angle (clock, orientation and Moon direction recovered).
- `tests/timelapse_check.py`: both videos against a synthetic eclipse shot in
  bursts, through seeing (each frame blurred differently), with real totality frames at four exposures and diamond rings: the
  Sun held still (jitter 0.3 px), the Moon where the ephemeris says and
  moving smoothly frame to frame, no flicker or freezes in totality, beads
  visible, files complete.
- `tests/solar_date_check.py`: solar sessions found by date in a synthetic library around the
  2023 annular eclipse: a folder named "Sun" with lights/darks subfolders and one named
  "Backyard" are found, a folder named "eclipse" is not found twice, and daylight photos from the
  eclipse, that night's deep-sky frames and the Sun a week later are not taken; the eclipse finder
  on known eclipse days; the Sun recognised in partial and annular frames, not in daylight or
  night frames.
- `tests/site_gps_check.py`: the site from the frames' GPS. Real GPS tags written into JPEGs
  (south and west, below sea level) read back by eclipseproc's EXIF reader; then a synthetic
  annular eclipse whose camera recorded GPS: with no site set the GPS gives it; with a home site
  3,000 km away the settings' site is kept and the run warns; `prefer` uses the GPS; `off`
  ignores it.
- `tests/mirror_check.py`: mirrored pictures. The decision on the Moon's direction from the
  ephemeris both ways round: a central total eclipse can't tell (the setup decides), partial-only
  and lunar eclipses can; the pause/warn rule; the whole pipeline on a partial-only eclipse shot
  through a diagonal (paused after the composite, continued, the video's Moon where it was on the
  sky, an earlier confirmation kept, no pause once Mirrored is ticked); a mirrored lunar eclipse
  found from Earth's shadow.
- `tests/mixed_dates_check.py`: Sun frames from other days in an annular eclipse's folder: set
  aside as `other`, every other count as for the eclipse alone, the darks still darks with or
  without a `darks` folder; and which outing is kept (a lunar eclipse over a full Moon, the corona's
  outing over a bigger one, the bigger of two without an eclipse).
- `tests/frame_focal_check.py`: each frame's focal length, on a synthetic partial solar and a
  total lunar eclipse whose telescope is known exactly, steady and with the spacing slipping 3 %
  halfway (reported, both focal lengths right).
- `tests/gear_check.py`: the gear check with a test gear file. Solar (a synthetic annular
  eclipse): the locked setup matched and the Moon's radius giving its focal length (within
  2 %); the reducer setup chosen pausing after the inventory with the implied focal length and
  the exact command to continue; the EXIF checks (lens, camera, zoom range, no match); no gear
  file; an old settings file. Lunar: a pause after stage 3, continuing with `--gear-confirmed`
  in the same folder, and the finished session skipped when the command is run again.
- `tests/lunar_check.py`: the whole pipeline on a synthetic total lunar
  eclipse (2022-05-16 from a site in North America, `tests/lunar_sim.py`: bracketed every
  15 minutes, umbra and penumbra from the ephemeris, a wrong clock and a
  turned camera), with a deep-sky folder from the same night and a Moon folder
  from another night that must not be taken: sessions, sorting, coverage of
  every moment against the ephemeris, the pictures, clock and camera angle,
  both videos (Moon still, labels in daylight time).
- `tests/hdr_check.py`: the full HDR stage against a synthetic eclipse with
  known truth (alignment, exposure recovery, radiance linearity, limb,
  earthshine, contacts, outputs).
