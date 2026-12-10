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
it was taken.

**SER**: A video format for planetary cameras. It keeps every frame without compression.

## Calibration

**Calibration**: Taking out of each frame what the camera and the optics added: the camera's own signal, and the
shadows of dust and the darkening at the corners.

**Dark frame**, or **dark**: A frame taken with the lens or telescope covered, with the same exposure and temperature as the
lights. It records the camera's own signal, including hot pixels.

**Bias frame**: The shortest possible exposure with the lens covered: the camera's base level.

**Flat frame**, or **flat**: A frame of an evenly lit surface, through the same optics. It records dust shadows and the darkening
towards the corners (vignetting), so they can be divided out.

**Dark flat**: A dark with the same exposure as the flats.

**Master**: Many darks, flats or bias frames averaged into one, to lower their noise.

**Calibration library**: A folder named `Cameras` at the top of your photo library, for darks, flats and bias frames that
several nights share.

## Processing

**Stage**: One step of a tool's run, such as *calibrate* or *stack*. A run goes through the stages in order.

**Review point**: A stage after which a run pauses, so you can check what the tool found, then press **Continue**.

**Gear check**: A pause when the photos don't match the gear setup a tool would use.

**Stack**, **stacking**: Aligning many frames and averaging them into one picture. Noise falls and faint detail shows.

**Lucky imaging**: For planets, the Sun and the Moon: taking many short frames, keeping the sharpest moments the air
allows, and stacking those.

**Alignment point**: A small area of a planet, the Sun or the Moon that is aligned on its own, because the air bends
each part of the picture differently.

**Linear**: A picture whose brightness is still in proportion to the light that fell on the camera. It looks
dark, but it is what you want for finishing in another program.

**Stretch**: Brightening a linear picture so that faint detail shows, without burning out the bright parts.

**Finish**: The last stage: the stretch, the colour, the sharpening and the noise reduction that make the
pictures to show.

**HDR**: High dynamic range: a picture that shows both the brightest and the faintest parts, such as an
eclipse's inner and outer corona, or a nebula's core and its edges.

**Plate solve**: Working out exactly where in the sky a picture points, by matching its stars to a catalogue.
The tools use the free program **ASTAP** for it, when it's installed.

**Photometric colour**: Colour balanced so that the stars come out the colours a star catalogue (Gaia) says they are.

**Worker**: One of several processes a tool runs at the same time to go faster. What a worker does differs by
tool: the Run tab's **Workers** box says what it means for the selected tool.

**Run folder**: The folder one run writes, named with the date and time of the run and the tool's version, such as
`2026-01-15_processed-20261210-1132_v1.0.7`. A new run always makes a new folder.

## Gear and site

**Gear setup**, or **setup**: A camera together with a telescope or lens, and any reducer, Barlow lens or filter, as you use them.
You describe them in the **Gear** tab.

**Focal length**, **focal ratio**: The focal length of the optics, in millimetres, and that length divided by the aperture: f/5, f/10.

**Image scale**: How much sky one pixel covers, in arcseconds. It follows from the pixel size and the focal length,
and the tools measure it from the photos to check your setup.

**Barlow lens**, **reducer**: Optics that lengthen or shorten the focal length.

**Dithering**: Moving the telescope a little between frames, so that the camera's own patterns fall in different
places on the sky and average out in the stack.

**Site**: Where you observe from: latitude, longitude and height. You set it in the **Site** tab.

**Ephemeris**: Where the Sun, the Moon, the planets or a comet are in the sky at a given time. The tools compute it,
or ask NASA/JPL's **Horizons** service.

## The program

**Python environment**, or **`.venv`**: A private copy of Python and the libraries one tool needs, in a `.venv` folder inside the tool's
folder. Setup makes one for each tool.

**uv**: The small program the setup uses to download Python and the libraries.

**Check setup**: AstroProc's check of everything a run depends on. `doctor.bat` and `doctor.sh` run the same check.
