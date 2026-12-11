# astroplan — what to photograph, when, and with which gear

astroplan answers two questions from your site, with your gear:

1. **"When can I shoot this target?"** (`plan`). Give it a target and it works out, night by night:
   * the dark hours the target is up (above `plan.min_altitude_deg`), how high it gets, which way
     to look, and the Moon;
   * its brightness, size, distances and elongation from the Sun (moving targets);
   * **which of your gear setups suits it best**;
   * for moving targets, the longest exposure before it trails (tracking mount and fixed tripod)
     and how often to re-centre it;
   * bright stars nearby, as a pointing start (and a warning not to frame them by mistake near a
     faint target).
2. **"What can I shoot tonight (or at 23:30 on the 14th)?"** (`sky`). It lists every target worth
   photographing that is up, ranked for your gear: the planets, the Moon, deep-sky objects,
   comets and asteroids. JPL's orbit lists are refreshed every day, so newly found comets show up
   on their own. It also lists the night's events: the Moon, meteor showers, close pairs of
   planets, the Moon and bright comets, and eclipses.
3. **"Which eclipses are coming, and what will I see of them?"** (`eclipses`). Lunar and solar
   eclipses ahead: type, contact times, how high the Moon or Sun is, and how much of the Sun is
   covered from your site.

All three are live in **AstroProc's Planner tab**. Pick a night, slide the time, tick kinds of
targets or gear setups, and the list, sky map and charts update within a second.

Targets can be **comets** (`C/2023 A3`, `12P`, `C2020 F3 NEOWISE`), **planets** (`Jupiter`), **the
Moon**, **asteroids and dwarf planets** (`4 Vesta`, `433 Eros`, `2024 YR4`, `Pluto`), **deep-sky
objects** (`M 42`, `NGC 7000`, `IC 434`, `Andromeda Galaxy`) or a **position** (`83.82,-5.39`,
RA and Dec in degrees).

astroplan began as cometproc's planner (`cometproc plan` up to cometproc 0.8). It follows the
shared tool interface (`astro-pipeline-interface.md`), so **AstroProc** runs it like the other tools.

## Setup (Windows, once)

astroplan uses **astrocore** (the code the tools share), so keep both in `_tools`:

```
<your AstroProc folder>\_tools\
  astrocore\        (shared code; no command of its own)
  astroplan\        (this folder)
```

Run `setup.bat` (`setup.command` or `./setup.sh` on macOS and Linux) in the AstroProc folder, or, in
AstroProc, select astroplan and click **Set up environment…**. Either makes astroplan's own `.venv` with
Python 3.13 and installs `requirements.txt` (numpy, Pillow, tzdata). By hand:

```powershell
cd D:\AstroProc\_tools\astroplan
py -3.13 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Your site and gear

**Gear.** Your gear comes only from AstroProc's **Gear** tab: cameras, telescopes and lenses,
reducers and Barlows, mounts, and named setups built from them, saved in
`_tools\astro_gear.json`, which every tool reads. astroplan compares those setups (focal length
with reducers and Barlows, aperture, the camera's pixel and sensor size; a mount that doesn't
track counts as a fixed tripod). With no setups yet, `plan` and `sky` stop and say so. Older
`gear.setups` settings are ignored, with a warning.

To compare only some setups, use `--gear "200 mm lens"` (repeatable), `gear.use`, or the Gear
menu in AstroProc's Planner tab.

`astroplan_settings.json` in this folder holds your site and a watch list. The .bat files use it,
and AstroProc offers it as a settings profile.

```json
{"site": {"latitude": 51.48, "longitude": 0.0, "elevation_m": 45, "timezone": "Europe/London"},
 "plan": {"targets": ["M 42", "M 31", "Jupiter"]}}
```

Your site is usually set once for every tool in AstroProc's **Site** tab (the shared site file,
`astro_site.json` next to `astro_gear.json`); a site in `astroplan_settings.json`, `--site`, or
`--site-name` replaces it for astroplan. Settings files may contain only the sections you want to
change: defaults fill the rest, and command-line options override the file even when it omits their
section.

The watch list (`plan.targets`) is what `run` plans. In the sky list, watch-list
targets are always included and marked `*`.

## Running it

- **AstroProc → Planner tab** (AstroProc 0.3 or later): the live planner (see *The Planner tab*
  below).
- **AstroProc → Run tab**: pick astroplan and set the folder to the photo library.
  - *All stages* plans the watch list. *One stage → plan* with `--target` (several separated by
    `;`) plans those targets.
  - *Other → What's up tonight* makes the sky list: `--start` for another night, `--time` for one
    moment, `--kind` for one kind of target.
  - *Other → Eclipses ahead* lists eclipses (`--months`).
  - *Other → Update comet and asteroid lists* downloads the orbit lists now.
  - The results are in Results under `_plans`.
- **Command line** (from this folder):

```powershell
.venv\Scripts\python.exe -m astroplan sky --root "D:\Astrophotography" --config astroplan_settings.json
.venv\Scripts\python.exe -m astroplan sky --start 2026-12-14 --time 23:30 --kind comet --kind planet --root "D:\Astrophotography" --config astroplan_settings.json
.venv\Scripts\python.exe -m astroplan plan --target "C/2023 A3" --root "D:\Astrophotography" --config astroplan_settings.json
.venv\Scripts\python.exe -m astroplan run --root "D:\Astrophotography" --config astroplan_settings.json
```

| command | what it does |
|---|---|
| `sky` | what's up on a night (`--start`, default tonight) or at one moment (`--time HH:MM`), ranked for your gear, with the night's events |
| `plan --target NAME` | the nights ahead for one or more targets (repeatable; without `--target`, the watch list) |
| `run --root DIR` | plan every target on the watch list |
| `eclipses` | lunar and solar eclipses ahead (`--start`, `--months`, default 24), worked out for your site, with a chart of each one you can see |
| `shoot` | a shooting plan for the eclipse on one date (`--date`): what to photograph when, the solar filter off and on, exposures for your gear (`--gear` or `--f-ratio`, `--iso`), times also on your camera's clock (`--clock-offset`); offline |
| `untracked` | how long an untracked (fixed-tripod) exposure can be before the stars trail, by the 500 rule and the NPF rule, for a gear setup (`--setup NAME`) or for numbers you give (`--focal`, `--fnumber`, `--pixel-um`); `--dec DEG` for another part of the sky |
| `update` | download the comet and asteroid orbit lists from JPL now (`sky` does it when they are a day old) |
| `serve` | the live planner behind AstroProc's Planner tab (JSON requests on stdin, answers on stdout) |
| `init-config FILE` | write every setting with its default (edit it, then pass it with `--config`) |
| `info` | describe the tool as JSON (for AstroProc) |

Options shared by `plan` and `sky`:

- `--root DIR`: the photo library; results go to its `_processed\_plans\`.
- `--start YYYY-MM-DD`, `--site LAT,LON[,ELEV_M]`.
- `--gear NAME`: compare only these of your gear setups (repeatable).
- `--out DIR`, `--config FILE`, `--set SECTION.KEY=VALUE`, `--overwrite`, `--json`.
- `run` only: `--from plan`, the first stage to run (it has one stage, `plan`, so this is there for the shared
  interface).

`plan` adds `--target NAME` and `--days N`. `--designation` works the same as `--target`, as it
did in `cometproc plan`. `sky` adds:

- `--time HH:MM`: local time; after midnight counts as the same night.
- `--kind planet|moon|deep sky|comet|asteroid` (repeatable).
- `--limit N`, `--min-alt DEG`.
- `--offline`: use the last orbit lists without downloading.

Exit codes: 0 ok · 1 nothing to plan (empty watch list) · 2 bad arguments (unknown target, no
site) · 4 a target failed, or `update` couldn't reach JPL.

## Untracked exposures

Without a tracking mount a star trails once the exposure is long enough. `untracked` gives the two
usual limits, for a setup from the gear file or for numbers you give:

```powershell
.venv\Scripts\python.exe -m astroplan untracked --setup "200 mm lens"
.venv\Scripts\python.exe -m astroplan untracked --focal 24 --fnumber 2.8 --pixel-um 4.3 --dec 40
```

```
200 mm lens: 200 mm, f/2.8, 4.3 um pixels, the celestial equator (the worst case)
  500 rule: 2.5 s
  NPF rule: 1.1 s
```

- The **500 rule** is the old rough one: 500 / focal length, in seconds. That is the full-frame form;
  with a crop sensor the usual variant is 500 / (crop factor x focal length), which is shorter by the
  crop factor.
- The **NPF rule** also uses the aperture and the pixel pitch, (35 x N + 30 x p) / f, so a fine-pitch
  camera behind a fast lens gets a shorter exposure.
- `--dec DEG` is the declination of that part of the sky: a star there moves cos(declination) times
  as fast, so its NPF exposure is that much longer. Without `--dec` the celestial equator is used,
  which is the worst case. The 500 rule does not use the declination.

Both rules are about a star staying on one pixel. For one particular target, and how much trailing
you will accept, the plan already works out `max_exp_fixed_s`. `untracked` writes no files: it
prints the two numbers.

`--json` puts the two exposures in `run_start` and `run_done` events on stdout (as `five_hundred_s`
and `npf_s`), for AstroProc; the human lines above then go to stderr. `untracked` reads no settings
file, so it takes no `--config`.

## Framing preview

`frame --target NAME` draws every gear setup's field over a colour image of the sky around the
target, so you can see how it sits in each frame before you go out:

```powershell
.venv\Scripts\python.exe -m astroplan frame --target "M 31" --gear "SCT + reducer" --panels auto --angle 35 --root "D:\Astrophotography" --config astroplan_settings.json
```

- **The sky image** is a colour survey cut-out (no account needed) from NASA's **SkyView**, with
  CDS's hips2fits as the backup: DSS2 colour (from SkyView's red and blue plates) up to 8°, and
  Mellinger's all-sky panorama for wide lens fields beyond. SkyView is slower (up to a minute for a
  DSS2 field of several degrees) but answers; in November 2026 hips2fits answered every request with
  a 404 "page unavailable". `--survey` (or `frame.survey`) picks one by hand; Pan-STARRS DR1 colour
  (the finest detail, fields up to 1° north of −30°) is only on hips2fits, so asking for it by name
  tries hips2fits first. Images are kept in `_processed\_calibration\astroplan\sky\`, so a field is downloaded
  once; `--offline` uses only that cache, and with no image the fields are drawn on a dark chart.
  If the download fails with a certificate error (`unable to get local issuer certificate`), the tool retries with
  the operating system's certificates and then `certifi`'s; run `setup.bat` (or **Set up environment…**) again to install them (`truststore`, `certifi`),
  or set `SSL_CERT_FILE` to a CA bundle.
- **When SkyView gives no image**, the same field comes from CDS's hips2fits (its two servers in
  turn), with the same orientation and scale; the picture's credit line names the service.
  `frame.fallback: false` asks only the first service.
- **The Sun, the Moon and the planets are shown from real maps**, as no survey shows them where they
  are tonight (the survey gives the stars behind them). A global map of the body (bundled in
  `astroplan/data/maps`: LRO for the Moon, Cassini for Jupiter, Solar System Scope's NASA-based maps
  for the others) is projected onto its globe as seen at the framing time, from JPL Horizons: its
  size, the face turned to us (the Moon's libration, Mars's central meridian), its pole, the phase
  and lighting from the Sun's direction, and the gas giants' flattening. Saturn's rings come from a
  ring map, with the globe's shadow on them and the near side in front. Jupiter's map is from
  December 2000, so its belts are typical but its Great Red Spot isn't where it is tonight. When the
  disc is small in the picture a magnified inset shows it in the same orientation (with the
  magnification), and a ring marks where it is.
- **`--target Sun`** frames the Sun at its highest that day, with that day's SDO/HMI picture (real
  sunspots; from Helioviewer, no key, cached in `_processed\_calibration\astroplan\sun\`) turned by
  the Sun's pole angle, and a solar-filter warning. Offline, or for a day ahead, the newest picture
  cached, else a plain disc.
- **The camera angle** (`--angle`): where the top of the frame points, in degrees from north through
  east (0: north up; 90: east up). The thick edge of each field is its top. Turning the camera needs
  no new download.
- **A mosaic** for the first `--gear` setup (else the best suited): `--panels 3x2` (columns across
  the frame's width x rows) or `auto` to cover the catalogue size, with `--overlap` (percent). The
  panel centres are in `mosaic.csv` and `frame.txt`, and the angle that needs the fewest panels is
  named.
- **Readouts** for each setup: field, image scale, sampling, the target's size in pixels, and a
  warning when it is too small or too big for the frame.
- **Sampling, with a warning before shooting** (since 0.11, astrocore 0.46's `advisor`: the same
  rules the tools' capture advice uses on your frames afterwards). Deep sky, comets and
  asteroids: how many pixels `plan.seeing_arcsec` spans (1.5 to 4 px is well sampled; under,
  "a longer focal length (about 1.4x ...)"; over, "2x2 binning, or a focal reducer of about
  0.70x"). Planets, the Sun and the Moon, when the optic's aperture is in the gear file: the
  f-ratio against the pixel size (3 to 5 times the pixel size in micrometres: f/11 to f/19 for
  3.75 um pixels; a Barlow or a weaker one suggested). An under- or oversampled setup gets a
  warning in `frame.txt` and the log.
- Catalogue objects are outlined in green at their size and angle, and bright stars in yellow, to
  check that the picture is the right way round and the right scale.

In the Run tab: *Other → Framing preview* with `--target`. In the Planner tab: the **Framing** view.

## Outputs

```
<library>\_processed\_plans\
  _sky\sky-<night>[_HHMM]_<YYYYMMDD-HHMM>_v<version>\     what's up
    sky.txt       the Moon, events (meteor showers, close pairs), the best targets ranked, the best of each kind
    sky.csv       every target that is up: magnitude, size, hours, highest point and when, direction,
                  Moon distance, best setup and fit, score, RA/Dec
    sky.json      all of it, for other programs (AstroProc's planner tab will read it)
    sky_map.png   the whole sky at that moment (or the middle of the night): horizon round the edge,
                  zenith in the middle, north up, east left; bright stars, the Moon, the top targets numbered
    tonight.png   altitude of the 8 best targets and the Moon through the night, sky shaded by twilight
  _eclipses\eclipses-<start>_<YYYYMMDD-HHMM>_v<version>\  eclipses ahead
    eclipses.txt, eclipses.json, eclipse_<date>_<lunar|solar>.png (the Moon's path through the Earth's
                  shadow, or across the Sun as seen from your site, with the contact times)
  _eclipses\shoot-<date>_<YYYYMMDD-HHMM>_v<version>\  one eclipse's shooting plan
    shoot.txt     the facts, the contacts, then the schedule: each step's time (and camera time),
                  what to do, the filter, the Sun's or Moon's height and the exposures to bracket
    shoot.csv     the schedule, one row per step;  shoot.json  all of it
  <target>\frame-<night>_<YYYYMMDD-HHMM>_v<version>\  framing preview
    framing.png   every setup's field over the sky image at the camera angle, the mosaic's panels numbered
    camera_<setup>.png  each setup as its camera sees it (upright, cropped to the sensor, north marked)
    mosaic.csv    the panels' centres (RA/Dec), the angle and overlap
    frame.txt     the readouts and warnings;  frame.json  all of it
  <target>\plan-<first night>_<YYYYMMDD-HHMM>_v<version>\  one target's nights
    plan.txt      gear ranked for this target, the best nights described, then every night
    plan.csv      every night: hours, times, altitude, magnitude, size, Moon, exposure limits, nearest bright star
    plan.json     all of it
    best_night.png  altitude of the target and the Moon through the best night
    field.png     the target's surroundings (north up, east left) with every setup's field around it
  session.json in each: what was made, when, by which version
```

Every list and plan gets its own stamped folder, and earlier ones are kept (`--overwrite` reuses
the newest). Downloads are kept in `_processed\_calibration\astroplan\`: Horizons answers in
`horizons\`, the orbit lists in `orbits\` (`comets.json`, `asteroids.json`, with the time they
were fetched), and the framing sky images in `sky\<survey>\`.

## How the sky list is made

- **Planets** are worked out here from JPL's approximate planet elements (an arcminute or so).
  The **Moon** comes from a low-precision series (a few tenths of a degree). Both work offline.
- **Deep-sky objects** come from astrocore's NGC/IC/Messier catalogue:
  - every Messier object;
  - every object with a common name;
  - NGC/IC objects at least `sky.deepsky_min_size_arcmin` across and brighter than
    `sky.deepsky_max_mag`.
- **Comets and asteroids** come from JPL's Small-Body Database (`catalogs.*`):
  - comets with a magnitude law and perihelion inside `comet_max_q_au`;
  - asteroids brighter than absolute magnitude `asteroid_max_h`.

  Their positions and brightness tonight are worked out from the orbital elements (two-body
  orbits: a few arcminutes, good for planning). Those brighter than `sky.comet_max_mag` /
  `sky.asteroid_max_mag` and more than 15° from the Sun are listed. Comets bright enough but
  not up in the dark are named at the end. For an exact track, `plan --target` asks JPL Horizons.
- **Scores.** Each target's score is three things multiplied:
  - how good its best `sky.session_hours` are (height × the Moon's effect; with `--time`, its
    height at that moment);
  - how well your best setup frames it (as in `plan`);
  - a brightness and interest factor: Messier and named objects before anonymous ones, big
    planets before small ones, asteroids at half weight because they are points of light.

  100 is the night's best.
- **Meteor showers**: the International Meteor Organization's major and moderate showers (via
  the list of meteor showers on Wikipedia, 2026 values). The peak date for any year comes from the
  Sun's longitude. The rate is estimated from the ZHR, the radiant's height and the Moon.
- **Close pairs**: planets, the Moon and comets brighter than magnitude 9 closer than
  `sky.conjunction_deg`.
- **Eclipses** for the next `sky.eclipse_months` (12), with any on this night at the top.

## How eclipses are worked out

1. **Candidates.** At every new and full Moon, the Moon's distance from the ecliptic (from the
   low-precision lunar series) says whether an eclipse is possible. It must be within 1.7°. This
   step works offline.
2. **Lunar eclipses.** JPL Horizons gives the Sun and Moon minute by minute (cached). From that
   come:
   - the Earth's umbra and penumbra, with Danjon's 1.02 enlargement;
   - the contacts P1, U1, U2, greatest, U3, U4 and P4, and the umbral and penumbral magnitudes;
   - the Moon's altitude at your site at each contact, so you can see which phases are above
     your horizon.
3. **Solar eclipses.** Seen from the Earth's centre, it decides whether the eclipse is partial
   everywhere or total, annular or hybrid somewhere. Seen from your site, it works out:
   - the contacts C1–C4;
   - the magnitude (how much of the Sun's diameter is covered) and obscuration (how much of its
     area);
   - totality or annularity if you are in the path;
   - the Sun's altitude at each contact.

Times are good to well under a minute, which is enough for planning (check an exact timetable
before a total eclipse). Without the internet, the candidates are listed as possible eclipses.
Never look at the Sun without a proper solar filter.

## The eclipse shooting plan

`astroplan shoot --date 2026-08-12 --gear "SCT" --iso 100 --clock-offset +6m17s` works the eclipse
out for your site (offline, astrocore's `sunmoon`; the 2024 eclipse's contacts within seconds of
the published ones) and writes a timed schedule:

- **Solar, partial phases**: a frame every 5 min (`shoot.partial_every_min`) through the solar
  filter. The exposure depends on the filter's density (`--filter-nd`: 5.0 for viewing film,
  3.8–4.0 for photographic film).
- **Total**: the camera's filter off a minute before C2 (`shoot.filter_off_before_s`; your eyes
  keep their glasses until C2) for the diamond ring and Baily's beads; chromosphere and
  prominences; corona brackets from 0.1 to 8 solar radii, as many as fit in totality; the same at
  C3, and the filter back on 15 s after it. **Annular and partial**: the filter never comes off.
- **Lunar**: a frame every 10 min, exposures following how deep the Moon is in the shadow;
  totality bracketed around the brightness you expect (`--danjon`, 0 dark to 4 bright). With a
  gear setup, the longest exposure that stays sharp and the ISO that keeps totality under it.
- **Exposures** come from F. Espenak's eclipse exposure guides: t = f² / (ISO × 2^Q), a
  brightness value Q for each subject, bracketed a stop either side (`shoot.bracket_stops`), as
  shutter speeds a camera has. They are starting points: haze and a low Sun or Moon need more.
- **Camera clock**: with `--clock-offset` (camera minus true time; eclipseproc measures it from
  your eclipse frames) every time is also given as your camera will stamp it.

## The Planner tab (AstroProc)

AstroProc 0.3 starts `astroplan serve` the first time you open the Planner tab and keeps it
running, so every change answers in a fraction of a second. It uses astroplan's settings profile
from the Settings tab (your site and watch list) and your setups from the Gear tab, and restarts by
itself when you change either.

- **Top row**: the night (◀ ▶ and *Tonight*), which gear setups to compare, and *Offline* (no
  downloads).
- **What's up**:
  - whole night, or *At one time* with the slider between sunset and sunrise;
  - tick the kinds of target, set the lowest altitude and how many to list;
  - the table is ranked as in `sky`; the tabs below show the sky map, altitudes through the night,
    the events and full text, and the selected target's details;
  - double-click a target (or *Plan the selected target*) to open it in Target.
- **Target**: type to search (planets, Messier and named objects, comets and asteroids from the
  orbit lists) and press Enter. You get the nights table, the plan text, the best night's
  altitudes, and the field with your setups.
- **Eclipses**: the eclipses ahead, with a chart of each one visible from your site.
- **Framing** (AstroProc 0.10): a target (or *Frame this target* in Target) with the setup the
  mosaic is for, the camera angle (slider), panels, overlap and the sky image's survey. The views
  show every setup over the sky, the chosen one as its camera sees it, the readouts and the panels'
  centres; *Use angle …* sets the angle with the fewest panels.
- **Save to library** in each view runs the ordinary command (`sky`, `plan`, `eclipses`, `frame`) as a
  queued run, so the result is kept in `_processed\_plans\` and shows up in Results.

Without the internet, `sky` uses the last orbit lists and says how old they are. With none at all,
it lists everything except comets and asteroids. If Horizons can't be reached, `plan` works the
target out here instead (planets and the Moon always; comets and asteroids if they are in the
orbit lists) and says so.

## How targets are rated for your gear

* **Deep-sky objects and the Moon**: by how much of the field's short side they fill, from the
  catalogue size. 30–80% is ideal. Larger needs a mosaic (the panel count is estimated), and much
  smaller is lost in the frame. The catalogue size includes faint outer parts (M 42 is 90'), so a
  bright core can look better at a longer focal length than the rating suggests.
* **Planets**: by how many pixels the disc covers, up to what the seeing allows
  (`plan.seeing_arcsec`).
* `plan.txt` gives the best setup's **sampling** under the ranking (the same rules as the framing
  preview's, above), with what to change when it is under- or oversampled; `plan.json` `sampling`.
* **Comets**: by the coma and tail their brightness suggests. A magnitude-3 comet's tail spans
  degrees (wide field), and a magnitude-11 comet is a small coma (long focal length).
* **Asteroids and positions**: points of light, so any setup works; the longer focal length comes
  first.

## Settings

`init-config all.json` writes them all; unknown keys are errors, and keys starting with `_` are
comments.

- `general`: output folder name and Horizons timeout.
- `site`: latitude, longitude, elevation and time zone.
- `gear`: `use` (which of your gear setups to compare; the setups are in the Gear tab).
- `plan`:
  - `targets` (the watch list), `days`, `step_min`, `min_altitude_deg`, `best_nights`;
  - `darkness` (`auto`: civil twilight for the Moon and planets, nautical for comets brighter than
    mag 5, else astronomical);
  - `max_trail_px`, `seeing_arcsec`, `neighbour_deg`, `check_planets`.
- `sky`:
  - `kinds`, `min_altitude_deg`, `step_min`, `session_hours`;
  - `limit`, `per_kind`, `map_labels`;
  - `deepsky_max_mag`, `deepsky_min_size_arcmin`, `comet_max_mag`, `asteroid_max_mag`;
  - `conjunction_deg`, `meteor_min_zhr`, `eclipse_months`.
- `frame`: `survey`, `angle_deg`, `panels`, `overlap_pct`, `margin`, `image_px`, `labels`,
  `timeout_s`, `endpoints`, `fallback`.
- `catalogs`: `refresh_hours`, `comet_max_q_au`, `asteroid_max_h`, `timeout_s`.

## Tests

```powershell
.venv\Scripts\python.exe -m pip install pytest
.venv\Scripts\python.exe -m pytest -q tests
```

- **`tests/test_plan.py`**:
  - the Sun, Moon and altitude maths against known events;
  - target names and the gear ratings;
  - whole plans with a stand-in Horizons: cometproc 0.8's comet plan (a comet 1.5° from
    Aldebaran), Jupiter, and M 42 offline;
  - the command line, the watch list and the JSON events.
- **`tests/test_live.py`**:
  - eclipses from synthetic Sun and Moon tables with known answers (totality's length, umbral
    magnitude, a local partial and total solar eclipse);
  - the candidates finding the real 2025–2027 eclipses;
  - the search with a stand-in Horizons, and offline;
  - the `serve` protocol (hello, sky at a night and at a time, gear, plan, names, errors, quit,
    and old pictures cleaned up).
- **`tests/test_sky.py`**:
  - planet positions against known events (Jupiter, Saturn and Mars oppositions, Venus's greatest
    elongation of 45.4°);
  - Kepler's equation, and ellipse, parabola and hyperbola agreeing at the boundary;
  - magnitude laws;
  - the orbit lists with a stand-in JPL (download, cache, offline);
  - sky lists for 2026-11-04 (the Southern Taurids' peak night, M 31 overhead, Saturn in the
    south, a test comet and Ceres found), a 05:30 list of planets only;
  - meteor shower peaks and Moon phases;
  - `sky` and `update` from the command line;
  - a plan falling back to local positions when Horizons is down.
- **`tests/test_frame.py`**:
  - fields and mosaic panels on the tangent plane at any angle, the panel count for a target, the
    angle with the fewest panels;
  - sampling and size readouts and warnings;
  - a framing over a stand-in sky image (a new angle downloads nothing), offline without one;
  - the camera's view the right way up at 0° and 90° (a stand-in image marked north and east);
  - the command line and the `serve` op.

- **`tests/test_untracked.py`**: the 500 and NPF rules against their formulas by hand (24 mm f/2.8 on
  4.3 um: 9.5 s at the equator, twice that at declination 60°), the command with a gear setup and
  with numbers given directly, and the arguments it refuses.

- **`tests/test_shoot.py`** checks eclipse shooting plans and the aperture requirement.
  The Dallas CLI checks use the site's time zone regardless of the host's time zone.

`_tools\run_all_tests.bat` runs them with every other tool's tests. The tests use stand-ins for
JPL; the real downloads were checked by hand (`update`, and `plan` through Horizons).

## Coming next

- **The field-fill rating as a filter** in the Planner tab ("fits", "needs a mosaic: N panels", "too
  small").

The full list, with ideas still to be agreed, is in the suite's [`ROADMAP.md`](../ROADMAP.md).

## Limitations

* Altitudes are worked out from positions precessed to the date and include the usual
  refraction (10 °C, 1010 hPa: about half a degree at the horizon). Nutation and aberration (under
  a minute of arc) are left out, so they're right for planning, not for pointing a mount. Twilight
  and sunset use the Sun's geometric altitude, as those limits are defined.
* Comet sizes are guessed from brightness, and comet magnitudes from their published magnitude
  law; real comets often differ by a magnitude or more.
* Catalogue sizes of deep-sky objects are their full extent, not the bright part. The interest
  factor prefers Messier and named objects.
* Asteroids fainter than absolute magnitude 11 (most near-Earth asteroids) aren't in the list,
  even during a close pass. `plan --target` works for any of them through Horizons.
* It doesn't know your horizon (trees, houses) or the weather.
* The Moon and planets in the framing preview are maps put on a globe: the size, phase, face and
  orientation are right, but Jupiter's spots (and any planet's weather) aren't tonight's, and
  Solar System Scope's Mercury fills areas never imaged with invented terrain.
* The framing sky images are survey pictures: Pan-STARRS doesn't reach south of −30°, DSS2 is from
  photographic plates (older, coarser and less even in colour), and Mellinger's panorama is about
  36" a pixel. The pictures are for framing, not for measuring. They need the internet the first
  time a field is shown. SkyView's DSS2 fields can show a step where two plates meet, and its
  Mellinger images carry a small credit line in the corner.

## Licence

MIT (the suite's [`LICENSE`](../../LICENSE)). Deep-sky data: OpenNGC by Mattia Verga (CC BY-SA 4.0), bundled with astrocore.
Orbits: JPL Small-Body Database and Horizons (NASA/JPL-Caltech). Meteor showers: International
Meteor Organization. Framing sky images: cut out by SkyView (NASA/GSFC HEASARC) or, as the backup,
CDS's hips2fits ("This research made use of hips2fits, a service provided by CDS"); Pan-STARRS1
Surveys (PS1 Science Consortium); the Digitized Sky Survey (STScI/AURA, Palomar Observatory/Caltech,
UK Schmidt Telescope/AAO), colour by CDS on hips2fits; the Milky Way panorama by Axel Mellinger.
Planet and Moon maps (`astroplan/data/maps/CREDITS.txt`): the Moon from NASA's Scientific
Visualization Studio CGI Moon Kit (LRO LROC, NASA/GSFC/Arizona State University); Jupiter from
PIA07782 (NASA/JPL/Space Science Institute); the others by Solar System Scope (CC BY 4.0), based on
NASA data. The Sun: SDO/HMI (NASA/SDO and the HMI science team) via Helioviewer.
See the suite's `DATA-CREDITS.md`.
