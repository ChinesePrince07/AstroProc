"""The lucky-imaging core: what planetproc, solarproc and lunarproc share.

align    sub-pixel registration (upsampled-DFT phase correlation, partially whitened; high-passed
         for surface detail) and the colour channels' offset (rgb_shift)
imgutil  small image helpers: debayering, luminance, robust noise, gradient energy, the target mask,
         hot pixels
stack    the stacker: FrameSet and Pool (several captures as one), frame preparation, the sensor's
         fixed pattern, the keep share, multi-point alignment with its warp field, the split
         alignment, Bayer drizzle, the half-stack noise image and its noise floor; close-ups of the
         Sun or Moon with no whole disc in them (FrameSet.surface, extract_surface; 0.19)
flats    flats for video: master flats and flat-darks from calibration videos (the two greens
         sharing one scale, as astrocore's calibration), matched to a capture by session, and
         divided into every frame by prepare (FrameSet.flat; 0.21)
sources  the frame sources: SER, raw AVI, video, JPEG/TIFF/PNG sequences, camera raw files and FITS,
         `open_source` choosing by extension, `describe` (moved from planetproc, with raw and FITS new; 0.24)
sharpen  the blur measured at the limb, the radial sharpening filter weighted by signal-to-noise,
         the limb hold (planetproc's reference finish)
captures finding and grouping the captures (videos; raw, FITS and image bursts; FITS cubes; calibration
         by folder name, SharpCap's frame type or IMAGETYP; mosaics of close-ups) and the catalogue
         files
calib    darks, bias, hot pixels and flats built from the catalogue's calibration captures, cached
gearcheck the capture's gear setup and its header check, and the check from the Sun's or the Moon's
         measured disc against the ephemeris
orient   celestial north from the disc's drift or the camera's angle, the body's north from its axis,
         rotation
lightpath the processing path from the setup's filter, or a guess from the picture's colour
runs     capture run folders and session.json
synthetic synthetic Sun and Moon captures for tests and checks
disctool the Sun and Moon tools' pipeline: the scan and process stages, mosaics and colour sets, and
         pieces of a finish
disccli  the Sun and Moon tools' commands: list, scan/process/run, file
lrgb     colour from a mono camera: colour filters named, colour sets grouped, channels registered
         and combined
colour   a colour stack's colour: channels aligned, balanced, colour noise smoothed, saturation raised
         (the "mineral Moon")
restore  restoration from measurements: signal-to-noise per scale, the blur from the spectrum, the
         diffraction limit, the Wiener filter and its local weights, the halo, dispersion smear
         (planetproc's faithful finish)

imgutil.frame_kind tells a whole disc from a close-up; stack.extract_disc is Stage A for a
whole disc of the Sun or the Moon at any phase. Finding the target in each frame (the
crops a FrameSet holds) stays with each tool: planetproc
follows a small planet in a black field; so does what is particular to the target (planetproc: the
planets' balance curves, colour and hand-made references).
Needs numpy and OpenCV.
"""
