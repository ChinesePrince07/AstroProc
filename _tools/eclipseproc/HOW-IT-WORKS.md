# How eclipse processing works

This page explains the methods behind [eclipse processing](README.md): what each step does, why it
is done that way, where the method comes from, and which test checks it. It is for readers who want
to know how far to trust a result, and for contributors. You don't need it to use the tool.

The words it uses are in the [glossary](../docs/GLOSSARY.md). The settings it names are listed, with
their defaults, in the guide's [Settings](README.md#settings).

The tests render synthetic eclipses from the ephemeris, with every drift, haze change and shutter error
known, and run the real tool on them [1].

## The ephemeris

Every step that needs to know where the Sun and the Moon were uses astrocore's built-in ephemeris. It
has the main terms of VSOP87 for the Sun and of ELP-2000/82 for the Moon, as Meeus gives them. ΔT comes
from measured values and the expressions of Espenak and Meeus [2][3][4]. For a lunar eclipse,
Earth's shadow is enlarged for the atmosphere by the rule NASA's eclipse pages have used since 2014,
calibrated on crater timings by Herald and Sinnott [5][6].

The test compares contact times for a site on the 2024 path with published values: each within 10 s,
totality's length within 5 s, magnitude and obscuration within 0.005. Lunar eclipses' contacts are
checked within 60 s and their umbral magnitude within 0.01 [7].

**Why.** The clock, the camera's angle, the phase pictures and the image-scale check all compare the
photographs with where the Sun and the Moon were. A built-in ephemeris runs with no network and no extra
package. Its accuracy, seconds of time, is far finer than any of those comparisons need. The alternative,
JPL Horizons [8], needs the internet; astrocore uses it where it is reachable for the apparent
sizes, and the built-in values otherwise [4].

## Finding the sessions

A folder whose name has "eclipse" and not "lunar" is a solar eclipse session. Any other folder is one
when its frames were taken within 17 hours of a solar eclipse and show the Sun: a bright disc, ring or
crescent on a dark sky [9]. A lunar eclipse session is any folder of short exposures, 8 s or
less, taken during a lunar eclipse [9]. The tests find a folder named "Sun" and one named
"Backyard" by their dates, and leave daylight photos, that night's deep-sky frames and the Sun a week
later alone [10]. A deep-sky folder and a Moon folder from other nights aren't taken as a
lunar eclipse [11].

**Why.** People keep eclipse photos under many names, and the ephemeris knows every eclipse, so the
date and the picture are a surer sign than the folder name. The 17 hours allow for a camera clock in
any time zone. Checking that the frames show the Sun keeps daylight photos from the same day out.

## Sorting the frames

Folder names come first: a folder named like `bias`, `dark` or `flat` sets the class. Then each frame's
own picture decides [12]:

- **totality:** a bright region around a dark disc, the corona around the Moon;
- **bias or dark:** nothing above the noise, with a peak under 8 times the pixel noise; 1/2000 s or
  shorter is bias;
- **flat:** an evenly lit frame, or a soft-edged lit image circle;
- **contact:** a light frame within 10 s inside, or 20 s outside, either end of totality;
- **partial:** any other light frame.

Light frames from another outing in the same folder, such as the Sun a week later, are set aside as
`other`: the lights are split wherever 12 hours pass with none, and the eclipse's run is kept
[13]. The type, total or annular or partial only, comes from the site's ephemeris when it is
known. Otherwise the frames decide: a ring whose outer edge is as sharp as its inner one is the ring of
fire, the Sun's own limb; one that fades outward is the corona [14].

The tests sort 87 synthetic frames at an APS-C camera's size and check every class, the exposure runs,
a soft frame and a hand override [15]. A test of Sun frames from other days keeps only the
eclipse's [16].

**Why.** The corona is the one thing that sets totality apart, and its shape, a bright ring around a
dark disc, is easy to find at any exposure. Contact frames are timed from totality because the diamond
ring and Baily's beads come seconds either side of it.

## Calibration

Masters are sigma-clipped means at 3 sigma, made in two streaming passes from at most 64 frames: bias
per ISO, dark per ISO and exposure, flat per ISO. Flats are scaled per colour to 1 at their 95th
percentile, and where they fall below 10 % of that is outside the image circle. A light gets a dark of
its ISO and exposure within 15 %, else bias plus dark current scaled from the nearest dark, else bias
alone [17]. The test checks the masters against a known bias, dark current and flat, and that the
flat-fielded field is flat within 3 % [18].

**Why.** The same reasons as for deep sky: the bias and dark current add a signal of their own, and the
flat evens out vignetting [19]. For a corona that matters more than for most targets: the corona's
brightness falls a thousandfold from the limb outward, and vignetting would read as a corona fainter
on one side.

## The HDR corona

The corona's brightness falls from the limb outward by more than any single exposure records, so it is
photographed as a bracket of exposures, and the brackets are merged into one linear image [20].

### Aligning on the Sun

The Moon moves against the Sun through totality, so frames are aligned on the corona, not the Moon
[20]. Each frame gets a small registration image in log brightness, band-passed, with the
Moon, saturated pixels and noise masked by normalised convolution, so masked edges make no false
features [21][22]. Frames are aligned to their own exposure run, and runs to their
neighbours, by coarse-to-fine ECC for shift and rotation [23][24]. The Moon's straight-line
track and the field's rotation are then fitted from the trusted frames. A frame that disagrees with the
Moon's predicted place, or that ECC couldn't align, is placed by the Moon's track; a run too overexposed
for either is placed by time between the frames around it [23].

The test recovers the Moon's speed within 0.08 px/s and the field's rotation within 0.0012°/s, and
places one run by time [25].

**Why.** In log brightness, a different exposure only adds a constant, and the ECC criterion ignores
a change of level and contrast between images, so frames of very different exposure line up [24].
Masking by normalised convolution keeps the saturated core and the Moon's edge from pulling the
alignment. The common alternative is Druckmüller's phase correlation [26], which finds rotation
and scale as well; it has been described as needing its starting parameters set by hand, so it is hard
to run without a person [27]. The Moon's track is a check that costs nothing, since the Moon moves
in a straight line at a steady speed over a few minutes.

### Stacking each exposure run

Each run is stacked at full resolution as a sigma-clipped (`hdr.clip_sigma`, 2.5) weighted mean of its
warped frames. Pixels that were saturated, outside the image circle or behind the Moon in that frame are
left out. Each frame is scaled to the run's middle frame first, for haze, and its weight tapers as its raw
level nears clipping. Rejection only acts where at least 3 frames are usable, and never tighter than
the expected photon and read noise [28].

**Why.** Leaving out what the Moon covered in each frame keeps a dark crescent from forming along the
limb as the Moon moves. Thin cloud changes a frame's brightness by tens of percent within a run, and
without the haze scaling the dimmest frames decide where the others saturated, which draws wavy lines
along brightness contours. Keeping the rejection at the noise level stops it from cutting into real
gradients.

### Merging the runs

Each run's true exposure is measured from where it overlaps its neighbours, which also corrects shutter
error and changing haze [29]. A smooth correction across the field, on a scale of
`hdr.gain_match_scale` (0.08 lunar radii), removes differences that haze across the sky or the flat's edge
leave between runs [30]. Each run hands over to the next shorter one where its response falls
1.5 % behind it, since a sensor's response compresses before clipping [31]. The runs are combined
with weights for the least noise, each tapering as it nears saturation and near the edges of its
coverage [32].

The test eclipse has drift, field rotation and a moving Moon. Its 8-run ladder has ±12 % shutter errors,
±15 % haze from frame to frame, and haze gradients across the sky up to 8 %. One run's response
compresses from 45 % of full scale, and there are skylight, saturation and vignetting. Against the truth, the test requires
[33]:

- each run's measured exposure within 3 % plus the haze gradient;
- the merged brightness within 6 % at every distance from 1.0 to 3.0 solar radii;
- small-scale scatter, which would show seams between runs, under 0.3 %;
- the corona's structure correlated with the truth above 0.97 between 1.3 and 1.8 radii.

**Why.** Merging exposures needs each one's true exposure. A shutter's real speed differs from its
setting by several percent, and haze changes during totality, so the nominal exposure would leave steps
between runs. Measuring each run against its neighbour where both are well exposed gives the true ratio.
This is Debevec and Malik's approach of recovering radiance from differently exposed photographs, with
the camera's raw response taken as linear up to its knee [34].

### The looks

**Natural:** the inner corona is made neutral white, then mildly compressed toward the limb out to
`hdr.natural_compression_radius` (2.2 lunar radii), then given an asinh tone curve with its colour kept.
The sky's black point comes from beyond that radius [35]. **Enhanced:** radial normalisation (NRGF)
plus multi-scale detail in log space [36][37]. Where the signal-to-noise falls from 25 to 6,
the image fades to black [38].

**Why.** The eye sees the corona's inner structure and its long outer streamers together, which no
single tone curve can show. NRGF subtracts the typical brightness at each distance from the Sun and
divides by its spread, which takes out the steep fall with distance and shows the structure at every
height [37]. The detail step follows the spirit of Druckmüller's adaptive filters, which bring out
fine structure much as the eye adapts [39][36]. The common alternative is unsharp
masking with a radially blurred mask, which Druckmüller's adaptive filters were made to improve on
[39].

### The earthshine Moon

The Moon is stacked from the longest exposures, aligned on the Moon itself, with the same saturation
tapering and haze scaling as the corona stacks. Light scattered from the bright corona over the Moon's
face is modelled as a smooth radial profile plus angular terms, and taken out [40]. The test
requires the result to correlate with the true lunar pattern above 0.9, with a contrast-to-noise above 5
[33].

**Why.** The Moon's face during totality is lit only by sunlight reflected from Earth, far fainter than
the corona beside it, and light scattered from the corona would otherwise cover it. The test's measure
of detail-to-noise is what tells whether anything real is left [33].

## An annular eclipse

Every frame is taken through the solar filter, so the ring of fire is photographed like the partial
phases. The Sun and the Moon are fitted in every frame, and the Moon's motion across the Sun as a
straight line in time, which gives greatest eclipse and the internal contacts. The sharpest frames near
greatest eclipse, taken while the Moon moved at most `ring.max_motion_px` (1 px), are stacked
[41]. `ring_enhanced` divides out limb darkening, `I ∝ 1 − u(1 − μ)`, fitted on the ring, to show
sunspots and faculae [41][42]. The tests recover the Moon's speed within 10 % and the contact
times within 5 s on a synthetic annular eclipse [43].

**Why.** A ring's edges are sharp only while the Moon hasn't moved, so the stack is limited by the
Moon's motion. Limb darkening, the Sun's disc dimming toward its edge, hides faint structure near the
limb; a linear law fitted on the ring itself is the simplest that removes it [42].

## A lunar eclipse

Frames are grouped into moments: brackets taken less than `lunar.bracket_gap_s` (30 s) apart. Each
moment's frames are aligned on the Moon's centre and merged per unit exposure, each pixel weighted by its
photons and left out where saturated [44]. One tone curve per moment keeps the sunlit part near white
and the deepest shadow at `lunar.shadow_level`, by default 18 % of it, with colour balanced on the sunlit Moon
[45]. Each moment's umbral coverage is measured, and compared with the ephemeris it sets the
camera clock [44][46]. The test requires the coverage of every moment within 0.08 of the
ephemeris, the clock within 60 s and the camera's angle within 1.5° [11].

**Why.** The sunlit part of the Moon is hundreds to thousands of times brighter than the part in the
umbra, so one exposure can't hold both. Holding the shadow at a set fraction of the sunlit Moon shows
the red umbra beside the lit limb, as the eye sees it.

## The phase composite

1. **The camera clock:** the middle of totality in the frames is matched with mid-totality at the site,
   then refined from the partial phases' measured Sun–Moon separation; a phase whose Moon fit disagrees
   with the rest is left out [47].
2. **The phases:** `composite.phases` (10) moments, evenly spread from first contact to last; around each,
   the frames within `composite.stack_window_s` (30 s) are aligned on the Sun's disc and stacked [48].
3. **The camera's angle:** the direction from the Sun to the Moon in each phase, compared with the
   ephemeris, gives the camera's angle on the sky and its drift [49].
4. **Mirroring:** both the plain and the mirrored fit are tried. When the Moon's track misses the Sun's
   centre, the wrong one fits tens of degrees worse and the eclipse decides; when it crosses near the
   centre, the two fit within a degree, and the gear setup's **Mirrored** box decides. The eclipse
   decides when the wrong fit is at least 3 times and 2° worse [49].

The tests set a wrong camera clock and a drifting camera. The clock is recovered within 3 s, the angle
within 1° and its drift within 0.5° an hour. The Moon's direction is within 2° in at least 9 of the 10
phase pictures [50]. The mirroring rule is tested on central, partial-only and lunar eclipses [51].

**Why.** Camera clocks are rarely right to the second, and the composite needs each phase's true time to
lay the suns along their real track. The eclipse's own geometry, measured in the photographs, is a
better clock than any setting. A straight line through a circle's centre looks the same mirrored and
turned, which is why a central eclipse can't tell mirroring apart and the gear setup decides.

## The timelapse

The Sun is held still in the frame, turned zenith-up. Partial phases are stacked a few frames at a time,
each centred on a clean Sun built from all the stacks by correlation over shifts up to 4 % of the Sun's
radius [52]. The Moon is cut out along one smooth path fitted through all its measured positions
[53]. In totality each real frame is put in the HDR's brightness units, with the HDR result filling
saturated or faint parts and one tone curve for all [54].

The test, through seeing and in bursts, requires the Sun to stay within 0.5 px, the Moon's path within
2° of the ephemeris's direction, totality's brightness steady within 3 %, and visible beads [55].

**Why.** Fits of the Sun's limb on hazy or blurred stacks wobble by several pixels, and a gradient
search such as ECC wanders on a smooth, featureless disc [52]. Correlating with a clean Sun uses
its limb and sunspots together. One smooth path through all of the Moon's positions is steadier than any
single measurement. Putting every totality frame in the same brightness units keeps exposures that
differ 500-fold from flickering.

## The image scale from the eclipse

The Moon's radius during totality or annularity, or the Sun's fitted in the partial phases, against its
apparent size from the ephemeris gives the image scale [56]. For each frame, the limb is where
the brightness is half-way between the disc and the sky, in each direction. A frame counts when that was
found over at least 180° of the limb, with its points within 0.4 % of a circle [57]. The tests
recover a known telescope's focal length within 1 %, and a 3 % slip in the spacing halfway through
[58]; the gear check finds a setup's focal length within 2 % [59].

**Why.** An eclipse needs no stars to measure its scale: the Sun and the Moon are discs of known size.
Taking the limb at the half-way level makes the measurement independent of the exposure and the haze.

## References

1. Tests: [`eclipseproc/tests/eclipse_sim.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/tests/eclipse_sim.py) and [`lunar_sim.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/tests/lunar_sim.py).
2. J. Meeus (1998), *Astronomical Algorithms*, 2nd edition, Willmann-Bell: chapters 25, 32 and 47.
3. F. Espenak and J. Meeus (2006), *Five Millennium Canon of Solar Eclipses: −1999 to +3000*, NASA/TP-2006-214141, [NTRS 20070003587](https://ntrs.nasa.gov/citations/20070003587).
4. Code: [`astrocore/sunmoon.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/sunmoon.py#L1-L25).
5. D. Herald and R. W. Sinnott (2014), "Analysis of lunar crater timings, 1842-2011", *Journal of the British Astronomical Association* 124(5), 247-253, [britastro.org](https://britastro.org/?p=213568).
6. Code: [`astrocore/sunmoon.py, SHADOW_K`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/sunmoon.py#L461) and [`shadow`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/sunmoon.py#L476).
7. Test: [`eclipseproc/tests/ephem_check.py, contact times`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/tests/ephem_check.py#L53-L54), [`magnitude`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/tests/ephem_check.py#L77) and [`lunar contacts`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/tests/ephem_check.py#L96-L97).
8. J. D. Giorgini et al. (1996), "JPL's On-Line Solar System Data Service", [NASA Technical Reports Server 20060036597](https://ntrs.nasa.gov/citations/20060036597).
9. Code: [`eclipseproc/sessions.py, find_sessions`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/eclipseproc/sessions.py#L79), [`solar_session`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/eclipseproc/sessions.py#L242), [`shows_the_sun`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/eclipseproc/sessions.py#L191) and [`lunar_session`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/eclipseproc/sessions.py#L119).
10. Test: [`eclipseproc/tests/solar_date_check.py, sessions found by date`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/tests/solar_date_check.py#L172-L173).
11. Test: [`eclipseproc/tests/lunar_check.py, one lunar session among other nights`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/tests/lunar_check.py#L95), [`coverage`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/tests/lunar_check.py#L121) and [`clock and angle`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/tests/lunar_check.py#L142-L143).
12. Code: [`eclipseproc/inventory.py, classify_single`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/eclipseproc/inventory.py#L118) and [`temporal_pass`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/eclipseproc/inventory.py#L275).
13. Code: [`eclipseproc/inventory.py, set_aside_other_days`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/eclipseproc/inventory.py#L182).
14. Code: [`eclipseproc/inventory.py, eclipse_type`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/eclipseproc/inventory.py#L239).
15. Test: [`eclipseproc/tests/synthetic_check.py, exposure runs`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/tests/synthetic_check.py#L178), [`a hand override`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/tests/synthetic_check.py#L191) and [`a soft frame`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/tests/synthetic_check.py#L195).
16. Test: [`eclipseproc/tests/mixed_dates_check.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/tests/mixed_dates_check.py).
17. Code: [`eclipseproc/calibrate.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/eclipseproc/calibrate.py#L1-L31).
18. Test: [`eclipseproc/tests/calibration_check.py, the flat-fielded field`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/tests/calibration_check.py#L146).
19. R. Berry and J. Burnell (2005), *The Handbook of Astronomical Image Processing*, 2nd edition, Willmann-Bell, ISBN 978-0-943396-82-8.
20. Code: [`eclipseproc/hdr.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/eclipseproc/hdr.py#L1-L18).
21. Code: [`eclipseproc/align.py, reg_image`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/eclipseproc/align.py#L43).
22. H. Knutsson and C.-F. Westin (1993), "Normalized and differential convolution", *Proceedings of the IEEE Conference on Computer Vision and Pattern Recognition*, 515-523, [doi:10.1109/CVPR.1993.341081](https://doi.org/10.1109/CVPR.1993.341081).
23. Code: [`eclipseproc/align.py, solve`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/eclipseproc/align.py#L214) and [`align_pair`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/eclipseproc/align.py#L129).
24. G. D. Evangelidis and E. Z. Psarakis (2008), "Parametric image alignment using enhanced correlation coefficient maximization", *IEEE Transactions on Pattern Analysis and Machine Intelligence* 30(10), 1858-1865, [doi:10.1109/TPAMI.2008.113](https://doi.org/10.1109/TPAMI.2008.113).
25. Test: [`eclipseproc/tests/hdr_check.py, the Moon's track and the field rotation`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/tests/hdr_check.py#L245-L246), and [`a run placed by time`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/tests/hdr_check.py#L312).
26. M. Druckmüller (2009), "Phase correlation method for the alignment of total solar eclipse images", *The Astrophysical Journal* 706, 1605-1608, [2009ApJ...706.1605D](https://ui.adsabs.harvard.edu/abs/2009ApJ...706.1605D).
27. "Mapping ground-based coronagraphic images to Helioprojective-Cartesian coordinate system by image registration" (2025), [arXiv:2507.17670](https://arxiv.org/abs/2507.17670): its review of eclipse alignment methods.
28. Code: [`eclipseproc/hdr.py, _stack_run`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/eclipseproc/hdr.py#L172).
29. Code: [`eclipseproc/hdr.py, exposure_factors`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/eclipseproc/hdr.py#L295).
30. Code: [`eclipseproc/hdr.py, gain_fields`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/eclipseproc/hdr.py#L340).
31. Code: [`eclipseproc/hdr.py, linearity`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/eclipseproc/hdr.py#L416).
32. Code: [`eclipseproc/hdr.py, merge`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/eclipseproc/hdr.py#L469).
33. Test: [`eclipseproc/tests/hdr_check.py, exposures`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/tests/hdr_check.py#L235), [`brightness and seams`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/tests/hdr_check.py#L297-L298), [`structure`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/tests/hdr_check.py#L304) and [`the earthshine`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/tests/hdr_check.py#L315), [`its pattern`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/tests/hdr_check.py#L339).
34. P. E. Debevec and J. Malik (1997), "Recovering high dynamic range radiance maps from photographs", *Proceedings of SIGGRAPH 97*, 369-378, [doi:10.1145/258734.258884](https://doi.org/10.1145/258734.258884).
35. Code: [`eclipseproc/render.py, look_natural`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/eclipseproc/render.py#L240) and [`natural_params`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/eclipseproc/render.py#L183).
36. Code: [`eclipseproc/render.py, look_enhanced`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/eclipseproc/render.py#L305) and [`its note`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/eclipseproc/render.py#L7-L8).
37. H. Morgan, S. R. Habbal and R. Woo (2006), "The depiction of coronal structure in white-light images", *Solar Physics* 236, 263-272, [doi:10.1007/s11207-006-0113-6](https://doi.org/10.1007/s11207-006-0113-6).
38. Code: [`eclipseproc/render.py, quality_map`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/eclipseproc/render.py#L82).
39. M. Druckmüller, V. Rušin and M. Minarovjech (2006), "A new numerical method of total solar eclipse photography processing", *Contributions of the Astronomical Observatory Skalnaté Pleso* 36, 131-148, [2006CoSka..36..131D](https://ui.adsabs.harvard.edu/abs/2006CoSka..36..131D).
40. Code: [`eclipseproc/render.py, earthshine_layer`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/eclipseproc/render.py#L398).
41. Code: [`eclipseproc/ring.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/eclipseproc/ring.py#L1-L26) and [`the limb darkening`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/eclipseproc/ring.py#L141-L142).
42. D. F. Gray (2005), *The Observation and Analysis of Stellar Photospheres*, 3rd edition, Cambridge University Press: limb darkening.
43. Test: [`eclipseproc/tests/annular_check.py, the Moon's speed and the contacts`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/tests/annular_check.py#L197-L198).
44. Code: [`eclipseproc/lunar.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/eclipseproc/lunar.py#L1-L23) and [`merge_moment`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/eclipseproc/lunar.py#L136).
45. Code: [`eclipseproc/lunar.py, tone`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/eclipseproc/lunar.py#L310).
46. Code: [`eclipseproc/composite.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/eclipseproc/composite.py#L1-L23).
47. Code: [`eclipseproc/composite.py, solve_clock`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/eclipseproc/composite.py#L285).
48. Code: [`eclipseproc/composite.py, _stack_phase`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/eclipseproc/composite.py#L73).
49. Code: [`eclipseproc/composite.py, solve_camera_angle`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/eclipseproc/composite.py#L212).
50. Test: [`eclipseproc/tests/composite_check.py, the clock and the camera's angle`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/tests/composite_check.py#L170-L176), and [`the Moon's direction`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/tests/composite_check.py#L191).
51. Test: [`eclipseproc/tests/mirror_check.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/tests/mirror_check.py).
52. Code: [`eclipseproc/timelapse.py, _align_shift`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/eclipseproc/timelapse.py#L231).
53. Code: [`eclipseproc/timelapse.py, _moon_track`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/eclipseproc/timelapse.py#L314) and [`_path_model`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/eclipseproc/timelapse.py#L272).
54. Code: [`eclipseproc/timelapse.py, _totality_frames`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/eclipseproc/timelapse.py#L712).
55. Test: [`eclipseproc/tests/timelapse_check.py, the Sun held still`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/tests/timelapse_check.py#L314), [`the Moon's path`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/tests/timelapse_check.py#L321), [`totality steady`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/tests/timelapse_check.py#L326) and [`the beads`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/tests/timelapse_check.py#L334).
56. Code: [`eclipseproc/inventory.py, plate_scale`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/eclipseproc/inventory.py#L493).
57. Code: [`eclipseproc/gearcheck.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/eclipseproc/gearcheck.py).
58. Test: [`eclipseproc/tests/frame_focal_check.py, a known telescope`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/tests/frame_focal_check.py#L110) and [`a 3 % slip`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/tests/frame_focal_check.py#L123).
59. Test: [`eclipseproc/tests/gear_check.py, the focal length from the Moon`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/eclipseproc/tests/gear_check.py#L122).
