# Library folders

Your **photo library** is one folder that holds your astro photos and videos, on any drive. The tools
only read it, and write their results into a `_processed` folder inside it. They find their own
photos by the names of the folders the photos are in. This page gives each tool's rules.

Some rules hold for every tool:

- **Folders whose names start with `_`** are never searched. That keeps `_processed` and other
  results out, and you can use it to hide a folder.
- **Dates** come from the photos' own times, or from a date in a folder name, written `2026-01-15`
  (or with `_` or `.` between the numbers). Each tool's section says which comes first.
- **You can point a tool at one folder inside the library**, such as one object or one night. The
  results then still go into the library's `_processed` folder, once it exists.

## Deep-sky objects

Deep-sky processing takes a folder whose name **starts with a catalogue name and number**:

```
M42 - Orion Nebula/
NGC 7000/
IC 434 Horsehead/
Sh2-155/
```

The catalogues it knows are M, NGC, IC, Sh2, C (Caldwell), B, LDN, LBN, vdB, Mel, Cr, Abell, Arp,
UGC and PGC. The object's folder can be anywhere in the library. Everything under it belongs to that
object, in any subfolders you like.

- **Nights** are found from each photo's time, so you don't need a folder per night. A night runs
  from noon to noon on the camera's clock. A photo without a time takes the date in its folder's name.
- **Darks, flats and bias frames** can go inside the object's folder. The tool sorts each frame from
  the frame itself, and folder names such as `Darks`, `Flats`, `Bias` or `Dark Flats` help it. Frames
  you reuse across nights can go in a **calibration library**: a folder named `Cameras` at the top of
  the photo library, with the same subfolder names.
- **Some names are never deep-sky objects**, even when they match: comets (`C2020 F3`), and names with
  "eclipse", "moon", "lunar", "sun", "planet", "Jupiter", "Saturn", "Mars" or "Venus".
- **Folders never searched for objects**: names with "manual", "process", "edit", "export", "final" or
  "backup", and folders named `temp` or `tmp`. Those usually hold your own processing.

**Other folder names:** to use a folder whose name is not a catalogue name, such as `Night Sky`,
add it to the setting `general.target_include` in the Settings tab. To treat every folder at the
top of the library as an object, set `general.target_mode` to `any`.

## Planets, the Sun and the Moon

Planetary, solar and lunar processing take any folder **with the target's name in its path**:

| Tool | Names it looks for |
|---|---|
| Planetary processing | Mercury, Venus, Mars, Jupiter, Saturn, Uranus, Neptune |
| Solar processing | Sun, Solar, Sonne, Soleil |
| Lunar processing | Moon, Lunar, Luna, Mond, Lune |

The name must be a word of the folder name: `Jupiter`, `Jupiter 2026` and `2026 Jupiter run` all
count, but `Jupiterish` doesn't. It can be any folder on the way to the files, so all of these work:

```
Jupiter/2026-01-10/capture.ser
Planets/Jupiter/capture.ser
2026-01-10 Jupiter/capture.ser
```

A name only in the **file** name is not enough when you process a whole library:
`Imaging/2026-01-10/Jupiter_0300.ser` is not found. To process such a file, use the tool's **Process
one capture file** (the `file` command), which also reads the file name.

- **The date** is the one in a folder name on the path, else the capture's own time (in UTC).
- **A capture** is one video, or a burst of still photos taken one after another (each within 8 s of
  the one before). Planetary processing needs at least 8 photos in a burst.
- **Darks, flats and bias frames** go in a folder named `Darks`, `Flats`, `Bias` or `Dark Flats` near
  the captures, or in the `Cameras` calibration library at the top. A video can also say what it is
  in its own header.
- **Other programs' folders** are skipped: names starting with `pipp_`, `AS_P`, `RS_` or `WJ_`, and
  `logs` and `Temp`.
- **The results** go into `_processed`, in the same folders as the capture:
  `_processed/Jupiter/2026-01-10/<capture>_processed-<date and time>_v<version>/`.

## Eclipses

Eclipse processing finds an eclipse in two ways:

- **By name**: a folder whose name contains "eclipse" and holds raw photos is a solar eclipse.
- **By date**: a folder whose photos were taken during a solar eclipse, and show the Sun, is one too,
  whatever its name. So is a folder of photos taken during a lunar eclipse.

The photos can be in the folder itself, or in subfolders named like calibration folders (`Lights`,
`Darks`, `Flats`, `Bias`). The results go into `_processed/Solar Eclipse/<date>…` or
`_processed/Lunar Eclipse/<date>…`, whatever the folder is called.

## Comets

Comet processing takes a folder whose name **starts with the comet's designation**, or contains the
word "comet":

```
C2020 F3 NEOWISE/
C-2023 A3 Tsuchinshan-ATLAS/
12P Pons-Brooks/
Comet Hale-Bopp/
```

Names with "eclipse", "moon", "lunar" or a planet's name are never comets. Darks, flats and bias
frames follow the deep-sky rules above.

## Target planning

Target planning doesn't read your photos. It saves its plans in `_processed/_plans`.
