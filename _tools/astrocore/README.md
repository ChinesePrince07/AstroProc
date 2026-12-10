# astrocore: the code the tools share

astrocore holds the code that more than one AstroProc tool needs, so that each piece exists once and an
improvement reaches every tool that uses it. It has no command of its own: each tool finds it beside
itself in `_tools` and imports it. This page is for anyone changing the tools.

astrocore's methods are explained, with their sources and the tests that check them, on the
*how it works* pages of the tools that use them; the table below says which.
[How planetary processing works](../planetproc/HOW-IT-WORKS.md) and
[How deep-sky processing works](../deepskyproc/HOW-IT-WORKS.md) cover most of the stacking and finishing.

## How a tool finds it

- **No setup of its own.** Each tool's `.venv` already has the packages astrocore uses: numpy, SciPy,
  rawpy, Pillow and OpenCV, with exifread optional [1].
- **Where it is looked for:** next to the tool's folder in `_tools`, then in the folder that the
  `ASTROCORE_PATH` environment variable names, then an installed copy [2].
- **The version check:** each tool calls `astrocore.require(tool, minimum)`. It compares the major, minor
  and patch numbers, so a minimum of `1.1.1` rejects `1.1.0`, and `1.1` means `1.1.0` [3]. When a
  tool starts to need a newer astrocore, raise its minimum in the four places
  [CONTRIBUTING](../../CONTRIBUTING.md) lists.

## What's in it

The *Used by* column names the tools that use a module, directly or through another astrocore module.

**Frames and files**

| Module | What it does | Used by |
|---|---|---|
| `frames` | Camera raw files and their metadata, the 2×2 superpixel, and each frame's sky, noise and stars | the frame tools |
| `readers` | FITS, JPEG, TIFF, PNG and video files, registered with `readers.install()` | the frame tools |
| `exifcache` | A cache of the files' metadata | deepskyproc, cometproc |
| `sessions` | The shared `_processed` layout, nights, and run folders stamped with time and version | every tool |
| `workers` | Process pools that set up every worker alike, on Windows too | every tool that uses workers |
| `resources` | Free memory, worker counts, and stacking in bands of rows for large sensors | the stacking tools |

**Gear and site**

| Module | What it does | Used by |
|---|---|---|
| `gear` | The shared gear file, with each setup's focal length, focal ratio, image scale and field. It also says which setup took a capture (`match`, `pick_by_scale`), and holds the built-in list of gear (`data/gear_db.json`). | every tool, and the window's Gear tab |
| `gearframes` | The gear check for tools that work on single frames | deepskyproc, cometproc, eclipseproc |
| `site` | The shared site file, and which site a run uses | every tool, and the window's Site tab |

**Calibration, stacking and finishing (deep sky and comets)**

| Module | What it does | Used by |
|---|---|---|
| `inventory` | Sorting frames into lights, darks, flats and bias, light groups, the calibration plan, contact sheets | deepskyproc, cometproc |
| `calibrate`, `calib_library` | Master bias, darks and flats, dark scaling, and the calibration library | deepskyproc, cometproc |
| `calcheck` | Checking flats and dust against the lights | every tool that uses flats |
| `stars` | Finding and matching stars, transforms, aperture photometry | deepskyproc, cometproc |
| `stack` | The two-pass stack with outlier rejection, fixed-pattern removal and masked trails | deepskyproc, cometproc |
| `trails` | Finding satellite, plane and meteor trails | deepskyproc, cometproc |
| `finish`, `starcolour`, `render`, `skycolour` | Gradient removal, colour, noise reduction, stretches, star colours and size, the faint sky's colour, writing files | deepskyproc, cometproc |
| `platesolve`, `gaia`, `photocolour` | Plate solving with ASTAP, Gaia stars, and colour from them | deepskyproc, cometproc |
| `skycat`, `chart` | The NGC, IC and Messier catalogue, and charts of solved pictures | deepskyproc, astroplan |

**Lucky imaging, the Sun and the Moon**

| Module | What it does | Used by |
|---|---|---|
| `lucky` | Registration, the lucky-imaging stacker, sharpening and restoration, flats for video, the frame sources, the Sun and Moon pipeline, orientation, colour from filters | planetproc, solarproc, lunarproc |
| `disks` | The Sun's and the Moon's discs, at any phase, and the Sun's limb darkening | eclipseproc, solarproc, lunarproc |
| `mosaic` | Panels registered, solved, matched and blended into a mosaic | solarproc, lunarproc |
| `scales` | Stacks at different image scales combined | planetproc |
| `planets` | The planets' sizes, poles and approximate positions, offline | planetproc, astroplan |

**Ephemerides and sky images**

| Module | What it does | Used by |
|---|---|---|
| `sunmoon` | The Sun and the Moon offline, eclipses and their contacts, the discs' angles, ΔT | eclipseproc, solarproc, lunarproc, astroplan |
| `horizons` | JPL Horizons: tables for any body, cached | cometproc, planetproc, astroplan |
| `skyimage` | Colour sky images around a position, from SkyView and hips2fits | astroplan |

**Reports and the shared interface**

| Module | What it does | Used by |
|---|---|---|
| `health` | The session health report: what happened during a night or a capture | every processing tool |
| `advisor` | The capture advice: what to change next time | every processing tool, astroplan |
| `history` | The optics history across nights, and a change flagged | deepskyproc, cometproc, the window |
| `events`, `clitools`, `choose` | `--json` events, the shared commands (`info`, `init-config`), and `list` with `--only` | every tool |
| `defaults`, `settings`, `values` | The shared settings, config files, and reading numbers safely | every tool |
| `standin` | Stand-in programs for tests, on every system | the tests |

`gear.py` and `history.py` use the standard library only, so the AstroProc window can load them on their
own, outside the package.

## Adding a file format

Formats plug in by file extension:

```python
from astrocore import frames, sessions
frames.register_reader([".xyz"], mosaic=read_xyz_mosaic, exif=read_xyz_metadata)
sessions.register_file_source(extra_frames)   # fn(folder, found, limit, exclude) -> list of paths
```

`readers.install()` does this for FITS, JPEG, TIFF, PNG and video [4]. A worker process started
fresh, as Windows always does, has none of these registrations. So a set-up of your own that registers
readers should call `frames.note_installer(<that function>)`, as `readers.install()` does, and
`workers.pool()` then runs it again in every worker [5]. Start worker processes with
`workers.pool()`, never a plain `ProcessPoolExecutor`.

A tool sets its name with `astrocore.set_program("<tool>")`; the name is used for events and the
`PROGRAM` key of FITS files.

## Tests

From the `_tools` folder:

| System | Command |
|---|---|
| Windows | `deepskyproc\.venv\Scripts\python.exe -m pytest -q astrocore\tests` |
| macOS and Linux | `deepskyproc/.venv/bin/python -m pytest -q astrocore/tests` |

astrocore has no `.venv` of its own, so its tests borrow a tool's [6];
`python run_all_tests.py --only astrocore` does the same. Every tool's own tests run on astrocore too.

## Licence

MIT: see the suite's [`LICENSE`](../../LICENSE). The object catalogue `data/openngc.csv.gz` is OpenNGC by
Mattia Verga, under CC BY-SA 4.0 (`data/OPENNGC-LICENSE.txt`); see
[`DATA-CREDITS.md`](../../DATA-CREDITS.md).

## References

1. Code: [`astrocore/requirements.txt`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/requirements.txt) and [`astrocore/pyproject.toml`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/pyproject.toml).
2. Code: [`deepskyproc/__init__.py, where astrocore is looked for`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/deepskyproc/deepskyproc/__init__.py#L13). Test: [`astrocore/tests/test_bootstrap.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/tests/test_bootstrap.py).
3. Code: [`astrocore/__init__.py, require`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/__init__.py#L38). Test: [`astrocore/tests/test_bootstrap.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/tests/test_bootstrap.py).
4. Code: [`astrocore/readers.py, install`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/readers.py#L428). Test: [`astrocore/tests/test_readers.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/tests/test_readers.py).
5. Code: [`astrocore/workers.py, pool`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/workers.py#L15). Test: [`astrocore/tests/test_spawned_workers.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/tests/test_spawned_workers.py).
6. Code: [`run_all_tests.py, BORROW`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/run_all_tests.py#L109).
