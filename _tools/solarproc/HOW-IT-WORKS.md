# How solar processing works

This page explains what solar processing does at each step, why it does it that way, and what else
could have been done. Each method states the problem it solves, the reason for the choice, and the main
alternatives, with references. A claim about AstroProc's own results cites the test that checks it, on
synthetic captures with a known answer. How to run the tool is in [its guide](README.md).

Much of the work is shared with lunar processing and planetary processing, and lives in astrocore. Where
a method is the same as for the planets, this page says so and links to
[How planetary processing works](../planetproc/HOW-IT-WORKS.md) for the details.

## Lucky imaging

**The problem.** The air above a telescope blurs and moves the picture many times a second. The Sun is
worse than the night sky here, since it heats the ground and the air in the daytime.

**The method.** Solar processing films many short frames, keeps the sharpest moments of each part of the
disc, and stacks them [1][2]. This is the same lucky imaging that planetary processing does,
with the same stacker and alignment points: see
[Lucky imaging](../planetproc/HOW-IT-WORKS.md#lucky-imaging) and
[Alignment](../planetproc/HOW-IT-WORKS.md#alignment) there [3].

## Calibration and flats

**The problem.** Dust on the sensor, the darkening towards the edges of the field, and the rings and
uneven field of a solar filter all stay put on the sensor while the Sun moves across it. A whole Sun
fills most of the frame, so these show more than on a small planet.

**The method.** A master flat is the sigma-clipped mean of a flat video's frames, less its flat-dark,
scaled to 1. Every frame is divided by it after the dark is taken off [4]. A sensor's two green
pixels share one scale, so that the flat takes out the small difference between them. The test puts a
known vignette, dust shadows and rings into a capture and checks that dividing by the flat takes them
out; another shows that leaving out the flat-dark leaves an error [5]. A flat from another session
is checked for dust, and a dusty one gives a warning [6].

**Why.** A flat measures the actual light path, with its own dust and filter, so it corrects what is
there; this is the standard method [7]. The alternatives are to model the field, for example by
fitting a smooth surface to the disc, or to leave the field alone. A model can't follow dust shadows, and
on a disc that fills the frame it can't tell the vignette from the Sun's own limb darkening.

## Following the disc, and close-ups on their texture

**The problem.** The stacker has to know where the Sun is in every frame. A whole disc has a sharp limb
to follow. A close-up of the surface has no limb, and its large scales are the vignette and the filter's
unevenness, which don't move with the Sun.

**The method.** A whole disc's limb is measured on a few frames spread through the capture, and the disc is then followed frame by frame by the centre of its lit part [8]. A close-up is
aligned on its texture: the frames are high-passed first, so the large scales fixed to the sensor are
taken out, and then cross-correlated as planetary processing does [9]. With a ringed vignette fixed
to the sensor and known shifts, the test requires every shift to be found within 0.1 px [10].

**Why.** The granulation and sunspots move with the Sun; the vignette doesn't. Correlating on the
high-passed frames uses what moves. Solar physicists track granulation the same way, by local cross-
correlation [11]. The alternative of correlating the frames as they are can lock onto the vignette
instead; the test shows high-passing does at least as well [10].

## Finding the limb

**The problem.** Sharpening, limb darkening, the gear check and the crop all need the Sun's centre and
radius, to a fraction of a percent. Part of the disc may be off the frame, or covered by the Moon.

**The method.** The disc is found by RANSAC on the outline of the lit part, then refined by least squares
on the limb found along many directions [12]. RANSAC fits a model to the points that agree with it
and ignores the rest [13]. The test requires the radius within 0.4 % and the centre within 0.5 % of
the radius, for a whole Sun, an arc with the centre off the frame, and a Sun larger than the frame
[14].

**Why.** A circle fit to all the outline points would be pulled by sunspots near the limb or by the
Moon's edge; RANSAC leaves those points out. One alternative is the centroid of the lit area, which
fails on an arc or a covered disc. Another is the Hough transform for circles [15], which searches a
grid of centres and radii and is slower for the same precision.

## Checking the gear

**The problem.** A wrong gear setup gives a wrong image scale. Everything that uses the scale is then
wrong, and nothing in the picture shows it.

**The method.** The Sun's radius measured in pixels is compared with the radius its distance that day
and the setup's image scale give. More than 10 % apart is a mismatch, and the run pauses with the focal
length the measurement implies [16]. The end-to-end check pauses on a wrong setup and continues
with `--gear-confirmed` [17].

**Why.** The Sun's size is known for every moment from the ephemeris, so it is a ruler in every capture.
The alternative is to trust the headers, which hold no focal length for a camera on a telescope.

## Sharpening

**The problem.** The stack is still blurred by the air and the telescope. Sharpening too much raises the
noise and makes rings at the limb.

**The method.** The blur is measured across the limb, from the width of the edge, as the size of a
Gaussian [18]. The limb darkening is divided out first, since it is no blur. The filter undoes that blur
at each spatial frequency only as far as the stack's signal stands above its noise there, and holds the
limb so that it doesn't ring [19]. A close-up with no limb takes an assumed blur, and the report says
so [20]. The test on a synthetic Sun blurred by 1.5 px requires the measured blur between 1.0 and
2.2 px [21]; another checks that the limb gets steeper with no dark ring outside it [22].

**Why.** A filter weighted by the signal-to-noise ratio is the Wiener filter's idea: restore what the data
supports and no more [23]. Measuring the blur on the limb fits it to this capture instead of a
fixed guess. The alternatives are an unsharp mask or wavelet sharpening,
as in RegiStax, both set by hand. Iterative deconvolution such as Richardson-Lucy [24][25] is
another; it raises the noise as it iterates unless it is stopped or regularised [26].

## Limb darkening

**The problem.** The Sun's disc is darker towards its edge, since we see higher, cooler layers there. The
darkening is real, but it can hide the faculae near the limb.

**The method.** The disc's median brightness in rings is fitted with the quadratic law
`I(μ) = I0 (1 − a (1 − μ) − b (1 − μ)²)`, where μ is the cosine of the angle from the disc's centre
[27]. The fit is always reported. `finish.flatten_limb` divides it out from 0 (as it looks) to 1 (an evenly
lit disc). The test fits synthetic Suns with known laws and requires `a` and `b` within 0.05, and a
flattened disc even to 2 % [28].

**Why.** The quadratic law is a common fit to measured solar limb darkening [29]. Medians in rings
are not moved by sunspots and faculae. The alternatives are a radial gradient drawn by hand, or a
higher-order polynomial, which follows the noise near the limb.

## Contrast and colour

**The method.** The detail at the scale of the granules and above is raised by `finish.contrast`, kept off
the limb so that the step there doesn't ring [30]. The colour is grey, a fixed warm tint, or the
camera's own.

**Why.** White light through a solar filter has no colour of its own worth keeping: the filter sets it.
Grey is the honest default; the tint is a judgement for those who want the Sun to look warm.

## Which way is north

**The problem.** Which way north lies in a frame depends on how the camera sat on the telescope, which
nothing in the frame records. A solar frame has no stars to plate-solve.

**The method.** With `finish.camera_pa_deg`, the camera's angle is given. Otherwise, with the mount's
tracking off, the disc drifts due west across the frames, and the direction of that drift gives north
[31]. A star diagonal's mirror image is turned back first. For the Sun's own north, the picture is
then turned by the position angle of its axis, P, from the ephemeris [32]. The test checks north from a
known drift within 0.5° [33], and the end-to-end check requires the turn within 3° of −P [34].

**Why.** The drift is in every untracked capture and needs no extra input. Plate solving, which finds
north on the night sky, has no stars to use here [7]. With tracking on, the disc barely moves, so no
direction is guessed and the picture stays as shot, with a warning.

## Mosaics

**The problem.** A close-up shows more detail than a whole disc, but only part of the Sun.

**The method.** The panels are aligned on their overlaps, by shift and rotation. Every panel's place is
solved from all the pairs at once by weighted least squares. A gain and offset are fitted to match their
brightness, and the seams are blended [35]. The assembled disc is checked against the Sun's size from
the ephemeris. The tests require the panels' places within 0.3 px and the seams' brightness steps under
1 % after matching [36].

**Why.** Solving all the pairs at once spreads the error, where chaining panel to panel adds it up; this
is the global registration of image stitching [37]. The multi-band blend joins panels of different
sharpness without a visible seam [38]. The alternative is to feather the seams only, which the test
shows agrees closely on well-matched panels [39].

## Eclipses

**The problem.** During an eclipse the Moon covers part of the Sun. A stack and a limb fit that don't know
this go wrong, and eclipse captures want their own results: the phase composite and the corona.

**The method.** A capture is handed to eclipse processing when it falls between first and last contact
where it was taken, from the frames' GPS or your site [40]. The contacts come from the built-in
ephemeris [32][41]. A capture also counts when its GPS puts it where an eclipse was seen within
17 hours, or its folder is named for a solar eclipse within 17 hours of one. The tests check the windows
and the hand-off [42].

**Why.** A camera's clock is often set to the home time zone on a trip, so a strict window at the place
could miss a real eclipse. 17 hours is eclipse processing's own window, wide enough for a clock left on
another time zone; the width is a judgement. The
alternative, asking you to sort eclipse captures by hand, is what the hands-off tools set out to avoid.

## Capture advice: sampling

**The method.** The focal ratio is compared with the pixel size: 3 to 5 times the pixel size in
micrometres samples best [43]. It only advises.

**Why.** Sampling theory asks for at least two samples across the finest detail the telescope passes
[44]; the range is a judgement that leaves room for the seeing.

## References

1. D. L. Fried (1978), "Probability of getting a lucky short-exposure image through turbulence", *Journal of the Optical Society of America* 68(12), 1651-1658, [doi:10.1364/JOSA.68.001651](https://doi.org/10.1364/JOSA.68.001651).
2. N. M. Law, C. D. Mackay and J. E. Baldwin (2006), "Lucky imaging: high angular resolution imaging in the visible from the ground", *Astronomy & Astrophysics* 446(2), 739-745, [doi:10.1051/0004-6361:20053695](https://doi.org/10.1051/0004-6361:20053695).
3. Code: [`astrocore/lucky/stack.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/lucky/stack.py). Test: [`astrocore/tests/test_lucky_sun.py, test_whole_sun_extracted_followed_and_stacked`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/tests/test_lucky_sun.py#L33).
4. Code: [`astrocore/lucky/flats.py, master_flat`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/lucky/flats.py#L104) and [`astrocore/lucky/flats.py, attach`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/lucky/flats.py#L140).
5. Tests: [`astrocore/tests/test_lucky_flats.py, test_the_flat_takes_out_vignetting_dust_and_rings`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/tests/test_lucky_flats.py#L83); [`astrocore/tests/test_lucky_flats.py, test_the_flat_dark_matters`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/tests/test_lucky_flats.py#L132).
6. Code: [`astrocore/lucky/flats.py, check`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/lucky/flats.py#L241). Test: [`astrocore/tests/test_calcheck.py, test_lucky_flat_check_from_a_match`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/tests/test_calcheck.py#L127).
7. R. Berry and J. Burnell (2005), *The Handbook of Astronomical Image Processing*, 2nd edition, Willmann-Bell, ISBN 978-0-943396-82-8.
8. Code: [`astrocore/lucky/stack.py, extract_disc`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/lucky/stack.py#L156). Test: [`astrocore/tests/test_lucky_sun.py, test_whole_sun_extracted_followed_and_stacked`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/tests/test_lucky_sun.py#L33).
9. Code: [`astrocore/lucky/align.py, highpass`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/lucky/align.py#L38) and [`astrocore/lucky/stack.py, extract_surface`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/lucky/stack.py#L81).
10. Test: [`astrocore/tests/test_lucky.py, test_registration_on_surface_detail`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/tests/test_lucky.py#L245).
11. L. J. November and G. W. Simon (1988), "Precise proper-motion measurement of solar granulation", *The Astrophysical Journal* 333, 427-442, [doi:10.1086/166758](https://doi.org/10.1086/166758).
12. Code: [`astrocore/disks.py, fit_limb`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/disks.py#L318).
13. M. A. Fischler and R. C. Bolles (1981), "Random sample consensus: a paradigm for model fitting with applications to image analysis and automated cartography", *Communications of the ACM* 24(6), 381-395, [doi:10.1145/358669.358692](https://doi.org/10.1145/358669.358692).
14. Test: [`astrocore/tests/test_disks.py, test_the_suns_limb_whole_arc_or_larger_than_the_frame`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/tests/test_disks.py#L50).
15. R. O. Duda and P. E. Hart (1972), "Use of the Hough transformation to detect lines and curves in pictures", *Communications of the ACM* 15(1), 11-15, [doi:10.1145/361237.361242](https://doi.org/10.1145/361237.361242).
16. Code: [`astrocore/lucky/gearcheck.py, SCALE_TOLERANCE`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/lucky/gearcheck.py#L32) and [`astrocore/lucky/gearcheck.py, disc_check`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/lucky/gearcheck.py#L217). Test: [`astrocore/tests/test_lucky_sun.py, test_disc_check_against_the_ephemeris`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/tests/test_lucky_sun.py#L162).
17. Test: [`solarproc/tests/synthetic_check.py, a wrong setup pauses the run, and --gear-confirmed carries on`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/solarproc/tests/synthetic_check.py#L204).
18. Code: [`astrocore/lucky/sharpen.py, estimate_psf_sigma`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/lucky/sharpen.py#L21).
19. Code: [`astrocore/lucky/sharpen.py, sharpen_disc`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/lucky/sharpen.py#L66), [`astrocore/lucky/sharpen.py, signal_weight`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/lucky/sharpen.py#L160) and [`astrocore/lucky/sharpen.py, hold_limb`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/lucky/sharpen.py#L184).
20. Test: [`solarproc/tests/test_solarproc.py, test_close_up_takes_an_assumed_blur`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/solarproc/tests/test_solarproc.py#L73).
21. Test: [`solarproc/tests/test_solarproc.py, test_blur_measured_without_the_limb_darkening`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/solarproc/tests/test_solarproc.py#L52).
22. Test: [`astrocore/tests/test_lucky.py, test_sharpening_undoes_blur_and_holds_the_limb`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/tests/test_lucky.py#L137).
23. R. C. Gonzalez and R. E. Woods (2018), *Digital Image Processing*, 4th edition, Pearson: chapter 5, minimum mean square error (Wiener) filtering.
24. W. H. Richardson (1972), "Bayesian-based iterative method of image restoration", *Journal of the Optical Society of America* 62(1), 55-59, [doi:10.1364/JOSA.62.000055](https://doi.org/10.1364/JOSA.62.000055).
25. L. B. Lucy (1974), "An iterative technique for the rectification of observed distributions", *The Astronomical Journal* 79(6), 745-754, [doi:10.1086/111605](https://doi.org/10.1086/111605).
26. J.-L. Starck, E. Pantin and F. Murtagh (2002), "Deconvolution in astronomy: a review", *Publications of the Astronomical Society of the Pacific* 114, 1051-1069, [doi:10.1086/342606](https://doi.org/10.1086/342606).
27. Code: [`astrocore/disks.py, limb_darkening`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/disks.py#L383) and [`solarproc/finish.py, tone`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/solarproc/solarproc/finish.py#L77).
28. Tests: [`astrocore/tests/test_disks.py, test_limb_darkening_and_flattening`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/tests/test_disks.py#L83); [`solarproc/tests/test_solarproc.py, test_limb_darkening_kept_or_flattened`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/solarproc/tests/test_solarproc.py#L40).
29. H. Neckel and D. Labs (1994), "Solar limb darkening 1986-1990 (λλ 303 to 1099 nm)", *Solar Physics* 153, 91-114, [doi:10.1007/BF00712494](https://doi.org/10.1007/BF00712494).
30. Code: [`solarproc/finish.py, tone`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/solarproc/solarproc/finish.py#L77). Test: [`solarproc/tests/test_solarproc.py, test_crop_rotation_and_colour`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/solarproc/tests/test_solarproc.py#L58).
31. Code: [`astrocore/lucky/orient.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/lucky/orient.py) and [`astrocore/lucky/disctool.py, north`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/lucky/disctool.py#L474).
32. J. Meeus (1998), *Astronomical Algorithms*, 2nd edition, Willmann-Bell: chapters 25, 29, 32 and 47. Code: [`astrocore/sunmoon.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/sunmoon.py). Test: [`astrocore/tests/test_sunmoon.py, test_sun_disc_example_29a`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/tests/test_sunmoon.py#L68).
33. Test: [`astrocore/tests/test_lucky_sun.py, test_north_from_drift_and_camera_angle`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/tests/test_lucky_sun.py#L178).
34. Test: [`solarproc/tests/synthetic_check.py, the turn to the Sun's north`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/solarproc/tests/synthetic_check.py#L151).
35. Code: [`astrocore/mosaic.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/mosaic.py).
36. Test: [`astrocore/tests/test_mosaic.py, test_moon_poses_seams_and_disc`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/tests/test_mosaic.py#L116).
37. R. Szeliski (2006), "Image alignment and stitching: a tutorial", *Foundations and Trends in Computer Graphics and Vision* 2(1), 1-104, [doi:10.1561/0600000009](https://doi.org/10.1561/0600000009).
38. P. J. Burt and E. H. Adelson (1983), "A multiresolution spline with application to image mosaics", *ACM Transactions on Graphics* 2(4), 217-236, [doi:10.1145/245.247](https://doi.org/10.1145/245.247).
39. Test: [`astrocore/tests/test_mosaic.py, test_feather_and_multiband_agree`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/tests/test_mosaic.py#L144).
40. Code: [`astrocore/lucky/disctool.py, eclipse_of`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/lucky/disctool.py#L184) and [`astrocore/sunmoon.py, NEAR_ECLIPSE_H`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/sunmoon.py#L899).
41. F. Espenak and J. Meeus (2006), *Five Millennium Canon of Solar Eclipses: −1999 to +3000*, NASA/TP-2006-214141, [NTRS 20070003587](https://ntrs.nasa.gov/citations/20070003587).
42. Tests: [`astrocore/tests/test_lucky_sun.py, test_eclipse_windows`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/tests/test_lucky_sun.py#L211); [`astrocore/tests/test_lucky_sun.py, test_eclipse_near`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/tests/test_lucky_sun.py#L223); [`astrocore/tests/test_lucky_sun.py, test_eclipse_handoff_away_from_the_saved_site`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/tests/test_lucky_sun.py#L240).
43. Code: [`astrocore/advisor.py, capture_advice`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/advisor.py#L521). Test: [`astrocore/tests/test_advisor.py, test_lucky_sampling`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/tests/test_advisor.py#L37).
44. C. E. Shannon (1949), "Communication in the presence of noise", *Proceedings of the IRE* 37(1), 10-21, [doi:10.1109/JRPROC.1949.232969](https://doi.org/10.1109/JRPROC.1949.232969).
