# How planetary processing works

This page explains the methods behind [planetary processing](README.md): what each step does, why,
where the method comes from, and which test checks it. It is for readers who want to know how far to
trust a result, and for contributors. You don't need it to use the tool.

The words it uses are in the [glossary](../docs/GLOSSARY.md). The settings it names are listed, with
their defaults, in the guide's [Settings](README.md#settings).

## Lucky imaging

The air above a telescope bends light a little differently from one moment to the next, so a planet
blurs and shimmers. In very short exposures the air is frozen, and now and then it is calm enough
that a frame comes out nearly as sharp as the telescope allows [1]. Lucky imaging films many short
frames, keeps the sharpest, and averages them: averaging lowers the noise that each short frame
carries [2]. Different parts of the disc are sharp at different moments [1], which is why the
sharpest frames are chosen for small areas of the disc separately (alignment points, below).

**Why.** A long exposure through the air is blurred to the seeing, far coarser than a telescope can
resolve, and no later processing brings back the detail that blur removed [3]. Lucky imaging gets past
the air with only a fast camera: on a 2.5 m telescope it reached near the diffraction limit in good seeing
[4]. The alternative, adaptive optics, corrects the air as it changes, but needs a wavefront sensor
and a deformable mirror [4].

## From frames to a stack

### Calibration

Each frame has a master dark of the same camera, frame size, gain and exposure (within 15 %, `calibration.max_exposure_mismatch`) subtracted, or a
master bias when no dark matches [5]. Hot pixels are found in the dark, or, without one, in the median
of the capture's own frames, and replaced [6]. A flat of the same camera, frame size and session,
less its dark or bias, divides each frame of a raw capture [5]. A planet usually moves enough on the
sensor that dust shadows average out, so a flat matters most with good tracking and at long focal
ratios.

**Why.** Dark current and the camera's bias add a signal of their own, and dust and vignetting dim parts
of the frame; dark frames and flats measure both so they can be taken out [5]. A hot pixel is replaced,
not just subtracted, because its dark signal also carries more noise, which subtraction leaves behind
[2]. Skipping calibration is the common alternative for planets. It works better there than for deep sky,
because the planet moves on the sensor and fixed defects spread out in the stack.

### Finding and grading the planet

The planet is found in every frame: its centre, size, signal-to-noise ratio and whether it is
saturated. A square around it is cut out, keeping the camera's colour pattern [7]. Frames whose size,
brightness or shape is far from the rest (dropped or broken frames, cloud) are rejected [8]. Each
remaining frame is graded by its **gradient energy**: how strongly the brightness changes from pixel to
pixel, after slight smoothing, which is higher for a sharper frame [9].

**Why.** The stack is only as sharp as the frames kept, so frames have to be ranked without knowing the
true picture. Gradient energy is one of the standard focus measures [10]. It needs no model of the
blur, and the test shows that it follows the blur and not the brightness [11]. Two common
alternatives are the energy of the Laplacian and the power at high spatial frequencies [10]. Both
weight the finest scales more, where a short exposure is mostly noise: the Laplacian's energy grows as
the fourth power of the frequency, the gradient's as the square.

### The rotation limit

A planet turns while you film it, and its details move across the disc. Near the centre of a disc
`d` pixels across, a planet with rotation period `P` moves its details by `π·d·t / P` pixels in time
`t`. Only frames from a stretch of time short enough that this stays under `stack.max_rotation_smear_px`
(0.8 px) are stacked; when the capture is longer, the stretch with the most good frames is used [12].
For Jupiter, the period is set in `planets.Jupiter.rotation_period_h` (#166 asks which of Jupiter's
rotation systems it should be).

**Why.** Frames from a stretch too long would blur the planet's own detail, however sharp each frame is.
The alternative is to derotate, which lets a capture run longer; WinJUPOS does it for stacks and frames
[13], and planetproc does it for stacks ([Derotation](#derotation)). The limit, 0.8 px, is a
judgement: a smear below a pixel is finer than the sampling. No test shows that this value is best.

### Alignment

Each frame is aligned to a reference made from the best frames, by cross-correlation refined to a
fraction of a pixel with the upsampled discrete Fourier transform of Guizar-Sicairos, Thurman and
Fienup [14]. The test shifts a synthetic disc by known amounts and requires the shift to be found within
0.08 px [15].

For a disc of 60 px or more, the disc is also split into a grid of **alignment points**. Each point is
aligned on its own and smoothly warped into place, and each point keeps its own sharpest frames [16].

**Why the upsampled DFT.** Cross-correlation uses every pixel of the disc, so noise in single pixels
moves it little. The upsampled DFT gives the same sub-pixel precision as cross-correlating a fully
zero-padded transform, with far less memory and time; it was compared with that method and with
non-linear optimisation [12]. A centroid, the simplest alternative, follows the disc's brightness, which
the seeing changes from frame to frame, more than its detail.

**Why alignment points.** The air shifts and blurs one part of the field differently from another a few
arcseconds away; the angle over which it acts alike is the isoplanatic angle [17]. A planet's disc
can be larger, so one shift for the whole frame leaves parts of it misaligned. On a warped test frame,
alignment points beat aligning the frame as one [11]. Below 60 px each point would hold too few
pixels to align on its own, so a small disc is aligned as a whole [15].

### How many frames are kept

Each alignment point keeps a share of the frames, `stack.keep_fraction`. Left on `auto`, the share
follows the frame count, from 25 % to 50 %, and is raised towards 50 % when the seeing was even through the
capture. The evenness is the frames' 90th-percentile grade over their 10th. At 1.12 or less the share is
50 %; at 1.16 or more it is left as it was; in between it goes over in a straight line [18]. The test checks the rule on grades with a known spread [19].

**Why.** Keeping more frames lowers the noise; keeping fewer keeps only the sharpest. Lucky imaging trades
one against the other by its selection [4]. The common alternative is a fixed share for every capture,
which the setting also takes as a number. The automatic values, 25 % to 50 % by the frame count, are a
judgement: no test in the repository yet shows that they are the best shares [20].

### The noise image

The frames are stacked twice more, in two halves. The two half-stacks hold the same planet but
independent noise, so their difference measures the stack's noise at every scale and place; it is
saved as `noise_linear.tif` [21]. The sensor's fixed pattern, which both halves share, is measured
from the sky around the planet and added [22].

With alignment points, each frame's shift at a point is measured on that point's own noisy patch, so
noise that happens to look like the reference is moved into line with it, the same way in both
halves. The half-stacks' difference then misses it. This is the bias known in cryo-electron
microscopy as "Einstein from noise" [23]. To bound it, the same frames are also stacked aligned as a
whole, which is far less biased, and the noise image is raised, scale by scale, to at least that
stack's half-difference [24].

`stack.split_alignment` (off by default) removes the bias at its source on raw colour frames. Each
2×2 block of the colour pattern is split in two like a chessboard. Each half is stacked with
shifts measured on the other half, so no frame's noise aligns itself [25]. The shifts, measured on half
the light, are less precise, which is why it is off by default.

**Why.** The finish needs the noise at every scale and place to know how far it can sharpen. The noise
in the sky around the planet is the common alternative, but it misses the planet's own photon noise,
which grows with brightness and is largest on the disc [2]. Two independent halves hold the same signal,
so their difference is noise alone. Electron microscopy measures resolution from two independent
half-sets in the same way [26]. The split alignment is off by default as a judgement: it halves
the light each shift is measured on.

### Drizzle

The stack is at the camera's own resolution. `stack.drizzle` (1.5 or 2) places each pixel of each
frame onto a finer grid instead, the method of Fruchter and Hook [27]. Its default, `auto`, stays at
the camera's own resolution, because the finish's sharpening, fitted to stacks at that resolution,
brings out mottling at finer scales [28].

**Why.** Drizzle recovers detail that pixels too large would lose, when frames fall at different
sub-pixel positions, as a planet's frames do [25]. The alternative is to enlarge the stack by
interpolation, which adds pixels but no detail. The default stays at the camera's resolution as a
judgement for now: no test yet shows the reason the code gives [20].

## The finish

### The reference style

Comparing unsharpened stacks with pictures made from them by hand in AutoStakkert and RegiStax showed
that the hand processing amounts to one linear filter and a black point [29]. Each spatial frequency
`f`, in cycles per pixel, is multiplied by

    T(f) = (1 + s·(2π·σ·f)²) · exp(−(f·σ / c)²)

where `σ` is the stack's blur measured at the limb, `s` the strength and `c` the cut-off [29]. Detail a
little larger than the blur is boosted most; larger scales are left alone; anything finer than the blur
lets through is removed. The colour is filtered the same way, a little more strongly [29]. The test
checks the filter's shape [30].

The **reference** stores what its pictures look like, in numbers that don't depend on the capture:
the contrast of fine structure against the belts' own contrast, and the belts' contrast, measured in
fractions of the disc's diameter [31]. Each capture of the reference's planet is then fitted. The
strength with which this stack reaches the reference's look is solved for. The result moves
`post.adapt`, by default half, of the way from the reference's strength towards it, never outside 0.5 to 1.6 times
the reference's [32]. The test checks that a blurrier stack gets more and a crisp one less, within
those bounds [33]. A disc under 36 px is too small to measure [31].

Three limits keep the sharpening away from artefacts:

- **Noise:** at each frequency, the boost is scaled by how far the disc's signal stands above the noise
  measured from the half-stacks, so a noisy stack is sharpened less [34].
- **Grain:** for the reference's planet, the finished picture's grain is measured directly and held to
  1.25 times the reference's [35].
- **The limb:** outside the planet, the result stays within the values the stack has nearby, so no halo
  forms, and the colour boost fades at the limb [36].

A compressed capture, such as a phone video, gets a quarter of the sharpening, because compression
leaves edges that ring; an overexposed disc gets gentle sharpening [37].

**Why.** A stack keeps the blur the seeing left, and how much to sharpen is a matter of taste that users
judge against pictures from AutoStakkert and RegiStax. A linear filter was chosen because its effect on
the noise is known exactly at every frequency, so the noise limit can be applied, and it adds nothing at
frequencies the stack doesn't hold [38]. The common alternatives are wavelet sharpening by detail
scale, as in RegiStax, and Richardson-Lucy deconvolution [39][40]. Both are reviewed by Starck,
Pantin and Murtagh: deconvolution amplifies noise as it goes on and needs a rule for when to stop, and
most recent methods work scale by scale [41]. The filter's single strength and cut-off can be fitted
to a reference; a set of wavelet layers or an iteration count is harder to fit.

### The faithful finish (experimental)

The faithful finish restores what the data measurably holds, and nothing more [38]:

- **Noise at every scale and place**, from the noise image, decides how far to restore: a Wiener filter
  [42], weighed by where the noise is, so bright zones keep their detail and dark belts are smoothed
  [43].
- **The telescope's resolution limit**: a circular aperture `D` passes no detail finer than `D/λ`
  cycles per radian [44]. From the setup's aperture and the measured image scale, nothing finer is
  restored, and the restoration goes only as far as the telescope's own response [45].
- **The blur**, measured against how a planet's detail is shared out across scales:
  - Jupiter, Saturn's globe, Uranus and Neptune: from Hubble's OPAL maps [46][47], each year drawn as
    seen from Earth [48]. The capture's own year is used when there is one within a year [49].
  - Saturn: first from its limb, where the rings leave it clear; with the rings nearly edge-on, from
    the OPAL curve [50].
  - Mars: from its albedo map from Mars Global Surveyor's Thermal Emission Spectrometer [51][52].
  - Venus and Mercury: nothing can be measured, so nothing is restored [53].
- **Each colour on its own**: its own diffraction limit, and the smear the air's dispersion leaves
  inside it [54].
- **The planet's colour**: its published geometric albedos in the blue, green and red bands [55][56],
  read at the middle of a colour camera's channels [57].

The glow the air scatters around the planet is measured in the sky beyond the limb and taken out [58].
The brightness stays linear, with the planet's brightest just below white and no black point [38].

What it doesn't do: noise that both half-stacks share, and so the noise image misses, comes out as
grain. The reference style's grain limit isn't applied here [38].

**Why.** The faithful finish asks a different question: what the data can show, rather than what looks
right. Of all linear filters, the Wiener filter gives the least mean square error for a known signal
spectrum and noise spectrum [38], and here both are measured. Non-linear restorations such as
Richardson-Lucy and regularised deconvolution can go further, but they can produce detail where the
noise is stronger than the signal [41]. A telescope passes nothing beyond its cut-off, so anything
restored there would be noise; that is why the restoration stops at it [43].

## Checking the gear

The planet's diameter in pixels is measured by fitting a limb-darkened disc, blurred by the seeing, to
the best frames; for Saturn, the span of its rings [59]. The darkening towards the limb follows
Minnaert's law, `μ^k` [60]. The planet's size in arcseconds that night comes from JPL Horizons [61], or
from a built-in ephemeris offline, which the test compares with Horizons' values [62]. With the setup's
image scale, that predicts the diameter in pixels; more than 10 % off pauses the run [63].

**Why.** Every later step uses the image scale, so a wrong setup in the gear file would quietly put the
rotation limit, the sharpening and the restoration on the wrong scale. A planet frame has no stars, so
plate solving can't measure the scale; the planet's known size can. A disc fit with a darkened limb is
used because a plain disc would put the edge too far in, and the test checks the fit on a darkened,
blurred disc [58]. A missing Barlow is the case the test checks [62].

## Capture advice: the focal ratio

A telescope passes no detail finer than `1/(λ·N)` cycles per millimetre on the sensor, where `N` is the
focal ratio [44]. To sample that, a pixel `p` must be at most half of a cycle: `N ≥ 2p/λ`, or about
`3.6·p` for green light (`p` in micrometres). The advice calls 3 to 5 times the pixel size well
sampled: f/11 to f/19 for 3.75 µm pixels [64]. The test checks the advice on an oversampled setup [65].

**Why.** Below two pixels per cycle of the finest detail, that detail aliases into false patterns; this
is the sampling theorem [66]. Above it, the same light is spread over more pixels, so each frame
is noisier and needs a longer exposure. The 3 to 5 times margin above the minimum is a judgement.

## Combining a night's captures

### Pooled frames

Captures of one planet with the same camera and image scale, less than 20 minutes apart, are stacked
as one, choosing the best frames across all of them. Each capture's grades are divided by its own
median first, so a noisier capture isn't favoured [67]. The frames come from a window short
enough that the disc's centre turns by no more than `combine.max_rotation_blur`, by default half the blur
measured in the stacks [68].

**Why.** Pooling lets the stack take the moments of best seeing from the whole session, where stacking each
capture alone keeps the best of each. Each capture's grades are divided by their median because the
grade also depends on the noise, the brightness and the image scale; the test checks that the pooled
grades centre on one [69].

### Across image scales

Stacks at different image scales are resampled to the finest one, by the ratio of their measured disc
sizes, and lined up. They are combined spatial frequency by spatial frequency, each weighted by its own signal
over its noise there [70]. The test checks this against a known answer: a fine noisy stack and a coarse
clean one combine nearer the truth than either [71].

**Why.** A stack at a finer scale holds finer detail; one at a coarser scale may hold less noise. Weighting
each by its inverse noise variance gives the combination with the least noise for independent
measurements [72], and doing so per spatial frequency keeps each stack where it is best. The
alternatives, averaging the pictures equally or keeping only the finest, lose one or the other, and the
test shows the combination beating either stack [70].

### Derotation

Each stack's details are moved back to where they were at one moment. Every point of the disc is treated as a
point on the planet's flattened globe, and turned about its axis by the rotation between the two
times [73]. The axis's direction comes from the planet's outline, or for a round planet from the direction
that best lines up the stacks' details [73]. The tests render a textured globe at several times, and
check that a derotated stack matches the truth, that the axis is found, and that derotated stacks
combine nearer the truth than one alone [74].

**Why.** Derotation lets captures spread over longer than the rotation limit add their light. WinJUPOS is
the common tool for it; there the user fits an outline to each image by hand [13]. planetproc finds
the axis from the stacks themselves, so it runs without help, and the tests check it against a known
globe [73].

## Testing against a known answer

`tools/truth_test.py` films a planet whose every detail is known, drawn from its OPAL map. The light passes
through a simulated telescope and a turbulent atmosphere with Kolmogorov statistics, set by Fried's
parameter `r0` [3][1], onto a colour sensor with photon and read noise. The tool runs the result through stacking and
both finishes, and measures, ring by ring of spatial frequency, how much of the true detail each
result holds and how much else it adds [75]. It needs the OPAL maps, about 750 MB, which
`tools/opal_maps.py` downloads [76].

`tools/truth_calibrate.py` makes the simulation match one real capture, and compares the alignment
methods on it [77].

These tools measure; the guide states only what the unit tests above check.

**Why.** A real capture has no known answer, so a method can't be checked on one. A simulation with the
statistics of real turbulence gives one [3][1].

## References

1. D. L. Fried (1978), "Probability of getting a lucky short-exposure image through turbulence", *Journal of the Optical Society of America* 68(12), 1651-1658, [doi:10.1364/JOSA.68.001651](https://doi.org/10.1364/JOSA.68.001651).
2. R. Berry and J. Burnell (2005), *The Handbook of Astronomical Image Processing*, 2nd edition, Willmann-Bell, ISBN 978-0-943396-82-8.
3. D. L. Fried (1966), "Optical resolution through a randomly inhomogeneous medium for very long and very short exposures", *Journal of the Optical Society of America* 56(10), 1372-1379, [doi:10.1364/JOSA.56.001372](https://doi.org/10.1364/JOSA.56.001372).
4. N. M. Law, C. D. Mackay and J. E. Baldwin (2006), "Lucky imaging: high angular resolution imaging in the visible from the ground", *Astronomy & Astrophysics* 446(2), 739-745, [doi:10.1051/0004-6361:20053695](https://doi.org/10.1051/0004-6361:20053695).
5. [`planetproc/config.py`, `calibration`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/config.py#L46-L54) and [`astrocore/lucky/calib.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/astrocore/lucky/calib.py). Test: [`planetproc/tests/test_planet_flats.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_planet_flats.py).
6. [`astrocore/lucky/disctool.py`, the hot-pixel map](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/astrocore/lucky/disctool.py#L418). Test: [`astrocore/tests/test_lucky.py`, `test_keep_share_and_hot_pixels`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/tests/test_lucky.py#L106).
7. [`planetproc/detect.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/detect.py).
8. [`astrocore/lucky/stack.py`, the frames rejected](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/astrocore/lucky/stack.py#L643).
9. [`astrocore/lucky/imgutil.py`, `gradient_energy`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/astrocore/lucky/imgutil.py#L46).
10. S. Pertuz, D. Puig and M. A. Garcia (2013), "Analysis of focus measure operators for shape-from-focus", *Pattern Recognition* 46(5), 1415-1432, [doi:10.1016/j.patcog.2012.11.011](https://doi.org/10.1016/j.patcog.2012.11.011).
11. Test: [`astrocore/tests/test_lucky.py`, `test_stacking_a_closeup`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/tests/test_lucky.py#L269-L290).
12. Code: [`planetproc/stack.py`, `_rotation_window`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/stack.py#L176-L190). Test: [`astrocore/tests/test_lucky.py`, `test_the_time_window_is_the_tools`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/tests/test_lucky.py#L75).
13. G. Hahn, *WinJUPOS*, software for planetary measurement and derotation, [jupos.hier-im-netz.de/rWinJupos.htm](https://jupos.hier-im-netz.de/rWinJupos.htm).
14. M. Guizar-Sicairos, S. T. Thurman and J. R. Fienup (2008), "Efficient subpixel image registration algorithms", *Optics Letters* 33(2), 156-158, [doi:10.1364/OL.33.000156](https://doi.org/10.1364/OL.33.000156). Code: [`astrocore/lucky/align.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/astrocore/lucky/align.py#L5).
15. Test: [`astrocore/tests/test_lucky.py`, `test_registration_is_sub_pixel`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/tests/test_lucky.py#L44-L50).
16. Code: [`astrocore/lucky/stack.py`, `LOCAL_ALIGN_MIN_PX`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/astrocore/lucky/stack.py#L651). Test: [`planetproc/tests/test_noise.py`, `test_alignment_points_get_the_floor`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_noise.py#L113).
17. D. L. Fried (1982), "Anisoplanatism in adaptive optics", *Journal of the Optical Society of America* 72(1), 52-61, [doi:10.1364/JOSA.72.000052](https://doi.org/10.1364/JOSA.72.000052).
18. [`astrocore/lucky/stack.py`, `keep_fraction` "auto"](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/astrocore/lucky/stack.py#L510-L518).
19. Test: [`planetproc/tests/test_noise.py`, `test_the_share_of_frames_kept`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_noise.py#L160-L181).
20. Issue [#170](https://github.com/mayersjd/AstroProc/issues/170): tests that show why the keep share and the drizzle default are what they are.
21. Code: [`astrocore/lucky/stack.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/astrocore/lucky/stack.py#L320). Test: [`astrocore/tests/test_lucky.py`, `test_stack_and_its_noise_image`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/tests/test_lucky.py#L56).
22. Test: [`planetproc/tests/test_noise.py`, `test_the_fixed_pattern_is_in_the_noise_image`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_noise.py#L50).
23. R. Henderson (2013), "Avoiding the pitfalls of single particle cryo-electron microscopy: Einstein from noise", *Proceedings of the National Academy of Sciences* 110(45), 18037-18041, [doi:10.1073/pnas.1314449110](https://doi.org/10.1073/pnas.1314449110).
24. Test: [`planetproc/tests/test_noise.py`, `test_the_noise_floor_raises_only_what_falls_short`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_noise.py#L92).
25. Code: [`astrocore/lucky/stack.py`, the split](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/astrocore/lucky/stack.py#L653-L657). Tests: [`test_split_halves_see_independent_noise`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_noise.py#L121) and [`test_alignment_points_on_bayer_frames_can_use_the_split`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_noise.py#L134).
26. M. van Heel and M. Schatz (2005), "Fourier shell correlation threshold criteria", *Journal of Structural Biology* 151(3), 250-262, [doi:10.1016/j.jsb.2005.05.009](https://doi.org/10.1016/j.jsb.2005.05.009).
27. A. S. Fruchter and R. N. Hook (2002), "Drizzle: a method for the linear reconstruction of undersampled images", *Publications of the Astronomical Society of the Pacific* 114, 144-152, [doi:10.1086/338393](https://doi.org/10.1086/338393).
28. [`planetproc/config.py`, `stack.drizzle`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/config.py#L67) and [`astrocore/lucky/stack.py`, `_drizzle_plan`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/astrocore/lucky/stack.py#L721).
29. [`planetproc/post.py`, the fitted filter](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/post.py#L10) and [its values](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/post.py#L49). The hand-made results are the built-in reference, [`planetproc/reference.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/reference.py).
30. Test: [`planetproc/tests/test_post.py`, `test_transfer_is_the_fitted_shape`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_post.py#L81).
31. Code: [`planetproc/look.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/look.py#L24). Test: [`planetproc/tests/test_reference.py`, `test_look_numbers_do_not_depend_on_sampling_or_brightness`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_reference.py#L43).
32. [`planetproc/post.py`, `ADAPT_RANGE`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/post.py#L53) and [`post.adapt`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/config.py#L110).
33. Test: [`planetproc/tests/test_reference.py`, `test_per_capture_fit_moves_towards_the_references_look`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_reference.py#L154).
34. Test: [`planetproc/tests/test_post.py`, `test_noisy_stack_is_sharpened_less`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_post.py#L133).
35. Code: [`planetproc/post.py`, `GRAIN_ALLOW`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/post.py#L55). Test: [`test_grain_is_held_to_the_references`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_post.py#L148).
36. Test: [`planetproc/tests/test_post.py`, `test_no_halo_outside_the_limb`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_post.py#L104).
37. Code: [`planetproc/post.py`, `LOSSY_STRENGTH`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/post.py#L54). Test: [`test_lossy_and_overexposed_are_sharpened_less`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_post.py#L195).
38. Code: [`planetproc/faithful.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/faithful.py). Test: [`planetproc/tests/test_faithful.py`, `test_faithful_finish_restores_and_keeps_the_sky`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_faithful.py#L85). Experimental: #134.
39. W. H. Richardson (1972), "Bayesian-based iterative method of image restoration", *Journal of the Optical Society of America* 62(1), 55-59, [doi:10.1364/JOSA.62.000055](https://doi.org/10.1364/JOSA.62.000055).
40. L. B. Lucy (1974), "An iterative technique for the rectification of observed distributions", *The Astronomical Journal* 79(6), 745-754, [doi:10.1086/111605](https://doi.org/10.1086/111605).
41. J.-L. Starck, E. Pantin and F. Murtagh (2002), "Deconvolution in astronomy: a review", *Publications of the Astronomical Society of the Pacific* 114, 1051-1069, [doi:10.1086/342606](https://doi.org/10.1086/342606).
42. R. C. Gonzalez and R. E. Woods (2018), *Digital Image Processing*, 4th edition, Pearson: chapter 5, minimum mean square error (Wiener) filtering. Code: [`astrocore/lucky/restore.py`, `wiener_transfer`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/astrocore/lucky/restore.py#L226).
43. Test: [`planetproc/tests/test_faithful.py`, `test_local_wiener_keeps_detail_where_the_signal_is`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_faithful.py#L154).
44. J. W. Goodman (2005), *Introduction to Fourier Optics*, 3rd edition, Roberts & Company, ISBN 0-9747077-2-4: chapter 6, frequency analysis of optical imaging systems.
45. Code: [`astrocore/lucky/restore.py`, `diffraction_cutoff`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/astrocore/lucky/restore.py#L36-L41). Tests: [`test_diffraction_cutoff`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_faithful.py#L25) and [`test_the_target_is_the_telescope`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_faithful.py#L176).
46. A. A. Simon, M. H. Wong and G. S. Orton (2015), "First results from the Hubble OPAL program: Jupiter in 2015", *The Astrophysical Journal* 812, 55, [doi:10.1088/0004-637X/812/1/55](https://doi.org/10.1088/0004-637X/812/1/55).
47. The OPAL maps: NASA/ESA Hubble Space Telescope, OPAL program GO13937 (PI A. Simon), archived by the Space Telescope Science Institute, [doi:10.17909/T9G593](http://dx.doi.org/10.17909/T9G593). Credited in [`DATA-CREDITS.md`](../../DATA-CREDITS.md).
48. [`planetproc/faithful.py`, `BALANCE`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/faithful.py#L87-L95), measured with [`tools/opal_balance.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tools/opal_balance.py). Test: [`test_blur_from_balance_recovers_a_known_blur`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_faithful.py#L32).
49. Test: [`planetproc/tests/test_faithful.py`, `test_the_capture_year_picks_its_hubble_curve`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_faithful.py#L110).
50. Code: [`planetproc/limbfit.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/limbfit.py). Tests: [`test_limb_fit_recovers_a_known_blur`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_faithful.py#L50) and [`test_rings_edge_on_leave_the_limb_to_the_balance`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_faithful.py#L144).
51. P. R. Christensen et al. (2001), "Mars Global Surveyor Thermal Emission Spectrometer experiment: investigation description and surface science results", *Journal of Geophysical Research* 106(E10), 23823-23871, [doi:10.1029/2000JE001370](https://doi.org/10.1029/2000JE001370).
52. The map: MGS TES bolometric albedo, USGS Astrogeology Science Center; [`planetproc/faithful.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/faithful.py#L103).
53. Test: [`planetproc/tests/test_faithful.py`, `test_venus_is_not_restored_and_mars_uses_its_map`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_faithful.py#L118).
54. Code: [`astrocore/lucky/restore.py`, `dispersion_smear`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/astrocore/lucky/restore.py#L297). Test: [`test_dispersion_smear_and_its_correction`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_faithful.py#L166).
55. A. Mallama, B. Krobusek and H. Pavlov (2017), "Comprehensive wide-band magnitudes and albedos for the planets, with applications to exo-planets and Planet Nine", *Icarus* 282, 19-33, doi:10.1016/j.icarus.2016.09.023.
56. A. Mallama and J. L. Hilton (2018), "Computing apparent planetary magnitudes for The Astronomical Almanac", *Astronomy and Computing* 25, 10, arXiv:1808.01973: the bands' effective wavelengths.
57. Code: [`planetproc/faithful.py`, `ALBEDO` and `CAMERA_RGB_UM`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/faithful.py#L55-L66). Test: [`test_true_colour_from_the_albedos`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_faithful.py#L18).
58. Test: [`planetproc/tests/test_faithful.py`, `test_the_glow_is_measured_and_taken_out`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_faithful.py#L62).
59. Tests: [`planetproc/tests/test_planet_gear.py`, `test_measure_disc_limb_darkened_and_blurred`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_planet_gear.py#L96) and [`test_saturn_ring_tilt`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_planet_gear.py#L53).
60. M. Minnaert (1941), "The reciprocity principle in lunar photometry", *The Astrophysical Journal* 93, 403-410, [doi:10.1086/144279](https://doi.org/10.1086/144279).
61. J. D. Giorgini et al. (1996), "JPL's On-Line Solar System Data Service", [NASA Technical Reports Server 20060036597](https://ntrs.nasa.gov/citations/20060036597). Code: [`astrocore/horizons.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/astrocore/horizons.py).
62. Test: [`planetproc/tests/test_planet_gear.py`, `test_builtin_ephemeris_matches_horizons`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_planet_gear.py#L43).
63. Code: [`astrocore/lucky/gearcheck.py`, `SCALE_TOLERANCE`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/astrocore/lucky/gearcheck.py#L32). Test: [`test_disc_check_ok_and_missing_barlow`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_planet_gear.py#L187).
64. [`astrocore/advisor.py`, `lucky_sampling`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/astrocore/advisor.py#L164-L167).
65. Test: [`astrocore/tests/test_advisor.py`, `test_capture_oversampled_dim_rotation`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/tests/test_advisor.py#L211).
66. C. E. Shannon (1949), "Communication in the presence of noise", *Proceedings of the IRE* 37(1), 10-21, [doi:10.1109/JRPROC.1949.232969](https://doi.org/10.1109/JRPROC.1949.232969).
67. Code: [`planetproc/combine.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/combine.py), [`astrocore/lucky/stack.py`, the grades divided](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/astrocore/lucky/stack.py#L405) and [`planetproc/config.py`, `combine`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/config.py#L72-L84). Tests: [`test_candidates_group_by_night_camera_and_gap`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_combine.py#L72) and [`test_run_writes_a_combined_result`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_combine.py#L140).
68. [`planetproc/combine.py`, the rotation blur allowed](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/combine.py#L143).
69. Test: [`astrocore/tests/test_lucky.py`, `test_pool_and_saving`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/tests/test_lucky.py#L87-L104).
70. Code: [`planetproc/combine_scales.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/combine_scales.py) and [`astrocore/scales.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/astrocore/scales.py). Test: [`test_run_combines_across_image_scales`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_combine.py#L204).
71. Test: [`astrocore/tests/test_scales.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/tests/test_scales.py).
72. J. R. Taylor (1997), *An Introduction to Error Analysis*, 2nd edition, University Science Books: chapter 7, weighted averages.
73. [`planetproc/derotate.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/derotate.py).
74. Tests: [`test_derotation_map_turns_back_to_the_truth`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_derotate.py#L65), [`test_the_axis_is_found_from_the_stacks`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_derotate.py#L98) and [`test_derotated_stacks_combine_nearer_the_truth`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_derotate.py#L118).
75. [`planetproc/tools/truth_test.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tools/truth_test.py).
76. [`planetproc/tools/opal_maps.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tools/opal_maps.py).
77. [`planetproc/tools/truth_calibrate.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tools/truth_calibrate.py).
