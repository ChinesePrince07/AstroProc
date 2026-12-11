# Data and software credits

AstroProc stands on other people's data and software. This page says what the suite bundles, what
it downloads while it runs, and which outside programs and libraries it uses. The suite's own code
is MIT licensed (see [`LICENSE`](LICENSE)); the items below keep their own terms.

## Bundled in this repository

| What | Where | Credit and terms |
|---|---|---|
| **OpenNGC**, the NGC and IC catalogue (with its addendum), compacted | `_tools/astrocore/astrocore/data/openngc.csv.gz` | Mattia Verga, <https://github.com/mattiaverga/OpenNGC>, DOI 10.21938/y.1ejWUD_MQ6b_eDFoVbbw. Licence: Creative Commons Attribution-ShareAlike 4.0 (CC BY-SA 4.0). The licence text and credit travel with the file in `_tools/astrocore/astrocore/data/OPENNGC-LICENSE.txt`. The ShareAlike condition applies to the catalogue data, not to the suite's code. |
| **Gear database**: cameras, lenses, telescopes, filters and accessories with their published specifications | `_tools/astrocore/astrocore/data/gear_db.json` | Compiled from manufacturers' published specifications; each entry names its source and whether it was verified. Corrections are welcome. |
| **Planetary colours** (planetproc) | built into planetproc (`faithful.py`) | Each planet's geometric albedos in the Johnson-Cousins bands, from Mallama, Krobusek and Pavlov (2017), and the bands' effective wavelengths, from Mallama and Hilton (2018); both under *Methods and published values* below. |
| **Planetary detail curves** (planetproc's faithful finish) | built into planetproc (`faithful.py`) | Measured from Hubble's OPAL maps (Jupiter, Saturn, Uranus, Neptune) and the MGS TES albedo map (Mars); see *Downloaded while the tools run* below. The maps themselves are not included. |
| **Maps of the Moon and the planets** for astroplan's framing preview | `_tools/astroplan/astroplan/data/maps` (listed in its `CREDITS.txt`) | The **Moon**: NASA's Scientific Visualization Studio, CGI Moon Kit (<https://svs.gsfc.nasa.gov/4720>), from the LRO LROC WAC colour mosaic (NASA/GSFC/Arizona State University). **Jupiter**: PIA07782, Cassini's best maps of Jupiter (NASA/JPL/Space Science Institute). **Mercury, Venus, Mars, Saturn and its rings, Uranus, Neptune**: Solar System Scope (<https://www.solarsystemscope.com/textures/>), based on NASA imagery and elevation data, Creative Commons Attribution 4.0 International; resized. |
| **The sample library and the user guide's pictures** | `_tools/sample_data/library`, `_tools/docs/images` | Synthetic, made by the suite's own scripts (`make_sample_data.py`, `make_guide_images.py`); MIT, like the code. |
| **The sample comet's sky** | `_tools/sample_data/comet_neowise_sky.json` | C/2020 F3 (NEOWISE)'s track from NASA/JPL's Horizons system (<https://ssd.jpl.nasa.gov/horizons>), and 131 stars around it from ESA's Gaia DR3 through VizieR (catalogue I/355/gaiadr3; credits below). |
| **Sun and Moon ephemerides for the 2025 March 14 lunar eclipse** | `_tools/astroplan/tests/data/lunar-eclipse-2025-03-14.csv` | Geocentric positions and distances from [NASA/JPL Horizons](https://ssd.jpl.nasa.gov/horizons), sampled every five minutes from 03:45 to 10:15 UTC. The test compares its result with [Fred Espenak's eclipse chart for NASA/GSFC](https://eclipse.gsfc.nasa.gov/LEplot/LEplot2001/LE2025Mar14T.pdf). |
| **cometproc's test crops** | `_tools/cometproc/tests/data` | Small crops of the author's own frames; MIT, like the code. |

## Downloaded while the tools run

Nothing here is bundled. The tools ask for it when a run needs it and keep a local cache, so a
field or an orbit is downloaded once.

- **Gaia DR3 stars**, through the VizieR service (catalogue I/355/gaiadr3), for photometric star
  colours and magnitude zero points.
  This work has made use of data from the European Space Agency (ESA) mission
  [Gaia](https://www.cosmos.esa.int/gaia), processed by the Gaia Data Processing and Analysis
  Consortium ([DPAC](https://www.cosmos.esa.int/web/gaia/dpac/consortium)). The Gaia G and BP-RP to
  Johnson V conversion follows Riello et al. (2021). VizieR: Ochsenbein, Bauer and Marcout (2000),
  A&AS 143, 23; the tools use the CDS mirrors, including the Harvard (CfA) one.
- **Orbits and ephemerides** from NASA/JPL: the Small-Body Database (comets and asteroids, used by
  astroplan and cometproc) and Horizons (positions of moving targets, cross-checks of the Sun and
  Moon). <https://ssd.jpl.nasa.gov>.
- **Sky survey images for astroplan's framing preview**, cut out by NASA's **SkyView** (below) or, as
  the backup, CDS's **hips2fits** service
  (<https://alasky.cds.unistra.fr/hips-image-services/hips2fits>): this research made use of
  hips2fits, a service provided by CDS, Strasbourg, France. The surveys:
  - **Pan-STARRS1 DR1** colour (z, z+g, g): the Pan-STARRS1 Surveys (PS1) and the PS1 public science
    archive were made possible through contributions by the Institute for Astronomy, the University
    of Hawaii, the Pan-STARRS Project Office, the Max-Planck Society and its participating
    institutes, and their partners (Chambers et al. 2016, arXiv:1612.05560); colour HiPS by CDS.
  - **DSS2 colour**: the Digitized Sky Surveys were produced at the Space Telescope Science Institute
    under U.S. Government grant NAG W-2166, from photographic data of the Oschin Schmidt Telescope
    (Palomar Observatory, Caltech) and the UK Schmidt Telescope (Royal Observatory Edinburgh, then
    the Anglo-Australian Observatory); colour composition by CDS.
  - **Mellinger colour panorama**: Axel Mellinger, "A Color All-Sky Panorama Image of the Milky Way",
    PASP 121, 1180 (2009); free for non-commercial use. HiPS by CDS.

  SkyView's fields (DSS2 red and blue plates, or Mellinger's R, G and B bands, merged into colour by
  astrocore) come from **SkyView**
  (<https://skyview.gsfc.nasa.gov>), developed under the auspices of the High Energy Astrophysics
  Science Archive Research Center (HEASARC) at NASA's Goddard Space Flight Center.
- **The Sun's picture of the day** in astroplan's framing preview: SDO/HMI continuum images (courtesy
  of NASA/SDO and the AIA, EVE and HMI science teams), through Helioviewer (<https://helioviewer.org>).
- **Hubble OPAL maps**, only when you remake planetproc's colour curves with `tools/opal_maps.py`
  (about 750 MB). This work used data acquired from the NASA/ESA HST Space Telescope, associated
  with the OPAL program (PI: Simon, GO13937), and archived by the Space Telescope Science
  Institute, which is operated by the Association of Universities for Research in Astronomy, Inc.,
  under NASA contract NAS 5-26555. All maps are available at <http://dx.doi.org/10.17909/T9G593>.
  Mars: MGS TES bolometric albedo map, USGS Astrogeology Science Center.

## Methods and published values

- Jean Meeus, *Astronomical Algorithms*: the Sun and Moon positions, precession, the Sun's rotation
  elements and the Moon's libration are written from it and checked against its worked examples.
- Anthony Mallama, Bruce Krobusek and Hristo Pavlov (2017), "Comprehensive wide-band magnitudes and
  albedos for the planets, with applications to exo-planets and Planet Nine", *Icarus* 282, 19-33,
  doi:10.1016/j.icarus.2016.09.023, arXiv:1609.05048: the planets' geometric albedos (Table 7),
  which set planetproc's planet colours.
- Anthony Mallama and James L. Hilton (2018), "Computing apparent planetary magnitudes for The
  Astronomical Almanac", *Astronomy and Computing* 25, 10, arXiv:1808.01973: the effective
  wavelengths of the photometric bands (Table 9), used with the albedos above.
- The meteor-shower calendar in astroplan: the International Meteor Organization's calendar of
  showers (<https://www.imo.net>), taken from Wikipedia's *List of meteor showers* (2026 values;
  Wikipedia's text is licensed CC BY-SA 4.0). Only the facts are used: active dates, peak (solar longitude), radiant, speed and rate (ZHR).
- Fred Espenak's eclipse photography guides (NASA Goddard): the exposure values behind
  `astroplan shoot`.
- Eclipse contact times are checked against published tables for the 2024-04-08 total eclipse.

## Programs the tools can use (not included)

- **ASTAP**, the plate solver, by Han Kleijn, <https://www.hnsky.org/astap.htm>. deepskyproc and
  cometproc call it if it is installed; its star databases are separate downloads.
- **GraXpert**, <https://github.com/Steffenhir/GraXpert>, its background extraction and noise
  reduction are used by deepskyproc's finish when it is installed.

## Python libraries

The setup scripts install these from PyPI into each tool's own environment. They are not part of
this repository and each keeps its own licence: NumPy, SciPy, OpenCV (`opencv-python-headless`),
Pillow, rawpy (LibRaw), ExifRead, imageio-ffmpeg (FFmpeg), PySide6 (Qt for Python, AstroProc's
window), tzdata, truststore and certifi (the system's and Mozilla's certificates, for the online
services). Python itself is fetched with [uv](https://docs.astral.sh/uv) by the one-click
setup. The tests also use pytest.

If you spot a source that should be credited and is not, please open an issue.
