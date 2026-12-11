# How comet processing works

This page explains the methods behind [comet processing](README.md): what each step does, why it is
done that way, where the method comes from, and which test checks it. It is for readers who want to
know how far to trust a result, and for contributors. You don't need it to use the tool.

The words it uses are in the [glossary](../docs/GLOSSARY.md). The settings it names are listed, with
their defaults, in the guide's [Settings](README.md#settings). Calibration, the stack's clipping, the
fixed-pattern removal, trail masking and the night reports are astrocore's, shared with deep-sky
processing, and are explained in [How deep-sky processing works](../deepskyproc/HOW-IT-WORKS.md).

Most checks quoted here come from `tests/synthetic_check.py`. It renders a synthetic comet whose centre
saturates, with an ion tail, moving against a sparse star field. The mount drifts, rotates a little and
is re-centred; one frame is trailed, one cloudy, one crossed by a satellite; some frames show a bright
star instead of the comet. A stand-in ASTAP and a stand-in Gaia catalogue know the truth [1].

## Telling the comet from a star

Each frame's bright extended objects are found at several scales, and the most comet-like one is the
comet [2]. Comet-like means its brightness falls off slowly outside its core. A steady coma's
surface brightness falls about as 1/ρ with the distance ρ from the nucleus, a log-log slope of −1
[3]; a star's glare falls much faster. An object steeper than `inventory.star_slope` (−2.2) is
star-like [4]. A small, elongated object must also be wide across its long axis, since a trailed
star can fade slowly along its trail but is only as wide as the seeing across it [5]. A frame
whose only bright object is star-like is rejected.

The tests detect a coma and not a star beside it, flag a lone bright star, a trailed star and crops of
real frames of a bright star, and keep a small faint comet [6]. On the synthetic night, the five
bright-star frames are rejected as star-like, and a trailed and a cloudy frame are rejected
[7].

**Why.** Aiming at a bright star or planet, or losing the comet out of the field, gives frames whose
brightest object isn't the comet. The coma's 1/ρ profile is the one property every comet shares and a
star doesn't, at any brightness and focal length. The alternative, catalogue matching against JPL
Horizons' position, needs the internet and a plate solve; it is used as a check when both are there
(see [Checking against the sky](#checking-against-the-sky)).

## Aligning the frames twice

A comet moves against the stars, so every frame needs two alignments: one on the stars and one on the
comet [8].

**On the stars.** Frames are matched to their neighbours in time, using the comet as a guide. Between
frames close in time the stars shift almost as the comet does on the sensor, so the star patterns are
compared only near that shift [9]. Runs of frames that share stars are joined into one star system,
also across a re-centring and with field rotation [10]. A match must have more stars than two
unrelated fields would share by chance anywhere in the search, at a false-match rate of
`locate.chance_alpha` (1 %) [11]. Stars at the same place on the sensor in many frames, warm pixels
and residue, are dropped [12].

**On the comet.** The comet's position against the stars over time is fitted as a smooth path. A frame
whose comet lies off the path had a wrong star alignment and gets one from the path. Frames that share no
stars with the rest go into the comet stack only [13].

The tests check that each star transform maps the stars onto the reference within 0.05 px on made-up
measurements, and that a frame without stars is placed from the path [14]. On the synthetic
night, the star alignment matches the true transforms with a median under 0.3 px, and the comet's
speed is within 5 % [15]. Unrelated fields aren't joined, and the chance limit grows with the
field's density and the search [16].

**Why.** A comet field at a long focal length or in haze may hold only a handful of stars, too few for
the triangle matching that deep-sky frames use [17]. The comet's own motion predicts the stars'
shift, so only a small window needs searching, and a few real stars are enough. The chance limit keeps a
dense field from joining an unrelated one, since searched widely enough any two fields share a few stars
by chance.

## Two stacks

Both stacks use astrocore's two-pass stack with the leave-one-out clip [8][18]:

- **The star stack:** every frame by its star alignment, with its comet, a circle of
  `stack.comet_mask_scale` times its coma radius, left out. The result is a deep, sharp star field.
- **The comet stack:** every frame by its comet alignment, with the stars found in the star stack mapped
  back onto it and left out. The clipping takes care of the rest.

Saturated pixels of each frame are left out, so shorter exposures fill in a saturated centre. Each frame
is weighted by one over its noise squared, and its brightness is matched on the coma in a ring outside
every frame's saturated core [8][19]. The test requires the stacked centre, which
saturates in the 10 s frames, within 15 % of the true brightness, and its position within 0.5 px. It
also requires the stars gone from the comet stack, and the comet gone from the star stack [20].

**Why.** Stacked on the stars, the comet smears along its path; stacked on the comet, the stars trail.
Two stacks, each leaving out what moves against it, give a sharp comet and sharp stars in the same
coordinates, which the finish puts together. Leaving saturated pixels out, rather than merging separate
exposure sets, makes a high-dynamic-range centre whenever any frames are short enough.

## Checking against the sky

With ASTAP installed, the reference frame is plate-solved [21]. That gives the image scale, where
north is, and whether the image is mirrored, without needing the comet to move [22]. With JPL
Horizons [23], each solved frame's tracked object is compared with where the comet should be:

- every frame off by the same amount along the comet's path means the camera clock is off, and the
  correction is reported;
- one frame's object more than `platesolve.max_offset_arcmin` away is searched again near the right
  place, and left out as "not the comet" if there is no coma there [24].

Without ASTAP, the image scale and north come from the comet's measured motion against Horizons' motion
[22]. The tests check a consistent night, a wrong object found again or dropped, a clock error not
taken for a wrong object, and a bright star framed by mistake [25].

**Why.** A plate solve and the ephemeris together say whether the object tracked is the comet. A wrong
clock and a wrong object both put the comet off its predicted place; a clock error does it the same way
in every frame, which is how the two are told apart.

## The finish

- **Gradient and colour:** the sky gradient is removed by astrocore's iterative polynomial, with the coma
  kept out, and the colour comes from the camera's matrix and the stars' white balance [26][18].
- **Layers:** the comet layer has its holes and leftover star traces filled, and is noise-reduced; the
  star layer is the star stack less its starless copy; the composite puts the two together [26].
- **Structure images** [27]:
  - **Larson–Sekanina:** twice the image less two copies rotated by ±`finish.ls_angle_deg` about the
    nucleus. It shows jets and shells that a rotation changes, and removes what is radially symmetric
    [28].
  - **1/ρ:** the image times the distance from the nucleus, which flattens a steady coma and shows what
    departs from it [3].
  - **Radial:** the image less, then divided by, the median of each ring around the nucleus.
- **The tail:** the comet without stars, smoothed more the further from the coma, with a logarithmic
  stretch that keeps the inner coma [29]. Comet-aligned stacks over windows of `stack.tail_series_min`
  minutes, each less the night's median, show knots moving down an ion tail. The test makes a knot move
  down a synthetic tail and finds it in the series [30].

**Why.** A coma's structure, such as jets from active areas on a rotating nucleus, is faint against its
smooth fall with distance. The rotational gradient of Larson and Sekanina was made for this on
photographs of Halley's comet [28], and it remains the common tool. Its alternatives, the 1/ρ
and radial views, don't depend on an angle and are easier to read; all three are made, since each shows
something the others miss. The adaptive smoothing of the tail follows its falling signal, so the faint
tail gets more averaging than the bright coma.

## Science

**Photometry.** With a plate solve, stars in the star stack are matched to Gaia DR3 through VizieR
[31], and their V magnitudes come from Gaia's G and BP−RP by the relation of Riello and colleagues
[32][33]. That gives a zero point for the camera's green channel [34]. The comet is then
measured in apertures of `science.aperture_arcsec`, and of `science.aperture_km` at the comet's distance
[35]. The test recovers the synthetic comet's magnitudes within 0.05 mag of the truth [36]. A
DSLR's green channel is close to, but not, Johnson V, so real magnitudes are good to about 0.1 to 0.2
mag; that figure is a judgement.

**Afρ.** A'Hearn and colleagues' measure of dust production, Afρ, is the grains' albedo A times their
filling factor f times the aperture's radius ρ [3]. For a steady 1/ρ coma it doesn't depend on the
aperture. It is computed from each aperture's magnitude, the comet's distances from the Sun and Earth,
and the Sun's magnitude, without a phase-angle correction, which is reported [37]. The test checks
the formula against its closed form, and that doubling the aperture halves it for the same magnitude
[38].

**The dust tail.** With Horizons' orbit, syndynes and synchrones are drawn over the composite: syndynes
are grains of one size released over the past `science.tail_days`, synchrones are grains of every size
released on one day [39]. Each grain's size is its β, radiation pressure over the Sun's gravity,
and its path is a Kepler orbit under the reduced gravity (1 − β) [40]. This is the model of Finson
and Probstein [41]. The tests check Kepler orbits, circular and hyperbolic, and the model's
geometry [42].

**The light curve.** Across nights, the total magnitudes are fitted with the usual law for comets:

    m = H + 5 log Δ + 2.5 n log r

Δ and r are the distances from Earth and the Sun in au. H is the
absolute magnitude and n how steeply the comet brightens towards the Sun [43][44]. With fewer
than `lightcurve.fit_min_nights` (3) nights spread in distance, n is held at `lightcurve.n_fixed` (4). The
test recovers H within 0.15 and n within 0.4 from six noisy nights [45].

**Why.** These are the measures comet observers report: total magnitudes for the light curve, and Afρ
because, unlike a magnitude, it doesn't change with the aperture or the distance, so nights and observers
can be compared [3]. Gaia gives a zero point in every field with no standard stars to observe.
The syndyne and synchrone model shows what grain sizes and release dates the tail's shape implies, and
needs only the orbit [41]. The magnitude law is the one JPL Horizons and the Minor Planet Center
fit [43].

## References

1. Test: [`cometproc/tests/synthetic_check.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/tests/synthetic_check.py).
2. Code: [`cometproc/comet.py, detect`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/cometproc/comet.py#L148).
3. M. F. A'Hearn, D. G. Schleicher, P. D. Feldman, R. L. Millis and D. T. Thompson (1984), "Comet Bowell 1980b", *The Astronomical Journal* 89, 579-591, [1984AJ.....89..579A](https://ui.adsabs.harvard.edu/abs/1984AJ.....89..579A).
4. Code: [`cometproc/comet.py, profile_slope`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/cometproc/comet.py#L83) and [`the setting`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/cometproc/config.py#L23).
5. Code: [`cometproc/comet.py, cross_extent`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/cometproc/comet.py#L114).
6. Tests: [`cometproc/tests/test_units.py, test_detect_finds_coma_not_star`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/tests/test_units.py#L29), [`test_detect_flags_lone_bright_star`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/tests/test_units.py#L38), [`test_trailed_star_is_star_like`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/tests/test_units.py#L73), [`test_small_faint_comet_stays_comet_like`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/tests/test_units.py#L87) and [`cometproc/tests/test_real_snippets.py, test_bright_star_is_star_like`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/tests/test_real_snippets.py#L25).
7. Test: [`cometproc/tests/synthetic_check.py, the rejected frames`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/tests/synthetic_check.py#L333-L336).
8. Code: [`cometproc/stack.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/cometproc/stack.py#L1-L31).
9. Code: [`cometproc/register.py, guided_shift`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/cometproc/register.py#L167).
10. Code: [`cometproc/night.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/cometproc/night.py).
11. Code: [`cometproc/register.py, chance_limit`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/cometproc/register.py#L56).
12. Code: [`cometproc/register.py, drop_sensor_artifacts`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/cometproc/register.py#L126).
13. Code: [`cometproc/register.py, fit_track`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/cometproc/register.py#L216).
14. Tests: [`cometproc/tests/test_night.py, test_star_alignment_matches_truth`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/tests/test_night.py#L174) and [`test_starless_frame_aligned_from_the_path`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/tests/test_night.py#L188).
15. Test: [`cometproc/tests/synthetic_check.py, the star alignment and the comet's speed`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/tests/synthetic_check.py#L373-L375).
16. Tests: [`cometproc/tests/test_night.py, test_unrelated_field_not_joined`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/tests/test_night.py#L144) and [`test_chance_limit_scales_with_density_and_search`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/tests/test_night.py#L157).
17. F. G. Valdes, L. E. Campusano, J. D. Velasquez and P. B. Stetson (1995), "FOCAS automatic catalog matching algorithms", *Publications of the Astronomical Society of the Pacific* 107, 1119-1128, [1995PASP..107.1119V](https://ui.adsabs.harvard.edu/abs/1995PASP..107.1119V).
18. [How deep-sky processing works](../deepskyproc/HOW-IT-WORKS.md), *Stacking* and *Finishing*.
19. Code: [`cometproc/locate.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/cometproc/locate.py).
20. Test: [`cometproc/tests/synthetic_check.py, the centre's brightness and position`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/tests/synthetic_check.py#L438-L439), [`stars removed`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/tests/synthetic_check.py#L460) and [`the comet left out of the star stack`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/tests/synthetic_check.py#L484).
21. H. Kleijn, *ASTAP*, astrometric stacking program and plate solver, [hnsky.org/astap.htm](https://www.hnsky.org/astap.htm).
22. Code: [`cometproc/skygeom.py, sky_geometry`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/cometproc/skygeom.py#L148).
23. J. D. Giorgini et al. (1996), "JPL's On-Line Solar System Data Service", [NASA Technical Reports Server 20060036597](https://ntrs.nasa.gov/citations/20060036597).
24. Code: [`cometproc/skycheck.py, sky_checks`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/cometproc/skycheck.py#L221) and [`consensus`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/cometproc/skycheck.py#L52).
25. Tests: [`cometproc/tests/test_skycheck.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/tests/test_skycheck.py).
26. Code: [`cometproc/finish.py, run_finish`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/cometproc/finish.py#L531).
27. Code: [`cometproc/finish.py, structure_images`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/cometproc/finish.py#L158).
28. S. M. Larson and Z. Sekanina (1984), "Coma morphology and dust-emission pattern of periodic Comet Halley. I. High-resolution images taken at Mount Wilson in 1910", *The Astronomical Journal* 89, 571-578, [1984AJ.....89..571L](https://ui.adsabs.harvard.edu/abs/1984AJ.....89..571L).
29. Code: [`cometproc/tail.py, adaptive_smooth`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/cometproc/tail.py#L33) and [`series`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/cometproc/tail.py#L117).
30. Test: [`cometproc/tests/test_tail.py, test_series_shows_a_moving_knot`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/tests/test_tail.py#L70).
31. Gaia Collaboration, A. Vallenari et al. (2023), "Gaia Data Release 3: summary of the content and survey properties", *Astronomy & Astrophysics* 674, A1, [doi:10.1051/0004-6361/202243940](https://doi.org/10.1051/0004-6361/202243940).
32. M. Riello et al. (2021), "Gaia Early Data Release 3: photometric content and validation", *Astronomy & Astrophysics* 649, A3, [doi:10.1051/0004-6361/202039587](https://doi.org/10.1051/0004-6361/202039587).
33. Code: [`astrocore/gaia.py, gaia_v`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/gaia.py#L25).
34. Code: [`cometproc/science.py, zero_point`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/cometproc/science.py#L125).
35. Code: [`cometproc/science.py, comet_fluxes`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/cometproc/science.py#L181).
36. Test: [`cometproc/tests/synthetic_check.py, the comet's magnitudes`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/tests/synthetic_check.py#L450).
37. Code: [`cometproc/science.py, afrho`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/cometproc/science.py#L218-L224).
38. Test: [`cometproc/tests/test_science.py, test_afrho`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/tests/test_science.py#L123).
39. Code: [`cometproc/science.py, tail_model`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/cometproc/science.py#L96).
40. Code: [`cometproc/science.py, kepler`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/cometproc/science.py#L52).
41. M. L. Finson and R. F. Probstein (1968), "A theory of dust comets. I. Model and equations", *The Astrophysical Journal* 154, 327-352, [doi:10.1086/149761](https://doi.org/10.1086/149761).
42. Tests: [`cometproc/tests/test_science.py, test_kepler_circular_and_hyperbolic`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/tests/test_science.py#L19) and [`test_tail_model_geometry`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/tests/test_science.py#L51).
43. "Empirical brightening model for distant long-period comets" (2026), [arXiv:2610.33167](https://arxiv.org/abs/2610.33167): the traditional H, n model, which JPL Horizons and the Minor Planet Center fit.
44. Code: [`cometproc/lightcurve.py, fit_law`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/cometproc/lightcurve.py#L94).
45. Test: [`cometproc/tests/test_lightcurve.py, test_fit_recovers_h_and_n`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/tests/test_lightcurve.py#L78).
