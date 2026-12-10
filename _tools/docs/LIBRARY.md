# Library folders

Your **photo library** is one folder that holds your astro photos and videos, on any drive. The tools
only read it, and write their results into a `_processed` folder inside it. They find their own
photos by the names of the folders the photos are in. This page gives each tool's rules.

Some rules hold for every tool:

- **Folders whose names start with `_`** are never searched. That keeps `_processed` and other
  results out, and you can use it to hide a folder [1].
- **Dates** come from the photos' own times, or from a date in a folder name, written `2026-01-15`
  (or with `_` or `.` between the numbers) [2]. Each tool's section says which comes first.
- **You can point a tool at one folder inside the library**, such as one object or one night. The
  results then still go into the library's `_processed` folder, once it exists [3].

## Deep-sky objects

Deep-sky processing takes a folder whose name **starts with a catalogue name and number**:

```
M42 - Orion Nebula/
NGC 7000/
IC 434 Horsehead/
Sh2-155/
```

The catalogues it knows are M, NGC, IC, Sh2, C (Caldwell), B, LDN, LBN, vdB, Mel, Cr, Abell, Arp,
UGC and PGC [4]. The object's folder can be anywhere in the library. Everything under it belongs to
that object, in any subfolders you like [5].

- **Nights** are found from each photo's time, so you don't need a folder per night. A night runs
  from noon to noon on the camera's clock. A photo without a time takes the date in its folder's name [6].
- **Darks, flats and bias frames** can go inside the object's folder. The tool sorts each frame from
  the frame itself, and folder names such as `Darks`, `Flats`, `Bias` or `Dark Flats` help it. Frames
  you reuse across nights can go in a **calibration library**: a folder named `Cameras` at the top of
  the photo library, with the same subfolder names [7].
- **Some names are never deep-sky objects**, even when they match: comets (`C2020 F3`), and names with
  "eclipse", "moon", "lunar", "sun", "planet", "Jupiter", "Saturn", "Mars" or "Venus" [8].
- **Folders never searched for objects**: names with "manual", "process", "edit", "export", "final" or
  "backup", and folders named `temp` or `tmp` [9]. Those usually hold your own processing.

**Other folder names:** to use a folder whose name is not a catalogue name, such as `Night Sky`,
add it to the setting `general.target_include` in the Settings tab. To treat every folder at the
top of the library as an object, set `general.target_mode` to `any` [10].

## Planets, the Sun and the Moon

Planetary, solar and lunar processing take any folder **with the target's name in its path** [11]:

| Tool | Names it looks for |
|---|---|
| Planetary processing | Mercury, Venus, Mars, Jupiter, Saturn, Uranus, Neptune |
| Solar processing | Sun, Solar, Sonne, Soleil |
| Lunar processing | Moon, Lunar, Luna, Mond, Lune |

The name must be a word of the folder name: `Jupiter`, `Jupiter 2026` and `2026 Jupiter run` all
count, but `Jupiterish` doesn't [12]. It can be any folder on the way to the files, so all of these work:

```
Jupiter/2026-01-10/capture.ser
Planets/Jupiter/capture.ser
2026-01-10 Jupiter/capture.ser
```

A name only in the **file** name is not enough when you process a whole library:
`Imaging/2026-01-10/Jupiter_0300.ser` is not found [13]. To process such a file, use the tool's **Process
one capture file** (the `file` command), which also reads the file name [14].

- **The date** is the one in a folder name on the path, else the capture's own time (in UTC) [15].
- **A capture** is one video, or a burst of still photos taken one after another (each within 8 s of
  the one before). Planetary processing needs at least 8 photos in a burst [16].
- **Darks, flats and bias frames** go in a folder named `Darks`, `Flats`, `Bias` or `Dark Flats` near
  the captures, or in the `Cameras` calibration library at the top. A video can also say what it is
  in its own header [17].
- **Other programs' folders** are skipped: names starting with `pipp_`, `AS_P`, `RS_` or `WJ_`, and
  `logs` and `Temp` [18].
- **The results** go into `_processed`, in the same folders as the capture:
  `_processed/Jupiter/2026-01-10/<capture>_processed-<date and time>_v<version>/` [19].

## Eclipses

Eclipse processing finds an eclipse in two ways:

- **By name**: a folder whose name contains "eclipse" and holds raw photos is a solar eclipse.
- **By date**: a folder whose photos were taken during a solar eclipse, and show the Sun, is one too,
  whatever its name. So is a folder of photos taken during a lunar eclipse [20].

The photos can be in the folder itself, or in subfolders named like calibration folders (`Lights`,
`Darks`, `Flats`, `Bias`). The results go into `_processed/Solar Eclipse/<date>…` or
`_processed/Lunar Eclipse/<date>…`, whatever the folder is called [21].

## Comets

Comet processing takes a folder whose name **starts with the comet's designation**, or contains the
word "comet" [22]:

```
C2020 F3 NEOWISE/
C-2023 A3 Tsuchinshan-ATLAS/
12P Pons-Brooks/
Comet Hale-Bopp/
```

Names with "eclipse", "moon", "lunar", "Jupiter", "Saturn", "Mars" or "Venus" are never comets [22].
Darks, flats and bias frames follow the deep-sky rules above.

## Target planning

Target planning doesn't read your photos. It saves its plans in `_processed/_plans` [23].

## References

Each claim on this page is about AstroProc's own behaviour; the links are to the code that does it and,
where there is one, the test that checks it.

1. Code: [`astrocore/lucky/captures.py`, `_skip_dir`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/astrocore/lucky/captures.py#L55-L58) and [`astrocore/sessions.py`, `_skip_dir`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/astrocore/sessions.py#L107-L109). Test: [`planetproc/tests/test_scan_underscore_dirs.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/planetproc/tests/test_scan_underscore_dirs.py#L22).
2. [`astrocore/lucky/captures.py`, `_DATE`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/astrocore/lucky/captures.py#L108) and [`astrocore/sessions.py`, `date_from_name`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/astrocore/sessions.py#L218).
3. [`astrocore/sessions.py`, `library_root`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/astrocore/sessions.py#L208-L215) and [`astrocore/lucky/captures.py`, `library_root`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/astrocore/lucky/captures.py#L123-L126).
4. Code: [`astrocore/defaults.py`, `target_match`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/astrocore/defaults.py#L19). Test: [`deepskyproc/tests/unit_check.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/deepskyproc/tests/unit_check.py#L102).
5. [`astrocore/sessions.py`, `find_targets`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/astrocore/sessions.py#L177-L207); the same test as [4].
6. [`astrocore/frames.py`, `night_of`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/astrocore/frames.py#L68-L74), [`astrocore/defaults.py`, `night_split_hour`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/astrocore/defaults.py#L34) and [`astrocore/sessions.py`, `split_nights`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/astrocore/sessions.py#L235-L242).
7. Sorting each frame: [`astrocore/defaults.py`, the inventory's thresholds](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/astrocore/defaults.py#L42-L45); folder names: [`astrocore/calib_library.py`, `kind_from_text`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/astrocore/calib_library.py#L32-L43); the calibration library: [`astrocore/defaults.py`, `calibration_dirs`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/astrocore/defaults.py#L30).
8. [`astrocore/defaults.py`, `target_exclude`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/astrocore/defaults.py#L25-L26).
9. [`astrocore/defaults.py`, `skip_folders`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/astrocore/defaults.py#L27-L29).
10. [`astrocore/defaults.py`, `target_mode` and `target_include`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/astrocore/defaults.py#L23-L24); tested with `any` in [`deepskyproc/tests/unit_check.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/deepskyproc/tests/unit_check.py#L102).
11. The names: [`planetproc/config.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/planetproc/planetproc/config.py#L26), [`solarproc/config.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/solarproc/solarproc/config.py#L22) and [`lunarproc/config.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/lunarproc/lunarproc/config.py#L22). The search: [`astrocore/lucky/captures.py`, `detect_target`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/astrocore/lucky/captures.py#L71-L77).
12. [`astrocore/lucky/captures.py`, `word_in`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/astrocore/lucky/captures.py#L67-L68).
13. Test: [`planetproc/tests/test_list_empty.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/planetproc/tests/test_list_empty.py#L25).
14. [`planetproc/cli.py`, the `file` command's `--planet`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/planetproc/planetproc/cli.py#L193).
15. [`astrocore/lucky/captures.py`, `capture_date`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/astrocore/lucky/captures.py#L111-L120).
16. [`planetproc/config.py`, `burst`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/planetproc/planetproc/config.py#L39-L40).
17. [`astrocore/lucky/captures.py`, `CAL_NAMES`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/astrocore/lucky/captures.py#L42-L45), `cal_type_of` and [`frame_type_kind`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/astrocore/lucky/captures.py#L89).
18. [`planetproc/config.py`, `skip_dirs`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/planetproc/planetproc/config.py#L28); solarproc and lunarproc have the same list.
19. [`astrocore/lucky/captures.py`, the capture's output folder](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/astrocore/lucky/captures.py#L395).
20. [`eclipseproc/sessions.py`, how sessions are found](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/eclipseproc/eclipseproc/sessions.py#L9-L17).
21. [`eclipseproc/sessions.py`, the results folder](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/eclipseproc/eclipseproc/sessions.py#L378).
22. [`cometproc/config.py`, `target_match` and `target_exclude`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/cometproc/cometproc/config.py#L39-L41).
23. [`astroplan/cli.py`, `--root`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astroplan/astroplan/cli.py#L24).
