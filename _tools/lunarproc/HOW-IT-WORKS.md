# How lunar processing works

This page explains what lunar processing does at each step, why it does it that way, and what else could
have been done. Each method states the problem it solves, the reason for the choice, and the main
alternatives, with references. A claim about AstroProc's own results cites the test that checks it, on
synthetic captures with a known answer. How to run the tool is in [its guide](README.md).

Lunar processing shares most of its work with solar processing, in astrocore. These steps are the same,
and are explained on [How solar processing works](../solarproc/HOW-IT-WORKS.md):

- [lucky imaging](../solarproc/HOW-IT-WORKS.md#lucky-imaging), with planetary processing's stacker;
- [calibration and flats](../solarproc/HOW-IT-WORKS.md#calibration-and-flats);
- [close-ups aligned on their texture](../solarproc/HOW-IT-WORKS.md#following-the-disc-and-close-ups-on-their-texture),
  the craters here;
- [checking the gear](../solarproc/HOW-IT-WORKS.md#checking-the-gear) against the disc's size;
- [mosaics](../solarproc/HOW-IT-WORKS.md#mosaics);
- [capture advice on sampling](../solarproc/HOW-IT-WORKS.md#capture-advice-sampling).

What is the Moon's own is below.

## Finding the Moon at any phase

**The problem.** The Moon is a whole disc only at full. Otherwise the lit part is bounded by the bright
limb on one side and the terminator on the other. The terminator is soft and curved, and a circle fitted
to the whole outline goes wrong.

**The method.** The circle is fitted by RANSAC to the sharp edges only, with the whole lit part inside it,
then refined on the directions where the limb itself is lit and in the frame [1][2]. The test
requires the radius within 0.5 % at phases from nearly full to a thin crescent [3].

**Why.** The bright limb is the only part of the outline on the Moon's true circle. The alternative is the
two-arc fit that eclipse processing uses for the Moon over the Sun. It takes a crescent's terminator for
an eclipsing body, and its radius drifts outwards; the test shows that failure next to the fit used here
[4].

## Sharpening on the lit limb

**The problem.** The blur is measured across the limb, as for the Sun. But the Moon's dark limb and its
terminator are edges too, and they are soft for reasons that have nothing to do with the blur.

**The method.** The blur is measured only on the part of the limb within a few pixels of the lit part
[5], then undone as far as the noise allows, as solar processing does
([Sharpening](../solarproc/HOW-IT-WORKS.md#sharpening)). On a synthetic Moon blurred by 1.6 px, the test
requires the blur measured on the lit limb within 0.45 px of it [6].

**Why.** Measuring on the whole edge would mix in the terminator's soft shading and overestimate the blur,
which would then oversharpen. The lit limb is a true edge of the Moon's disc, blurred only by the air and
the telescope.

## Lifting the terminator

**The problem.** The Moon's surface is lit most brightly near the bright limb and falls off to almost
nothing at the terminator. The craters near the terminator, with their long shadows, are often the most
detailed part of the picture, and they end up nearly black.

**The method.** The brightness is split, on a log scale, into its slow change across the disc and the
detail on top of it. The slow change is lifted by `finish.terminator_lift`, from 0 to 1, up to 30 times at
most, and the detail is kept [7]. The lift fades out below the lit part, so the night side and the sky
stay dark. The test requires a lift of more than 2 times where the ground is dimmest, a wider spread of brightness on
the lit ground, and the night side left under 5 % of white [8].

**Why.** On a log scale, the slow change is the light falling on the ground, and the detail is the
ground's own shading. Lifting one and keeping the other is the base-and-detail split that tone mapping
uses for high-dynamic-range pictures [9]. The alternatives are a global curve, such as a stronger gamma, which
lifts the shadows inside the craters as much as the ground and flattens them; or several exposures merged,
which needs captures taken for it.

## The mineral Moon

**The problem.** The Moon's colours are real but faint: the titanium-rich maria lean blue and other ground
leans orange-brown, by a few percent [10]. Raising the saturation shows them, but raises the colour
noise and any coloured fringe just as much.

**The method.** The steps go in an order that keeps those down [11]:

1. Red and blue are aligned onto green to a fraction of a pixel, since the air's dispersion leaves them
   apart and saturation would turn that into coloured rims.
2. Each channel is scaled so that the Moon's median colour is grey.
3. The picture is split into brightness and colour ratios, and the ratios are smoothed, wider than the
   detail, so the colour noise goes while the brightness keeps every detail.
4. The ratios' distance from grey is multiplied by `finish.saturation`.

The test requires the colour raised more than 2.5 times while its noise rises less than 2 times, and the
brightness unchanged within 2 % [12].

**Why.** The eye takes detail from brightness and much less from colour, so colour can be smoothed where
brightness can't. That is also the idea behind LRGB imaging [13]. The alternative, raising the
saturation of the picture as it is, raises the colour noise as much as the colour.

## Colour from a mono camera

**The problem.** A mono camera behind a filter wheel takes the Moon once per filter, minutes apart. On an
alt-az mount the field turns between them, and each stack has its own small warp from its alignment points.
Laid on top of each other as they are, the channels give coloured fringes on every crater rim.

**The method.** Each channel is turned and shifted onto the luminance, else green, found on the detail as
mosaic panels are. What is left is taken out by a smoothed optical flow (OpenCV's dense inverse search)
[14][15]. With a luminance, the brightness and detail are the luminance's and the colour comes from
red, green and blue. The test turns the channels by known angles and requires the angles within 0.1° and
the channels within 0.1 px after alignment [16].

**Why.** A turn and a shift take out the large motion, which the flow could follow only poorly. The flow,
smoothed over 8 px, takes out only a slow warp, not the detail. The alternative of shifting the channels
only, as for a single colour capture, leaves the field rotation in.

## Which way is north

**The problem.** As for the Sun, nothing in a frame says which way north lies. The Moon has two more
difficulties: it moves among the stars by about its own width an hour, and with the mount tracking there
is no drift at all.

**The method.** With the camera's angle given, that is used. Otherwise, with tracking off, the disc's drift
gives west, corrected for the Moon's own motion, which turns the drift by about a degree [17]. Failing
that, the lit side gives north: the bright limb's position angle comes from the ephemeris, and the lit part
lies towards it [18][19]. At full there is no lit side to read, and none is guessed. The tests
require the Moon's drift offset between 0.1° and 3°, and north from the lit side within 3° [20].

**Why.** The drift is the most direct measure, and the lit side works with any mount. Plate solving has
no stars to use, as for the Sun.

## Phase, libration and colongitude

**The method.** The phase, the bright limb's position angle, libration and the colongitude come from the
built-in ephemeris, as seen from your site, from Meeus's chapters on the Moon [19]. The test requires
Meeus's own worked examples to within their printed precision [21]. The lit share of the disc is also
measured; when it differs from the ephemeris's by more than 15 % of the disc, a warning asks whether the capture's time
is right [22].

**Why.** These numbers are what an observer records with a lunar picture, and the time is all they need.
A wrong camera clock is a common error, and the lit share catches it from the picture alone.

## Lunar eclipses

**The method.** A capture between the first and last penumbral contacts of a lunar eclipse is handed to
eclipse processing [23]. Unlike a solar eclipse, a lunar eclipse looks the same from everywhere the
Moon is up, so no site is needed [24]. The test checks the windows [25].

## References

1. Code: [`astrocore/disks.py, fit_limb`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/disks.py#L318).
2. M. A. Fischler and R. C. Bolles (1981), "Random sample consensus: a paradigm for model fitting with applications to image analysis and automated cartography", *Communications of the ACM* 24(6), 381-395, [doi:10.1145/358669.358692](https://doi.org/10.1145/358669.358692).
3. Test: [`astrocore/tests/test_disks.py, test_the_moon_at_any_phase`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/tests/test_disks.py#L60).
4. Test: [`astrocore/tests/test_disks.py, test_the_old_fit_drifts_on_a_crescent_and_calls_its_terminator_a_moon`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/tests/test_disks.py#L70).
5. Code: [`lunarproc/finish.py, lit_limb`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/lunarproc/lunarproc/finish.py#L58) and [`astrocore/lucky/sharpen.py, estimate_psf_sigma`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/lucky/sharpen.py#L21).
6. Test: [`astrocore/tests/test_lucky_moon.py, test_psf_measured_on_the_lit_limb_only`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/tests/test_lucky_moon.py#L97).
7. Code: [`lunarproc/finish.py, tone`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/lunarproc/lunarproc/finish.py#L109) and [`MAX_LIFT`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/lunarproc/lunarproc/finish.py#L35).
8. Test: [`lunarproc/tests/test_lunarproc.py, test_terminator_lift_brings_up_the_dim_ground`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/lunarproc/tests/test_lunarproc.py#L40).
9. F. Durand and J. Dorsey (2002), "Fast bilateral filtering for the display of high-dynamic-range images", *ACM Transactions on Graphics* 21(3), 257-266, [doi:10.1145/566654.566574](https://doi.org/10.1145/566654.566574).
10. M. P. Charette, T. B. McCord, C. Pieters and J. B. Adams (1974), "Application of remote spectral reflectance measurements to lunar geology classification and determination of titanium content of lunar soils", *Journal of Geophysical Research* 79(11), 1605-1613, [doi:10.1029/JB079i011p01605](https://doi.org/10.1029/JB079i011p01605).
11. Code: [`astrocore/lucky/colour.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/lucky/colour.py).
12. Test: [`astrocore/tests/test_lucky_moon.py, test_mineral_raises_colour_keeps_brightness`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/tests/test_lucky_moon.py#L170).
13. R. Berry and J. Burnell (2005), *The Handbook of Astronomical Image Processing*, 2nd edition, Willmann-Bell, ISBN 978-0-943396-82-8.
14. Code: [`astrocore/lucky/lrgb.py, register`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/lucky/lrgb.py#L161), [`astrocore/lucky/lrgb.py, local_flow`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/lucky/lrgb.py#L136) and [`astrocore/lucky/lrgb.py, combine`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/lucky/lrgb.py#L227).
15. T. Kroeger, R. Timofte, D. Dai and L. Van Gool (2016), "Fast optical flow using dense inverse search", *Computer Vision – ECCV 2016*, Lecture Notes in Computer Science 9908, 471-488, [doi:10.1007/978-3-319-46493-0_29](https://doi.org/10.1007/978-3-319-46493-0_29).
16. Test: [`astrocore/tests/test_lucky_moon.py, test_register_and_combine_lrgb`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/tests/test_lucky_moon.py#L151).
17. Code: [`astrocore/lucky/orient.py, drift_offset_deg`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/lucky/orient.py#L80) and [`astrocore/lucky/disctool.py, north`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/lucky/disctool.py#L474).
18. Code: [`astrocore/lucky/orient.py, north_from_bright_limb`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/lucky/orient.py#L173).
19. J. Meeus (1998), *Astronomical Algorithms*, 2nd edition, Willmann-Bell: chapters 47, 48 and 53. Code: [`astrocore/sunmoon.py, moon_disc`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/sunmoon.py#L744).
20. Tests: [`astrocore/tests/test_lucky_moon.py, test_drift_offset_moon_and_sun`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/tests/test_lucky_moon.py#L69); [`astrocore/tests/test_lucky_moon.py, test_north_from_the_lit_side`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/tests/test_lucky_moon.py#L54).
21. Test: [`astrocore/tests/test_sunmoon.py, test_moon_disc_examples_48a_53a`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/tests/test_sunmoon.py#L103).
22. Code: [`lunarproc/pipeline.py, the lit share`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/lunarproc/lunarproc/pipeline.py#L94) and [`astrocore/disks.py, lit_share`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/disks.py#L443).
23. Code: [`astrocore/sunmoon.py, eclipse_at`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/sunmoon.py#L862).
24. F. Espenak and J. Meeus (2009), *Five Millennium Canon of Lunar Eclipses: −1999 to +3000*, NASA/TP-2009-214172, [eclipse.gsfc.nasa.gov/SEpubs/5MCLE.html](https://eclipse.gsfc.nasa.gov/SEpubs/5MCLE.html).
25. Test: [`astrocore/tests/test_lucky_sun.py, test_eclipse_windows`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/tests/test_lucky_sun.py#L211).
