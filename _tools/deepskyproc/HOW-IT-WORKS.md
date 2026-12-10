# How deep-sky processing works

This page explains the methods behind [deep-sky processing](README.md): what each step does, why it
is done that way, where the method comes from, and which test checks it. It is for readers who want
to know how far to trust a result, and for contributors. You don't need it to use the tool.

The words it uses are in the [glossary](../docs/GLOSSARY.md). The settings it names are listed, with
their defaults, in the guide's [Settings](README.md#settings). Most of the code lives in astrocore,
which comet processing shares.

Most checks quoted here come from `tests/synthetic_check.py`. It renders two nights of a synthetic
nebula at 300 mm whose every star, colour, drift and defect is known, and runs the real command line on
them [1].

## Sorting and grading frames

Each frame is measured at reduced size: its stars, their size and roundness, the sky level and the
noise [2]. A folder named like `bias`, `dark` or `flat` sets the class. Otherwise the frame's
own numbers decide [3]:

- **Light:** at least 12 stars, or at least 3 stars with bright structure, such as a nebula's core in a
  short exposure.
- **Flat:** starless, lit at least 5 times above its noise, exposed for 5 s or less.
- **Bias:** starless, 1/1000 s or shorter. **Dark:** any other starless frame.

A starless frame taken between two lights with the same settings is a light under cloud [4].
A "dark" brighter in the middle than in the corners by more than `inventory.dark_max_lit_adu` (0.3 ADU)
caught light through the optics, and is rejected [5]. The test checks both: two frames are
rejected for their reasons, and darks that leaked light are rejected [6][7].

Lights of one optics, ISO and exposure (within 15 %) form a **light group**. Each frame is graded
against its group's medians [8]. It is rejected when:

- its stars are 1.5 times larger;
- they are elongated beyond 1.6, or 1.3 times the group's usual, whichever is larger;
- it has under half the stars;
- its sky is 2.5 times brighter. The test rejects a trailed frame and a cloudy one [6].

A frame taken before noon belongs to the night that began the evening before [9].

**Why.** A library holds frames from many nights and programs, often with nothing in their names to say
what they are, so the frames are sorted by their own content. A frame's stars are the plainest sign of
a light, and a dark or bias has none. A leaky dark is rejected because subtracting it would take real
sky away in the optics' vignetting pattern. Grading against the group's own medians, not fixed limits,
works for any camera, focal length and sky. The common alternative is a fixed quality score with a
user-set cut-off, as stacking programs such as Siril offer [10]; it needs a number chosen per
setup. The four limits are judgements.

## Calibration

### Which calibration frames

Each light group gets a bias of the same camera and ISO, and a dark of the same ISO and exposure
(within 15 %). The night's own frames come first, then the calibration library, nearest in date. A
set of fewer than `calibrate.min_dark_frames` (5) loses to a larger set scaled to the exposure. With
no dark of that exposure, the bias plus dark current scaled from the nearest exposure is used
[11]. The test checks the night's own darks for one group and a scaled dark for another
[12].

**Flats** are chosen by how well each candidate explains the lights' own vignetting: the lights' median
sky divided by the flat should leave only a smooth plane. "No flat" is scored too. Among flats that fit
about as well as the best (within 15 %), the one nearest in date wins [13]. The test's library
holds a decoy flat closer in date that fits worse, and the matching flat is chosen [14].

**Why darks this way.** Dark current grows with exposure time, so a dark of another exposure can be
scaled once the bias is taken out [15]. A master from one or two frames carries their noise into
every light, and stacking can't average it away, because every light gets the same master; a scaled,
larger set has less [15]. The minimum of 5 frames is a judgement.

**Why flats by fit, not by date alone.** Dust moves and a flat from another session can leave dust
shadows; the usual rule is "the flat from the same night" [15]. But a flat can be badly exposed or
taken with a different setup. Scoring candidates on the lights' own vignetting picks the flat that
fits, and the date only breaks ties.

### Masters and hot pixels

Masters are sigma-clipped means, made in two streaming passes from at most 64 frames
[16]. Masters from the library are built once, named by a hash of their inputs, and shared by
every night that uses them [17]. Hot pixels come from the dark, or from the median of the
lights when there is no dark, and are replaced by their same-colour neighbours [18].

**Why.** A clipped mean keeps most of a mean's lower noise while dropping a cosmic-ray hit or a stray
bright frame; a median is the common alternative and is noisier for the same frames [15]. A hot
pixel is replaced rather than subtracted because its dark signal is also noisier than its
neighbours' [15].

### Dark optimisation

With `calibrate.dark_optimise` on, each light gets the bias plus k times the dark current, with k fitted
to that light's own pattern of warm and hot pixels [19]. The test makes the second night 1.5 times
warmer than the library darks; the fitted k must come out between 1.35 and 1.65 [20].

**Why.** Dark current doubles for every few degrees of sensor temperature, and an uncooled DSLR warms
and cools through a night [15]. A dark taken at another temperature leaves warm pixels over- or
under-subtracted. Fitting k to each light follows the temperature. The alternative, darks matched by
temperature, needs a cooled camera or a temperature for every frame, which a DSLR doesn't record.

## Stacking

### Registration

Each calibrated light's stars are measured at half resolution. The reference is the sharpest frame
among those with plenty of stars [21]. Each frame is matched to it by triangles of bright stars,
whose shapes don't change under shift, rotation or scale; matching triangles vote for star pairs, and
RANSAC picks the pairs that agree [22]. All matched stars then give the frame's shift, rotation and
a small change of scale, by least squares [23]. The test compares each frame's transform with the
true one at three points of the frame: the error must stay under 0.15 px [24].

**Why.** The frames of a night drift, rotate a little and change scale slightly with refraction and
focus. Triangle matching finds the transform without knowing it in advance, from star lists alone; it
is the method of Groth and of Valdes and colleagues [25]. RANSAC keeps wrong pairs, such as two
stars mistaken for each other, from pulling the fit [26]. The common alternative,
cross-correlating the whole frame, finds a shift but not a rotation, and a bright nebula or a gradient
pulls it.

### Brightness, weights and rejection

Each frame's brightness is matched to the reference by the median flux ratio of matched stars, and its
sky level by an offset per colour [21]. Frames are weighted by one over their noise squared
[27].

The stack is made in two streaming passes, so memory doesn't grow with the frame count. The first pass
makes each pixel's weighted mean and spread. The second compares each frame's value with the mean and
spread of the **other** frames. It leaves the value out when it lies beyond a Student's t limit, set to
reject as rarely as a `stack.clip_sigma` (3) sigma clip would on Gaussian noise [28]. A stack of fewer than
`stack.min_clip_frames` (5) frames isn't clipped [28]. The test keeps rejection to under 1 % of good
pixels, and reaches at least three quarters of the noise reduction the frame count allows
[29][30].

Saturated pixels (raw level at least 0.85 of clipping) and the area outside the flat's usable field are
left out of each frame, so the stack stays linear [21].

**Why.** Weighting by inverse variance gives the least noise for independent measurements [31]. A
plain sigma clip compares a value with a mean and spread that include it. In a small stack, one outlier
can then never lie more than (N − 1)/√N sigma out, 2.3 sigma for 7 frames, so a 3-sigma clip never
fires [28]. Leaving the frame out of its own mean and spread, and using Student's t for the few
frames left, rejects satellite trails even in small stacks at the same false-rejection rate as a sigma
clip on many frames. Common alternatives are a median, which is noisier [15], and winsorized or
linear-fit clipping, which Siril offers [10].

### Satellite and plane trails

Each calibrated frame is searched for straight streaks while it is measured. The smooth sky and the
stars are taken out, and a probabilistic Hough transform finds line pieces. Each line is then checked
along its whole length against the sky beside it [32][33]. A streak at the same place in several
frames is a feature of the sky or the sensor and is kept. With `stack.trails` on `mask` (the default),
each trail's pixels are left out of their frame before both passes [32]. The tests remove a trail
from stacks of 11, 6 and 3 frames: on the trail, the stack must match the sky beside it within 3 noise
levels. They also find no trail on the night that has none [34][35][36].

**Why.** The clip removes a trail only in a stack large enough to clip, and two frames with trails over
the same sky pull the mean up. Masking each trail before stacking removes it at any frame count. The
Hough transform is the standard way to find straight lines in an image [33].

### The fixed sensor pattern

When the frames moved on the sensor by at least 20 px or 4 star widths, whichever is larger, whatever stays put on the sensor is measured from
the lights themselves and subtracted from each frame. Up to `stack.pattern_frames` (24) frames are
registered into a sky model; the sky is mapped back onto each frame and taken away; a robust mean of
what is left at each sensor pixel is the pattern [37]. The test adds pixel offsets and a dust
shadow to drifting frames: the pattern found must correlate with the truth above 0.6 [38].

**Why.** Warm pixels, dark residues and dust shadows that the flat missed stay at one place on the
sensor. When frames drift the same way all night without dithering, stacking smears that pattern into
streaks, often called walking noise. Dithering between exposures prevents it [15]; this step repairs
nights that weren't dithered. Stars and the nebula move with the sky, so they cancel out of the pattern.

### Row banding

A DSLR reads each sensor row with a small offset of its own. With `stack.deband_frames` on, each
calibrated frame's rows are measured per colour, on the frame less its smooth sky, with the stars left
out, in eighths of the row. The row-to-row part is taken away when it clearly exceeds the noise
[39]. The test adds row offsets to a synthetic frame: the rows must spread less than 0.4 times as much
afterwards, with the sky's level and gradient kept, and a clean frame must be left untouched
[40].

**Why.** Averaged over frames, row offsets mostly cancel, unless the frames drifted along the rows
without dithering. Then each sky row sits on the same sensor row in every frame and the banding adds up
to streaks. Removing it per frame, before stacking, stops that.

### Large sensors

When even one stacking worker wouldn't fit in memory with the whole frame, each light group is stacked
in bands of rows (`stack.bands`, `auto`). The result is the same as stacking the frame whole, which the
test checks [41].

## Combining the nights

All nights' stacks of a target and optics, with `use` set to `yes`, are combined into one image
[42]:

1. **Aligned** to the stack with the most total exposure, by rotation, shift and scale, so frames with
   and without a focal reducer line up. The test aligns nights with a true scale of 0.8 and a known
   rotation [43].
2. **Brightness** scaled by star fluxes in matched apertures, and by the scale squared. The test checks
   the scale against the exposure ratio [43].
3. **Sky** difference to the reference removed: its brightness as a smooth surface, its colour only as
   a gentle quadratic (`integrate.colour_match`) [42].
4. **Weighted** by one over the noise squared, the coverage, and the square of the light the optics
   delivered there, fading in over 8 % of the width from each stack's field edge [44].
5. **High dynamic range:** where a long exposure saturated, its weight falls with the share of its
   frames that saturated there, so shorter exposures take over [44]. In the test, a nebula core
   saturates the long exposures; the combined core must match the true brightness profile within 10 %
   [45].

Each stack's colour change from the centre to the edge is measured on its sky and divided out first
(`integrate.colour_vignetting`) [46]. While combining, the nights' large-scale colours are compared:
colour that every night shares is kept, colour that differs between nights is marked for the finish
[47].

**Why.** A vignetted corner is noisier once flat-fielded, so it gets less weight. A field's edge often
keeps a little vignetting the flat missed, so it fades in rather than starting at full weight. The sky's
colour is matched only as a gentle quadratic because a smooth colour match would copy one night's
colour blotches onto every other night, and averaging could no longer even them out. Mixing exposures by
saturation gives a high-dynamic-range result without a separate HDR step; the alternative, layering
exposures by hand with masks, needs a person's judgement for each target.

## Finishing

### Crop, banding and colour fringes

The image is cropped to the largest rectangle where the integration is at least 30 % as deep as its
deepest part (`finish.crop_min_depth`) [48]. Rows or columns offset from each other are measured
along each line and removed, but only when lines differ more than diagonals do, since diagonals share
the image's noise and stars but not a row pattern [49]. The test removes row offsets and leaves a
clean image alone [50].

A lens images red and blue at a slightly different scale from green: lateral chromatic aberration
[51]. Red and blue are matched to green with a scale and shift fitted to a few hundred stars, only
when the stars clearly show it [52]. The test's image has none, and none is applied [53].

### Removing the gradient

The frame is cut into about 32 cells across, and each cell's sky is a median. A smooth polynomial
surface, of degree `finish.background_degree` (3), is fitted again and again. Each round leaves out cells
that stand above it (nebula, galaxy) or below it (dust), until it settles on the sky. That surface is
subtracted from each colour [54]. The test adds a light-pollution gradient: after the finish, the sky's
range must be under a fifth of what it was, and its level within 2 noise levels of zero [55].

**Why.** Light pollution, the Moon and leftover vignetting add a smooth glow that varies across the
field. A low-order polynomial can follow that glow but not a nebula's structure, and leaving out the
cells that stand above it keeps the nebula from being fitted as sky. The common alternatives are
placing sky samples by hand, and machine-learning models such as GraXpert's [56]. Hand placement
needs a person; GraXpert is used instead when it is installed (`finish.engine`).

### Colour

The camera's own colour matrix and daylight white balance, read from a raw frame, turn camera colour
into real colour [57]. Then red and blue gains are set in one of two ways (`finish.colour`):

- **Photometric** (`auto` when it can be done): the picture is plate-solved with ASTAP [58], its
  stars are matched to Gaia DR3 [59], and each star's BP-RP colour gives its temperature
  [60][61]. A black body at that temperature, relative to a 5800 K star as white, gives the
  colour the star should have; the gains bring the measured colours to those [62].
- **Star balance** (otherwise): the median star on dark sky is made white [63]. A field whose
  stars aren't typical, such as a cluster of hot blue stars, uses the balance the same camera and optics
  gave on other targets [64].

The darkest sky is then set to neutral grey. The test checks the star colours against the true ones
within 6 % in red and blue [65], and that an unusual field takes the equipment's balance while a
typical one uses its own [66]. The photometric path is tested with a stand-in for ASTAP and Gaia
[67].

**Why.** A camera's raw colour isn't the eye's; its colour matrix maps one to the other. What white is
remains a choice. Making the median star white is the simplest choice and needs no internet, but it
turns a field of blue stars grey. Gaia's measured colour for every star gives an outside reference that
keeps a blue cluster blue. Siril's spectrophotometric colour calibration does the same with Gaia DR3's spectra in place of a
colour index, and with the camera's and filters' response, which it needs to be told [68]. A temperature from BP-RP is approximate for stars
reddened by dust, which keep their reddened look here, as they appear [61].

### Noise reduction

Brightness noise is reduced with the à trous wavelet transform: the image is split into detail scales,
and each scale is shrunk where it doesn't stand above the noise measured on the faint sky at that scale
[69][70]. Colour noise is reduced more strongly. The test checks the noise reduced
[71].

**Why.** A stacked, resampled image's noise is blotchy rather than white: stronger at coarse scales
than white noise would be. Measuring the noise at each scale, rather than assuming white noise, sets the
right amount at each. Wavelets separate scales without the ringing of a Fourier filter [70].
The alternatives are a single Gaussian blur, which blurs detail as much as noise, and machine-learning
denoisers such as GraXpert's, used instead when installed [56].

### Sky colour and a clean sky

Large colour blotches of the faint sky are faded by how much the nights disagree on them (the
integration's agreement map), or, for one night, where the sky has no brightness to carry colour
(`finish.sky_colour`) [72]. For the pictures, but not the linear files, places that hold only sky
are replaced by their local average plus a quarter of the original texture (`finish.background_smoothing`)
[73]. The test requires the stretched sky's noise to fall below 0.6 of what it was, and the sky to
be neutral grey [71][74].

**Why.** The faint sky's colour comes partly from light pollution and from each night's flat, which
differ from night to night, and partly from real faint nebulosity, which doesn't. Comparing nights tells
the two apart; with one night, brightness is the only clue. Smoothing only where there is nothing but sky
keeps the nebula's detail.

### Stretches

The finished pictures are stretched with a colour-preserving asinh curve [75]. Its black point sits
a few spreads below the median brightness and its midpoint puts the sky at `finish.stretch_level`, as
Siril's and PixInsight's automatic stretches set theirs. A second curve then takes the sky down to
`finish.sky_level` while what stands above keeps its brightness [76]. The test requires the natural
picture's sky between 3 % and 12 % of white and the nebula's core above 80 % [77].

The `hdr` look compresses the bright regions first, in log brightness, so a nebula's core keeps its
structure while its faint wings stay bright; `enhanced` adds local contrast and colour [78].

**Why.** A linear image shows only the brightest few percent of its range. The asinh curve is linear for
faint values and logarithmic for bright ones, and applied to brightness alone it keeps each pixel's colour
ratios, so a star's colour doesn't wash out as it brightens [75]. The common alternative is a
midtones transfer function, which the previews here use [79]. Applied to each colour on its own, any
curve that isn't a straight line changes the colours' ratios, and so the colours.

### Star colours as the eye sees them

With `finish.star_colour` on `true` (the default), each star's blue-to-red brightness ratio is measured,
the median star is taken to be Sun-like (`finish.eye_reference_k`, 5800 K), and each star's ratio gives
its temperature by comparison with black bodies [80]. The star's own light is then given that
temperature's colour as a screen shows it: Planck's law through the CIE 1931 colour-matching functions
[81] into sRGB with daylight white [82], at the same brightness, with no saturation boost
[80]. In the test, the temperatures found must correlate with the true star colours above 0.8
[83].

**Why.** A star's colour is set by its temperature, and the eye sees star colours as pale; camera colour
and a saturation boost make them neon. Painting each star from its temperature keeps the hue right and
the strength natural. The alternatives, the stars' own camera colour (`measured`) or white, are
settings.

### Chart and plate solve

With a plate solve, `chart.jpg` draws a grid of right ascension and declination, every NGC, IC and
Messier object in the field from OpenNGC [84], north and east, and a scale bar [85]. The
solve is also written into `linear_calibrated.fits` as standard WCS keywords [86], so Siril,
PixInsight or ASTAP know where it points [85].

## Reports about the night

These reports change no result.

- **Session health** reads the night as a timeline from each frame's numbers. It reports cloud or haze
  when the star count falls 40 % or more as the sky rises; trailing; soft stars; a brightening sky; focus
  drift; gaps of 5 minutes or more; and, from the registration, drift without dithering. Gaps must also be 5 times the usual time between
  frames [87]. The test
  finds the synthetic night's drift [88].
- **Capture advice** compares each frame's noise with the camera's read noise from the master bias. It
  suggests longer subs until the sky's noise variance is 10 times the read noise's, where read noise adds
  under 5 % [89][90]. It also advises on dithering, and on sampling from the star size: under
  1.5 px per star width undersampled, over 4 px oversampled [91][92]. The test checks
  the sub-length advice on a read-noise-limited group [93].
- **Optics history** keeps one row per light group and night in
  `_processed/_calibration/optics_history.csv`, and flags a change in star size, roundness or star count
  on a setup once it has 4 nights [94].

**Why.** The numbers already measured for grading say a lot about a night. Turning them into plain
findings saves reading tables. The 10-times rule follows from noise adding in quadrature: when the sky's
variance is 10 times the read noise's, the read noise raises the total by √1.1, about 5 % [90].

## References

1. Test: [`deepskyproc/tests/synthetic_check.py`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/tests/synthetic_check.py), the synthetic nights.
2. Code: [`astrocore/frames.py, process_file`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/frames.py#L586).
3. Code: [`astrocore/inventory.py, classify_single`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/inventory.py#L55-L69) and the defaults in [`deepskyproc/config.py`]({{_tools/deepskyproc/deepskyproc/config.py|"inventory": {}}).
4. Code: [`astrocore/inventory.py, temporal_pass`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/inventory.py#L72).
5. Code: [`astrocore/inventory.py, reject_lit_darks`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/inventory.py#L89).
6. Test: [`deepskyproc/tests/synthetic_check.py, a trailed frame and a cloudy frame rejected`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/tests/synthetic_check.py#L321-L325).
7. Test: [`deepskyproc/tests/synthetic_check.py, darks that caught light rejected`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/tests/synthetic_check.py#L337-L338).
8. Code: [`astrocore/inventory.py, grade_group`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/inventory.py#L129-L164).
9. Test: [`deepskyproc/tests/synthetic_check.py, frames after midnight`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/tests/synthetic_check.py#L315).
10. Siril documentation, *Stacking*: frame filtering, weighting and rejection methods, [siril.readthedocs.io/en/stable/preprocessing/stacking.html](https://siril.readthedocs.io/en/stable/preprocessing/stacking.html).
11. Code: [`astrocore/inventory.py, plan_group`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/inventory.py#L258).
12. Test: [`deepskyproc/tests/synthetic_check.py, the night's own darks and a scaled dark`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/tests/synthetic_check.py#L329-L333).
13. Code: [`astrocore/inventory.py, flat_check`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/inventory.py#L230-L253).
14. Test: [`deepskyproc/tests/synthetic_check.py, the matching flat over the closer decoy`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/tests/synthetic_check.py#L330-L331).
15. R. Berry and J. Burnell (2005), *The Handbook of Astronomical Image Processing*, 2nd edition, Willmann-Bell, ISBN 978-0-943396-82-8.
16. Code: [`astrocore/calibrate.py, combine`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/calibrate.py#L74).
17. Code: [`astrocore/calibrate.py, master_key`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/calibrate.py#L144).
18. Code: [`astrocore/calibrate.py, hot_from_dark`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/calibrate.py#L208), [`hot_from_lights`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/calibrate.py#L220) and [`fix_hot`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/calibrate.py#L267).
19. Code: [`astrocore/calibrate.py, fit_dark`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/calibrate.py#L465).
20. Test: [`deepskyproc/tests/synthetic_check.py, the dark current fitted to a warmer night`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/tests/synthetic_check.py#L471-L474).
21. Code: [`astrocore/stack.py`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/stack.py#L1-L38).
22. Code: [`astrocore/stars.py, match`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/stars.py#L309-L354).
23. Code: [`astrocore/stars.py, similarity_lsq`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/stars.py#L249).
24. Test: [`deepskyproc/tests/synthetic_check.py, registration against the true drift`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/tests/synthetic_check.py#L374).
25. F. G. Valdes, L. E. Campusano, J. D. Velasquez and P. B. Stetson (1995), "FOCAS automatic catalog matching algorithms", *Publications of the Astronomical Society of the Pacific* 107, 1119-1128, [1995PASP..107.1119V](https://ui.adsabs.harvard.edu/abs/1995PASP..107.1119V). It builds on E. J. Groth (1986), *The Astronomical Journal* 91, 1244.
26. M. A. Fischler and R. C. Bolles (1981), "Random sample consensus: a paradigm for model fitting with applications to image analysis and automated cartography", *Communications of the ACM* 24(6), 381-395, [doi:10.1145/358669.358692](https://doi.org/10.1145/358669.358692).
27. Code: [`astrocore/stack.py, the weights`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/stack.py#L954).
28. Code: [`astrocore/stack.py, _t_thresholds`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/stack.py#L609-L618) and [`the clip`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/stack.py#L705-L726).
29. Test: [`deepskyproc/tests/synthetic_check.py, few good pixels rejected`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/tests/synthetic_check.py#L393).
30. Test: [`deepskyproc/tests/synthetic_check.py, the noise reduction`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/tests/synthetic_check.py#L375-L376).
31. J. R. Taylor (1997), *An Introduction to Error Analysis*, 2nd edition, University Science Books: chapter 7, weighted averages.
32. Code: [`astrocore/trails.py`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/trails.py). Tests: [`astrocore/tests/test_trails.py`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/tests/test_trails.py).
33. R. O. Duda and P. E. Hart (1972), "Use of the Hough transformation to detect lines and curves in pictures", *Communications of the ACM* 15(1), 11-15, [doi:10.1145/361237.361242](https://doi.org/10.1145/361237.361242).
34. Test: [`deepskyproc/tests/synthetic_check.py, the trail removed from 11 frames`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/tests/synthetic_check.py#L391-L392).
35. Test: [`deepskyproc/tests/synthetic_check.py, the trail removed from 3 frames, too few to clip`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/tests/synthetic_check.py#L763-L764).
36. Test: [`deepskyproc/tests/synthetic_check.py, no trail found where there is none`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/tests/synthetic_check.py#L402).
37. Code: [`astrocore/stack.py, measure_pattern`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/stack.py#L422) and [`fixed_pattern`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/stack.py#L400).
38. Test: [`deepskyproc/tests/synthetic_check.py, the fixed pattern`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/tests/synthetic_check.py#L422-L425).
39. Code: [`astrocore/stack.py, deband_rows`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/stack.py#L265).
40. Tests: [`astrocore/tests/test_frame_deband.py`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/tests/test_frame_deband.py#L23-L31).
41. Test: [`astrocore/tests/test_stack_bands.py, test_deepsky_bands_equal_the_whole_frame`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/tests/test_stack_bands.py#L61).
42. Code: [`deepskyproc/integrate.py`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/deepskyproc/integrate.py#L1-L31).
43. Test: [`deepskyproc/tests/synthetic_check.py, scale, brightness and rotation between nights`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/tests/synthetic_check.py#L494-L502).
44. Code: [`deepskyproc/integrate.py, the weights`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/deepskyproc/integrate.py#L319-L333).
45. Test: [`deepskyproc/tests/synthetic_check.py, the core filled from the short exposures`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/tests/synthetic_check.py#L543-L544).
46. Code: [`deepskyproc/integrate.py, colour_vignetting`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/deepskyproc/integrate.py#L100).
47. Code: [`astrocore/skycolour.py, AgreementMap`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/skycolour.py#L106).
48. Code: [`astrocore/finish.py, auto_crop`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/finish.py#L86).
49. Code: [`astrocore/finish.py, deband`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/finish.py#L104).
50. Test: [`deepskyproc/tests/synthetic_check.py, banding removed and a clean image left alone`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/tests/synthetic_check.py#L776-L780).
51. E. Hecht (2017), *Optics*, 5th edition, Pearson: chromatic aberrations.
52. Code: [`astrocore/finish.py, align_colours`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/finish.py#L518).
53. Test: [`deepskyproc/tests/synthetic_check.py, no colour fringes applied where there are none`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/tests/synthetic_check.py#L551-L552).
54. Code: [`astrocore/finish.py, background_builtin`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/finish.py#L228).
55. Test: [`deepskyproc/tests/synthetic_check.py, the light-pollution gradient`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/tests/synthetic_check.py#L580-L582).
56. S. Hirschmann and contributors, *GraXpert*, software for background extraction and noise reduction, [github.com/Steffenhir/GraXpert](https://github.com/Steffenhir/GraXpert).
57. Code: [`astrocore/finish.py, camera_colour`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/finish.py#L416).
58. H. Kleijn, *ASTAP*, astrometric stacking program and plate solver, [hnsky.org/astap.htm](https://www.hnsky.org/astap.htm).
59. Gaia Collaboration, A. Vallenari et al. (2023), "Gaia Data Release 3: summary of the content and survey properties", *Astronomy & Astrophysics* 674, A1, [doi:10.1051/0004-6361/202243940](https://doi.org/10.1051/0004-6361/202243940).
60. A. Mucciarelli and M. Bellazzini (2020), "Gaia DR2 colour-temperature relations based on infrared flux method results", *Research Notes of the AAS*, [arXiv:2004.06140](https://arxiv.org/abs/2004.06140).
61. Code: [`astrocore/gaia.py, teff_from_bprp`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/gaia.py#L152-L160).
62. Code: [`astrocore/photocolour.py, expected_ratios`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/photocolour.py#L30) and [`gains_from`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/photocolour.py#L96).
63. Code: [`astrocore/finish.py, star_balance_ex`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/finish.py#L737).
64. Code: [`astrocore/finish.py, choose_balance`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/finish.py#L653).
65. Test: [`deepskyproc/tests/synthetic_check.py, star colours against the truth`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/tests/synthetic_check.py#L594-L596).
66. Test: [`deepskyproc/tests/synthetic_check.py, an unusual field takes the equipment's balance`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/tests/synthetic_check.py#L788-L790).
67. Tests: [`astrocore/tests/test_photometric_finish.py, test_gains_undo_the_cast`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/tests/test_photometric_finish.py#L80) and [`test_teff_and_expected_colours`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/tests/test_photometric_finish.py#L129).
68. Siril documentation, *Spectrophotometric Color Calibration*, [siril.readthedocs.io/en/stable/processing/color-calibration/spcc.html](https://siril.readthedocs.io/en/stable/processing/color-calibration/spcc.html).
69. Code: [`astrocore/finish.py, denoise_builtin`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/finish.py#L772).
70. J.-L. Starck and F. Murtagh (2006), *Astronomical Image and Data Analysis*, 2nd edition, Springer, [doi:10.1007/978-3-540-33025-7](https://doi.org/10.1007/978-3-540-33025-7): the à trous wavelet transform and noise filtering.
71. Test: [`deepskyproc/tests/synthetic_check.py, the sky cleaned`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/tests/synthetic_check.py#L621-L625).
72. Code: [`astrocore/skycolour.py, apply`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/skycolour.py#L171).
73. Code: [`astrocore/finish.py, clean_background`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/finish.py#L885).
74. Test: [`deepskyproc/tests/synthetic_check.py, the stretched sky neutral`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/tests/synthetic_check.py#L627-L629).
75. R. Lupton, M. R. Blanton, G. Fekete, D. W. Hogg, W. O'Mullane, A. Szalay and N. Wherry (2004), "Preparing red-green-blue images from CCD data", *Publications of the Astronomical Society of the Pacific* 116, 133-137, [doi:10.1086/382245](https://doi.org/10.1086/382245).
76. Code: [`astrocore/finish.py, stretch_natural`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/finish.py#L1014).
77. Test: [`deepskyproc/tests/synthetic_check.py, the natural stretch`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/tests/synthetic_check.py#L618-L621).
78. Code: [`astrocore/finish.py, hdr_compress`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/finish.py#L1060).
79. Code: [`astrocore/render.py, mtf`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/render.py#L248-L250).
80. Code: [`astrocore/starcolour.py, recolour_stars`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/starcolour.py#L217) and [`temperature_from_index`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/starcolour.py#L94).
81. C. Wyman, P.-P. Sloan and P. Shirley (2013), "Simple analytic approximations to the CIE XYZ color matching functions", *Journal of Computer Graphics Techniques* 2(2), 1-11, [jcgt.org](https://jcgt.org/published/0002/02/01/).
82. International Electrotechnical Commission (1999), IEC 61966-2-1, *Default RGB colour space: sRGB*.
83. Test: [`deepskyproc/tests/synthetic_check.py, the star temperatures`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/tests/synthetic_check.py#L611-L613).
84. M. Verga, *OpenNGC*, a database of NGC and IC objects, CC BY-SA 4.0, [github.com/mattiaverga/OpenNGC](https://github.com/mattiaverga/OpenNGC). Credited in [`DATA-CREDITS.md`](../../DATA-CREDITS.md).
85. Code: [`astrocore/chart.py, draw_chart`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/chart.py#L154) and [`wcs_header`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/chart.py#L231). Test: [`astrocore/tests/test_photometric_finish.py, test_chart_and_wcs`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/tests/test_photometric_finish.py#L102).
86. E. W. Greisen and M. R. Calabretta (2002), "Representations of world coordinates in FITS", *Astronomy & Astrophysics* 395, 1061-1075, [doi:10.1051/0004-6361:20021326](https://doi.org/10.1051/0004-6361:20021326).
87. Code: [`astrocore/health.py, night_findings`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/health.py#L198) and [`drift_findings`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/health.py#L337). Tests: [`astrocore/tests/test_health.py`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/tests/test_health.py).
88. Test: [`deepskyproc/tests/synthetic_check.py, the drift found`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/tests/synthetic_check.py#L443-L444).
89. Code: [`astrocore/advisor.py, sub_length`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/advisor.py#L195). Tests: [`astrocore/tests/test_advisor.py`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/tests/test_advisor.py).
90. S. B. Howell (2006), *Handbook of CCD Astronomy*, 2nd edition, Cambridge University Press: chapter 4, the CCD equation.
91. Code: [`astrocore/advisor.py, sampling`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/advisor.py#L136).
92. C. E. Shannon (1949), "Communication in the presence of noise", *Proceedings of the IRE* 37(1), 10-21, [doi:10.1109/JRPROC.1949.232969](https://doi.org/10.1109/JRPROC.1949.232969).
93. Test: [`deepskyproc/tests/synthetic_check.py, the sub-length advice`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/tests/synthetic_check.py#L451-L452).
94. Code: [`astrocore/history.py, drift`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/history.py#L255). Tests: [`astrocore/tests/test_history.py`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/tests/test_history.py).
