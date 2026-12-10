# Glossary

The words AstroProc's guides use, in plain terms.

## Your photos

**Photo library**: The folder that holds your astro photos and videos, on any drive. You choose it in AstroProc's
settings. The tools only read it, and write their results into its `_processed` folder.

**Frame**: One exposure: one photo, or one picture of a video.

**Light frame**, or **light**: A frame of the sky, as opposed to a calibration frame.

**Capture**: Planets, the Sun and the Moon: one video, or one burst of still photos taken one after another.

**Burst**: Still photos taken in quick succession, which a tool treats as one capture.

**Session**, or **night**: The frames of one object taken on one night, or of one eclipse.

**Raw file**: The camera's own file, before any processing: `.CR2`, `.CR3`, `.NEF`, `.ARW`, `.DNG` and the like.

**FITS**: The file format of astronomy cameras and programs. It holds the picture and a header that says how
it was taken [1].

**SER**: A video format for planetary cameras. It keeps every frame without compression, with a time for each [2].

## Calibration

**Calibration**: Taking out of each frame what the camera and the optics added: the camera's own signal, and the
shadows of dust and the darkening at the corners [3].

**Dark frame**, or **dark**: A frame taken with the lens or telescope covered, with the same exposure and temperature as the
lights. It records the camera's own signal, including hot pixels [3].

**Bias frame**: The shortest possible exposure with the lens covered: the camera's base level.

**Flat frame**, or **flat**: A frame of an evenly lit surface, through the same optics. It records dust shadows and the darkening
towards the corners (vignetting), so they can be divided out [3].

**Dark flat**: A dark with the same exposure as the flats.

**Master**: Many darks, flats or bias frames averaged into one, to lower their noise.

**Calibration library**: A folder named `Cameras` at the top of your photo library, for darks, flats and bias frames that
several nights share.

## Processing

**Stage**: One step of a tool's run, such as *calibrate* or *stack*. A run goes through the stages in order.

**Review point**: A stage after which a run pauses, so you can check what the tool found, then press **Continue**.

**Gear check**: A pause when the photos don't match the gear setup a tool would use.

**Stack**, **stacking**: Aligning many frames and averaging them into one picture. Noise falls and faint detail shows [3].

**Lucky imaging**: For planets, the Sun and the Moon: taking many short frames, keeping the sharpest moments the air
allows, and stacking those [4].

**Alignment point**: A small area of a planet, the Sun or the Moon that is aligned on its own, because the air bends
each part of the picture differently [4].

**Linear**: A picture whose brightness is still in proportion to the light that fell on the camera. It looks
dark, but it is what you want for finishing in another program.

**Stretch**: Brightening a linear picture so that faint detail shows, without burning out the bright parts.

**Finish**: The last stage: the stretch, the colour, the sharpening and the noise reduction that make the
pictures to show.

**HDR**: High dynamic range: a picture that shows both the brightest and the faintest parts, such as an
eclipse's inner and outer corona, or a nebula's core and its edges.

**Plate solve**: Working out exactly where in the sky a picture points, by matching its stars to a catalogue.
The tools use the free program **ASTAP** for it, when it's installed [5].

**Photometric colour**: Colour balanced so that the stars come out the colours a star catalogue (Gaia) says they are [6].

**Worker**: One of several processes a tool runs at the same time to go faster. What a worker does differs by
tool: the Run tab's **Workers** box says what it means for the selected tool [7].

**Run folder**: The folder one run writes, named with the date and time of the run and the tool's version, such as
`2026-01-15_processed-20261210-1132_v1.0.7`. A new run always makes a new folder [8].

## Gear and site

**Gear setup**, or **setup**: A camera together with a telescope or lens, and any reducer, Barlow lens or filter, as you use them.
You describe them in the **Gear** tab.

**Focal length**, **focal ratio**: The focal length of the optics, in millimetres, and that length divided by the aperture: f/5, f/10.

**Image scale**: How much sky one pixel covers, in arcseconds. It follows from the pixel size and the focal length,
and the tools measure it from the photos to check your setup [3][9].

**Barlow lens**, **reducer**: Optics that lengthen or shorten the focal length.

**Dithering**: Moving the telescope a little between frames, so that the camera's own patterns fall in different
places on the sky and average out in the stack.

**Site**: Where you observe from: latitude, longitude and height. You set it in the **Site** tab.

**Ephemeris**: Where the Sun, the Moon, the planets or a comet are in the sky at a given time. The tools compute it,
or ask NASA/JPL's **Horizons** service [10].

## The program

**Python environment**, or **`.venv`**: A private copy of Python and the libraries one tool needs, in a `.venv` folder inside the tool's
folder. Setup makes one for each tool.

**uv**: The small program the setup uses to download Python and the libraries [11].

**Check setup**: AstroProc's check of everything a run depends on. `doctor.bat` and `doctor.sh` run the same check.

## References

1. W. D. Pence, L. Chiappetti, C. G. Page, R. A. Shaw and E. Stobie (2010), "Definition of the Flexible Image Transport System (FITS), version 3.0", *Astronomy & Astrophysics* 524, A42, [doi:10.1051/0004-6361/201015362](https://doi.org/10.1051/0004-6361/201015362).
2. H. Wilkens and G. Hahn (2014), [*SER format description, version 3*](https://grischa-hahn.hier-im-netz.de/astro/ser/SER%20Doc%20V3b.pdf). AstroProc's reader: [`astrocore/readers.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/astrocore/readers.py).
3. R. Berry and J. Burnell (2005), *The Handbook of Astronomical Image Processing*, 2nd edition, Willmann-Bell, ISBN 978-0-943396-82-8: image formation, signal and noise, summing images, and dark and flat frames.
4. D. L. Fried (1978), "Probability of getting a lucky short-exposure image through turbulence", *Journal of the Optical Society of America* 68(12), 1651-1658. AstroProc's lucky-imaging stacker: [`astrocore/lucky/stack.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/astrocore/lucky/stack.py).
5. D. Lang, D. W. Hogg, K. Mierle, M. Blanton and S. Roweis (2010), "Astrometry.net: blind astrometric calibration of arbitrary astronomical images", *The Astronomical Journal*, [arXiv:0910.2233](https://arxiv.org/abs/0910.2233), for the method. ASTAP: H. Kleijn, <https://www.hnsky.org/astap.htm>. AstroProc's use of it: [`astrocore/platesolve.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/astrocore/platesolve.py).
6. Gaia Collaboration, A. Vallenari et al. (2023), "Gaia Data Release 3: summary of the content and survey properties", *Astronomy & Astrophysics* 674, A1, [doi:10.1051/0004-6361/202243940](https://doi.org/10.1051/0004-6361/202243940). AstroProc's colour calibration: [`astrocore/photocolour.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/astrocore/photocolour.py).
7. [`astrogui/ui/run_panel.py`, `workers_tip`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrogui/astrogui/ui/run_panel.py); test, [`astrogui/tests/grey_check.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrogui/tests/grey_check.py).
8. Code: [`astrocore/sessions.py`, `plan_run_folder`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/astrocore/sessions.py#L386-L389). Test: [`astrocore/tests/test_run_folders.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/tests/test_run_folders.py#L20).
9. AstroProc's image-scale check against the gear: [`astrocore/gearframes.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/astrocore/gearframes.py) and, for planets, the Sun and the Moon, [`astrocore/lucky/gearcheck.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/astrocore/lucky/gearcheck.py); tests, [`deepskyproc/tests/gear_check.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/deepskyproc/tests/gear_check.py) and [`planetproc/tests/test_planet_gear.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/planetproc/tests/test_planet_gear.py).
10. J. D. Giorgini, D. K. Yeomans, A. B. Chamberlin et al. (1996), "JPL's On-Line Solar System Data Service", [NASA Technical Reports Server 20060036597](https://ntrs.nasa.gov/citations/20060036597); and NASA/JPL, [*Horizons System*](https://ssd.jpl.nasa.gov/horizons/). AstroProc's use of it: [`astrocore/horizons.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/astrocore/horizons.py#L15-L16).
11. Astral, [*uv*](https://docs.astral.sh/uv).
