# The planner (astroplan)

The planner answers the questions before a night out: what can I photograph tonight, when is a target
best, which of my gear setups suits it, how will it sit in the frame, and which eclipses are coming. It
works from your site and your gear, and ranks every target for them. It is for anyone deciding what to
point a camera at.

How each part works, with its sources and the tests that check it, is in
[How the planner works](HOW-IT-WORKS.md). The words used here are in the
[glossary](../docs/GLOSSARY.md).

## Before you start

- **Install AstroProc** and let it set up its tools ([Install](../docs/INSTALL.md)).
- **Set your site** in AstroProc's **Site** tab: latitude, longitude, height and time zone [1].
- **Describe your gear** in AstroProc's **Gear** tab: cameras, telescopes and lenses, reducers and
  Barlows, mounts, and setups built from them. The planner compares those setups, and takes gear only
  from there; with no setups, `plan` and `sky` stop and say so [2]. A mount that doesn't track counts
  as a fixed tripod.

## Quick start

**In AstroProc:** open the **Planner** tab. It shows what's up tonight at once, ranked for your gear; see
[The Planner tab](#the-planner-tab).

**From the command line**, in the `_tools/astroplan` folder:

| System | What's up tonight |
|---|---|
| Windows | `.venv\Scripts\python.exe -m astroplan sky --root "D:\Astrophotography"` |
| macOS and Linux | `.venv/bin/python -m astroplan sky --root /data/astro` |

**When it has worked**, the list is in `_processed/_plans/_sky/sky-<night>_<date and time>_v<version>/`,
with `sky.txt` to read and `sky_map.png` showing where everything is.

## What it answers

| Command | What it answers |
|---|---|
| `sky` | **What's up** on a night (`--start`, default tonight) or at one moment (`--time HH:MM`): every target worth photographing that is up, ranked for your gear, with the night's events. |
| `plan --target NAME` | **When to shoot a target**, night by night, and with which setup. Without `--target`, the watch list (`plan.targets`). |
| `frame --target NAME` | **How it sits in the frame:** every setup's field over a colour sky image, with mosaic panels. |
| `eclipses` | **Eclipses ahead** (`--months`, default 24), as seen from your site, with a chart of each. |
| `shoot --date DATE` | **A shooting plan for one eclipse:** what to photograph when, the solar filter off and on, and exposures for your gear. |
| `untracked` | **How long an untracked exposure can be** before the stars trail, by the 500 and NPF rules. |
| `run` | Plans every target on the watch list. |

Targets can be **comets** (`C/2023 A3`, `12P`, `C2020 F3 NEOWISE`), **planets** (`Jupiter`), **the Moon**,
**the Sun**, **asteroids and dwarf planets** (`4 Vesta`, `433 Eros`, `Pluto`), **deep-sky objects** (`M 42`,
`NGC 7000`, `IC 434`, `Andromeda Galaxy`) or a **position** (`83.82,-5.39`: right ascension and declination
in degrees) [3].

### What's up

The sky list holds the planets, the Moon, deep-sky objects, comets and asteroids that are up in the dark
on that night [4]:

- **Deep-sky objects:** every Messier object, every object with a common name, and other NGC and IC
  objects at least `sky.deepsky_min_size_arcmin` across and brighter than `sky.deepsky_max_mag`.
- **Comets and asteroids** from JPL's orbit lists, which are fetched again when they are a day old, so a
  newly found comet appears by itself. Those brighter than `sky.comet_max_mag` or `sky.asteroid_max_mag`
  tonight, and more than 15° from the Sun, are listed.
- **Your watch list** (`plan.targets`), always, marked `*`.
- **The night's events:** the Moon, meteor showers, close pairs of planets, the Moon and bright comets,
  and eclipses.

Each target gets a score, and 100 is the night's best. The score weighs how high the target is during
the best hours of the night, the Moon, how well your best setup frames it, and its brightness and
interest.

### When to shoot a target

`plan` works out, night by night [5]:

- the dark hours the target is above `plan.min_altitude_deg`, how high it gets and which way to look;
- its brightness, size, distances and, for a moving target, its distance from the Sun in the sky;
- the Moon's light and distance;
- **which of your setups suits it best**, and how well each is sampled;
- for a moving target, the longest exposure before it trails, on a tracking mount and on a fixed
  tripod, and how often to re-centre it;
- bright stars nearby, as a place to start pointing.

### How it sits in the frame

`frame` draws every setup's field over a colour image of the sky around the target, at the camera angle
you set [6]:

- **The camera angle** (`--angle`) is where the top of the frame points, in degrees from north through
  east. The thick edge of each field is its top.
- **A mosaic** for the first `--gear` setup: `--panels 3x2` (columns across, rows) or `auto` to cover the
  target, with `--overlap` in percent. The panels' centres are in `mosaic.csv`, and the angle that needs
  the fewest panels is named.
- **Readouts** for each setup: the field, the image scale, the sampling, and the target's size in pixels,
  with a warning when it is too small or too big for the frame.
- **The sky image** comes from NASA's SkyView, or CDS's hips2fits when SkyView has none. `--survey` picks
  the survey. A field is downloaded once and kept; `--offline` uses only what is kept.
- **The Sun, the Moon and the planets** are drawn from real maps on a globe, as seen at that time: their
  size, phase, the face turned to us and the angle of their axis. The Sun is that day's picture from the
  Solar Dynamics Observatory, with a solar-filter warning.

### Eclipses

`eclipses` lists the lunar and solar eclipses ahead: the type, the contact times, how high the Moon or
the Sun is at each, and how much of the Sun is covered from your site [7]. Without the internet,
the possible eclipses are listed without their details. See [how the eclipse search works](HOW-IT-WORKS.md#eclipses)
for the shadow model used in lunar predictions.

`shoot` writes a timed plan for one eclipse, worked out offline [8]:

- **Solar, partial phases:** a frame every 5 minutes through the solar filter, with exposures for the
  filter's density (`--filter-nd`).
- **Total solar:** the camera's filter off a minute before second contact, for the diamond ring and
  Baily's beads; the chromosphere, prominences and corona bracketed; the filter back on 15 seconds after
  third contact. Your eyes keep their eclipse glasses on until second contact.
- **Annular and partial solar:** the filter never comes off.
- **Lunar:** a frame every 10 minutes, with exposures following how deep the Moon is in the Earth's
  shadow, and totality bracketed around the brightness you expect (`--danjon`, 0 dark to 4 bright).
- **Your camera's clock:** with `--clock-offset` (camera minus true time), every time is also given as
  your camera will stamp it.

> **Safety:** never look at the Sun, or point a camera or telescope at it, without a proper solar filter.

### Untracked exposures

Without a tracking mount a star trails once the exposure is long enough. `untracked` gives the two usual
limits, for a setup from the gear file (`--setup NAME`) or for numbers you give (`--focal`, `--fnumber`,
`--pixel-um`) [9]:

| System | Command |
|---|---|
| Windows | `.venv\Scripts\python.exe -m astroplan untracked --focal 24 --fnumber 2.8 --pixel-um 4.3 --dec 40` |
| macOS and Linux | `.venv/bin/python -m astroplan untracked --focal 24 --fnumber 2.8 --pixel-um 4.3 --dec 40` |

- The **500 rule** is 500 divided by the focal length, in seconds. It ignores the camera, so it is a
  rough limit [10].
- The **NPF rule** also uses the aperture and the pixel pitch, (35 x N + 30 x p) / f, with N the
  f-number, p the pixel pitch in micrometres and f the focal length in millimetres, so a fine-pitch camera
  behind a fast lens gets a shorter exposure [10].
- `--dec DEG` is the declination of that part of the sky. A star there moves cos(declination) times as
  fast, so its NPF exposure is that much longer. Without `--dec` the celestial equator is used, which is
  the worst case. The 500 rule does not use the declination [9].

`untracked` writes no files and reads no settings file, so it takes no `--config`: it prints the two
numbers. With `--json` they go in the `run_start` and `run_done` events as `five_hundred_s` and `npf_s`,
and the text goes to stderr [9]. For one particular target, the plan already works out `max_exp_fixed_s`.

## The Planner tab

The first time you open AstroProc's **Planner** tab, it starts the planner and keeps it running, so a
change answers in a fraction of a second [11]. It uses the planner's settings profile from the
Settings tab and your setups from the Gear tab, and starts again when you change either.

- **Top row:** the night, the gear setups to compare, and *Offline* for no downloads.
- **What's up:** the whole night, or one time with the slider. Tick the kinds of target and set the
  lowest altitude. The table is ranked as `sky` ranks it; below it are the sky map, the altitudes through
  the night, the events and the selected target. Double-click a target to plan it.
- **Target:** type a name, with suggestions, for its nights, its plan, the best night's altitudes and
  its field with your setups.
- **Eclipses:** the eclipses ahead, with a chart of each one you can see.
- **Framing:** a target with your setups' fields, the camera angle, the panels and the overlap.
- **Save to library** runs the ordinary command as a queued run, so the result is kept in
  `_processed/_plans` and shows up in Results.

## What it makes

```
<library>/_processed/_plans/
  _sky/sky-<night>[_HHMM]_<date and time>_v<version>/       what's up
    sky.txt, sky.csv, sky.json                              the list, every target, and all of it
    sky_map.png                                             the whole sky: zenith in the middle, north up
    tonight.png                                             the best targets' altitudes through the night
  _eclipses/eclipses-<start>_<date and time>_v<version>/   eclipses ahead, with a chart of each
  _eclipses/shoot-<date>_<date and time>_v<version>/       one eclipse's shooting plan
  <target>/plan-<first night>_<date and time>_v<version>/  one target's nights
    plan.txt, plan.csv, plan.json                           gear ranked, the best nights, every night
    best_night.png, field.png                               the best night's altitudes; the field with your setups
  <target>/frame-<night>_<date and time>_v<version>/       framing preview
    framing.png, camera_<setup>.png                         every setup over the sky; each as its camera sees it
    mosaic.csv, frame.txt, frame.json                       the panels' centres; the readouts and warnings
```

Every list and plan gets a folder of its own, and earlier ones are kept; `--overwrite` reuses the newest.
Downloads are kept in `_processed/_calibration/astroplan/`: JPL Horizons' answers, the orbit lists, and
the sky images.

## Other commands

- **`update`** downloads the comet and asteroid orbit lists now.
- **`serve`** is the live planner behind the Planner tab.
- **`init-config FILE`** writes every setting with its default.

Exit codes: 0 ok; 1 nothing to plan (an empty watch list); 2 bad arguments, an unknown target or no
site; 4 a target failed, or `update` couldn't reach JPL.

## Options

The options of `sky`, written from the tool's own help:

<!-- options sky: start -->
| Option | What it does |
|---|---|
| `--root DIR` | Photo library (the list goes to its _processed\_plans\_sky\ folder) |
| `--start YYYY-MM-DD` | The night (default: tonight) |
| `--time HH:MM` | What's up at this local time (after midnight counts as the same night); default: the whole night |
| `--site LAT,LON[,ELEV_M]` | Observing site (west negative) |
| `--site-name NAME` | Use this saved site (a name from AstroProc's Site tab) for this run, over the locked one |
| `--kind {planet,moon,deep sky,comet,asteroid}` | List only this kind of target (repeatable; default sky.kinds) |
| `--limit LIMIT` | How many targets sky.txt lists (default sky.limit) |
| `--min-alt MIN_ALT` | Lowest altitude that counts (default sky.min_altitude_deg) |
| `--gear NAME` | Compare only this gear setup, by its name (repeatable; from the shared gear file) |
| `--offline` | Don't download the orbit lists, use the last copy |
| `--out DIR` | Folder for the list |
| `--config FILE` | JSON settings file |
| `--json` | JSON-lines events on stdout |
| `--overwrite` | Write into the newest sky folder instead of a new one |
| `--set SECTION.KEY=VALUE` | Change one setting (repeatable; the value is JSON, else text) |
<!-- options sky: end -->

The options of `plan`:

<!-- options plan: start -->
| Option | What it does |
|---|---|
| `--root DIR` | Photo library (plans go to its _processed\_plans\ folder) |
| `--target NAME` | A target: "C/2023 A3", "Jupiter", "Moon", "4 Vesta", "M 42", "NGC 7000" or RA,Dec (repeatable; default: the watch list plan.targets) |
| `--designation NAME` | The same as --target (cometproc plan's option) (repeatable) |
| `--start YYYY-MM-DD` | First night (default: tonight) |
| `--days DAYS` | Nights to plan (default plan.days) |
| `--site LAT,LON[,ELEV_M]` | Observing site (west negative) |
| `--site-name NAME` | Use this saved site (a name from AstroProc's Site tab) for this run, over the locked one |
| `--gear NAME` | Compare only this gear setup, by its name (repeatable; from the shared gear file) |
| `--out DIR` | Folder for the plan (one target only) |
| `--config FILE` | JSON settings file |
| `--json` | JSON-lines events on stdout |
| `--overwrite` | Write into the target's newest plan folder instead of a new one |
| `--set SECTION.KEY=VALUE` | Change one setting (repeatable; the value is JSON, else text) |
<!-- options plan: end -->

## Settings

Every setting, with its default, written from the tool itself. Change one with `--set SECTION.KEY=VALUE`,
in a settings file (`init-config FILE` writes one with every default), or in AstroProc's **Settings** tab.
`astroplan_settings.json` in the tool's folder is a profile that AstroProc lists. A site given there,
with `--site` or with `--site-name`, replaces the Site tab's for the planner.

<!-- settings: start -->
**`general`**

| Setting | Default | What it does |
|---|---|---|
| `general.output_dirname` | `"_processed"` | Results folder in the photo library (plans go to its _plans\ folder) |
| `general.timeout_s` | `30` | Wait this long for JPL Horizons (s) |

**`site`**

| Setting | Default | What it does |
|---|---|---|
| `site.latitude` | `null` | Observing site, degrees north (south is negative) |
| `site.name` | `""` | A saved site (AstroProc's Site tab) to use for this run; "" = automatic |
| `site.longitude` | `null` | Degrees east (west is negative) |
| `site.elevation_m` | `0.0` | Height above sea level (m) |
| `site.timezone` | `"local"` | Times in the plans: "local" (this computer's), an IANA name such as "America/New_York", or a fixed offset such as "UTC-5" |

**`gear`**

| Setting | Default | What it does |
|---|---|---|
| `gear.use` | `[]` | Which of your gear setups to compare (names); empty = all of them |

**`plan`**

| Setting | Default | What it does |
|---|---|---|
| `plan.targets` | `[]` | Watch list: the targets `run` plans, e.g. ["C/2023 A3", "M 42", "Jupiter"] |
| `plan.days` | `14` | Nights to plan |
| `plan.step_min` | `20` | Time step through each night |
| `plan.min_altitude_deg` | `20` | A target counts as observable above this |
| `plan.darkness` | `"auto"` | "astronomical" (Sun below -18), "nautical" (-12), "civil" (-6); "auto": civil for the Moon and planets, nautical for comets brighter than magnitude 5, else astronomical. Choices: `"auto"`, `"astronomical"`, `"nautical"`, `"civil"`. |
| `plan.max_trail_px` | `1.5` | Longest exposure of a moving target: it may move this much against the stars... |
| `plan.seeing_arcsec` | `3.0` | ... or half the seeing, whichever is more |
| `plan.neighbour_deg` | `5` | List bright stars and planets within this distance (at least 2.5 fields) |
| `plan.check_planets` | `true` | Ask Horizons for the planets too (bright neighbours) |
| `plan.best_nights` | `3` | How many nights plan.txt describes |

**`sky`**

| Setting | Default | What it does |
|---|---|---|
| `sky.kinds` | `["planet", "moon", "deep sky", "comet", "asteroid"]` | Which kinds of target to list |
| `sky.min_altitude_deg` | `20` | A target counts as up above this |
| `sky.step_min` | `15` | Time step through the night |
| `sky.session_hours` | `3` | A night is rated by a target's best this-many hours (height x Moon) |
| `sky.limit` | `40` | How many targets sky.txt lists (sky.csv has all that are up) |
| `sky.per_kind` | `6` | ... and how many of each kind in its 'By kind' lines |
| `sky.map_labels` | `25` | How many of the best targets sky_map.png marks |
| `sky.deepsky_max_mag` | `10.0` | NGC/IC objects brighter than this (and big enough) are listed; every Messier and named object is listed anyway |
| `sky.deepsky_min_size_arcmin` | `3.0` | ... and at least this large |
| `sky.comet_max_mag` | `13.0` | Comets brighter than this tonight are listed |
| `sky.asteroid_max_mag` | `11.0` | Asteroids brighter than this tonight are listed |
| `sky.conjunction_deg` | `3.0` | Planets, the Moon and bright comets closer than this are a close pair |
| `sky.meteor_min_zhr` | `5` | Meteor showers with at least this ZHR are listed |
| `sky.eclipse_months` | `12` | List lunar and solar eclipses this many months ahead (0 = none; worked out with JPL Horizons, cached) |

**`shoot`**

| Setting | Default | What it does |
|---|---|---|
| `shoot.iso` | `100` | ISO for the exposures |
| `shoot.f_ratio` | `null` | Focal ratio; None = the gear setup's focal length / aperture |
| `shoot.filter_nd` | `5.0` | The solar filter's optical density (5.0 for viewing film; 3.8-4.0 photo film) |
| `shoot.bracket_stops` | `1` | Whole stops either side of each exposure |
| `shoot.fastest_shutter_s` | `0.00025` | The camera's fastest shutter (1/4000 s) |
| `shoot.clock_offset` | `""` | The camera clock against true time, e.g. "+6m17s" (camera fast) or "-45s" |
| `shoot.setup_min` | `15` | Set up this long before the eclipse begins (min) |
| `shoot.partial_every_min` | `5` | A partial-phase frame every this many minutes |
| `shoot.lunar_every_min` | `10` | A lunar eclipse frame every this many minutes |
| `shoot.filter_off_before_s` | `60` | Total eclipse: the camera's filter comes off this long before C2 (s) |
| `shoot.filter_on_after_s` | `15` | ... and goes back on this long after C3 (s) |
| `shoot.edge_s` | `10` | Totality: chromosphere and prominences this long after C2 / before C3 (s) |
| `shoot.frame_overhead_s` | `1.0` | Time between frames of a bracket (s), for fitting brackets into totality |
| `shoot.danjon` | `2` | Expected brightness of a total lunar eclipse, Danjon L (0 dark - 4 bright). Choices: `0`, `1`, `2`, `3`, `4`. |
| `shoot.max_trail_px` | `1.5` | Lunar eclipse: longest exposure lets the Moon move this many pixels |

**`frame`**

| Setting | Default | What it does |
|---|---|---|
| `frame.survey` | `"auto"` | Sky image: "auto" (DSS2 colour for most fields, Mellinger's panorama from 8 deg), or one of "panstarrs" (hips2fits only), "dss", "mellinger". Choices: `"auto"`, `"panstarrs"`, `"dss"`, `"mellinger"`. |
| `frame.angle_deg` | `0.0` | Camera angle: where the top of the frame points, degrees from north through east (0: north up; 90: east up) |
| `frame.panels` | `"1x1"` | Mosaic of the chosen setup: columns x rows ("3x2"), or "auto" to cover the target's catalogue size |
| `frame.overlap_pct` | `15` | Mosaic panels overlap by this share of a panel |
| `frame.margin` | `1.3` | The sky image reaches this many times past the largest field |
| `frame.image_px` | `1200` | The sky image's size to download (pixels on a side) |
| `frame.labels` | `true` | Circle and name catalogue objects and bright stars (checks orientation) |
| `frame.timeout_s` | `60` | Wait this long for the sky image (s) |
| `frame.endpoints` | `[]` | Hips2fits servers (the backup) to try in turn; empty = CDS's two |
| `frame.fallback` | `true` | NASA's SkyView is asked first; when it gives no image, try CDS's hips2fits |

**`catalogs`**

| Setting | Default | What it does |
|---|---|---|
| `catalogs.refresh_hours` | `24` | Download the lists again when they are older than this |
| `catalogs.comet_max_q_au` | `8.0` | Comets with perihelion inside this distance (with a magnitude law) |
| `catalogs.asteroid_max_h` | `11.0` | Asteroids and dwarf planets brighter than this absolute magnitude H |
| `catalogs.timeout_s` | `60` | Wait this long for JPL (s) |
<!-- settings: end -->

## Limits

- **Accurate for planning, not for pointing a mount:** altitudes include the usual refraction, but leave
  out nutation and aberration, which are under a minute of arc [12].
- **Comets** are often a magnitude or more off their published brightness law, and their size is guessed
  from their brightness.
- **Deep-sky sizes** are the full extent in the catalogue, not the bright part; M 42 is listed at 90′.
- **Faint asteroids:** those fainter than absolute magnitude 11 aren't in the sky list, even during a
  close pass. `plan --target` works for any of them through Horizons.
- **Your horizon and the weather** aren't known: trees, houses and clouds aren't in the plan.
- **The planets' maps** in the framing preview show the right size, phase and face, but not tonight's
  weather or spots.
- **The sky images** are survey pictures for framing, not for measuring. They need the internet the
  first time a field is shown.

## Tests

From the `_tools/astroplan` folder:

| System | Command |
|---|---|
| Windows | `.venv\Scripts\python.exe -m pytest -q tests` |
| macOS and Linux | `.venv/bin/python -m pytest -q tests` |

The tests use stand-ins for JPL's services, so they need no internet. The real downloads were checked
by hand.

## Credits

The deep-sky catalogue is OpenNGC, and the orbits are from JPL's Small-Body Database and Horizons. The
meteor showers are from the International Meteor Organization. The sky images are from SkyView and
hips2fits and the surveys behind them, and the planet and Moon maps from NASA missions and Solar System
Scope. The full credits, with their
licences, are in [`DATA-CREDITS.md`](../../DATA-CREDITS.md) and `astroplan/data/maps/CREDITS.txt`.

## References

1. Tests: [`astroplan/tests/test_plan.py, test_site_from_the_shared_site_file`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/tests/test_plan.py#L363); [`astroplan/tests/test_plan.py, test_plan_needs_site`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/tests/test_plan.py#L264).
2. Code: [`astroplan/gear.py, all_setups`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/astroplan/gear.py#L86). Test: [`astroplan/tests/test_plan.py, test_shared_gear_file`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/tests/test_plan.py#L206).
3. Code: [`astroplan/targets.py, resolve`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/astroplan/targets.py#L68). Test: [`astroplan/tests/test_plan.py, test_resolve`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/tests/test_plan.py#L67).
4. Code: [`astroplan/whatsup.py, run_sky`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/astroplan/whatsup.py#L348) and [`astroplan/catalogs.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/astroplan/catalogs.py). Tests: [`astroplan/tests/test_sky.py, test_sky_night`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/tests/test_sky.py#L154); [`astroplan/tests/test_sky.py, test_orbit_lists_update_cache_and_parse`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/tests/test_sky.py#L111).
5. Code: [`astroplan/plan.py, run_plan`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/astroplan/plan.py#L233). Tests: [`astroplan/tests/test_plan.py, test_comet_plan_end_to_end`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/tests/test_plan.py#L238); [`astroplan/tests/test_plan.py, test_deep_sky_plan_offline`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/tests/test_plan.py#L269).
6. Code: [`astroplan/framing.py, run_frame`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/astroplan/framing.py#L423) and [`astroplan/discs.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/astroplan/discs.py). Tests: [`astroplan/tests/test_frame.py, test_run_frame_over_a_sky_image`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/tests/test_frame.py#L129); [`astroplan/tests/test_frame.py, test_moon_map_faces_us_and_is_lit_toward_the_sun`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/tests/test_frame.py#L267).
7. Code: [`astroplan/eclipses.py, find`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/astroplan/eclipses.py#L227). Tests: [`astroplan/tests/test_live.py, test_candidates_find_known_eclipses`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/tests/test_live.py#L96); [`astroplan/tests/test_live.py, test_find_with_stand_in_and_offline`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/tests/test_live.py#L127).
8. Code: [`astroplan/shoot.py, make_plan`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/astroplan/shoot.py#L382). Tests: [`astroplan/tests/test_shoot.py, test_total_2024_dallas`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/tests/test_shoot.py#L95); [`astroplan/tests/test_shoot.py, test_annular_2023_albuquerque_keeps_the_filter_on`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/tests/test_shoot.py#L126).
9. Code: [`astroplan/untracked.py, npf`](https://github.com/mayersjd/AstroProc/blob/d55c4142ac129599c8da34bee800e27155507c3e/_tools/astroplan/astroplan/untracked.py#L28) and [`five_hundred`](https://github.com/mayersjd/AstroProc/blob/d55c4142ac129599c8da34bee800e27155507c3e/_tools/astroplan/astroplan/untracked.py#L22). Tests: [`astroplan/tests/test_untracked.py, test_npf_matches_the_worked_example`](https://github.com/mayersjd/AstroProc/blob/d55c4142ac129599c8da34bee800e27155507c3e/_tools/astroplan/tests/test_untracked.py#L24); [`astroplan/tests/test_untracked.py, test_npf_at_a_declination_divides_by_cos`](https://github.com/mayersjd/AstroProc/blob/d55c4142ac129599c8da34bee800e27155507c3e/_tools/astroplan/tests/test_untracked.py#L30); [`astroplan/tests/test_untracked.py, test_cli_prints_both_rules`](https://github.com/mayersjd/AstroProc/blob/d55c4142ac129599c8da34bee800e27155507c3e/_tools/astroplan/tests/test_untracked.py#L58).
10. A. D. Price (2017), "The NPF Rule: A Formula for Sharp Star Photos Every Time", PetaPixel, [petapixel.com/2017/04/07/npf-rule-formula-sharp-star-photos-every-time](https://petapixel.com/2017/04/07/npf-rule-formula-sharp-star-photos-every-time): the 500 rule, and the NPF rule (35 x aperture + 30 x pixel pitch) / focal length.
11. Code: [`astroplan/serve.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/astroplan/serve.py). Test: [`astroplan/tests/test_live.py, test_serve_protocol`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/tests/test_live.py#L160).
12. Code: [`astroplan/sky.py, refraction`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/astroplan/sky.py#L58). Test: [`astroplan/tests/test_sky.py, test_refraction`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/tests/test_sky.py#L279).
