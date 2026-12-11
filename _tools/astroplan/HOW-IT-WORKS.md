# How the planner works

This page explains how the planner works out where things are, how it rates targets for your gear, and
how it plans eclipses, and why it does each that way. Each method states the problem it solves, the reason
for the choice, and the main alternatives, with references. A claim about AstroProc's own results cites
the test that checks it, on known answers. How to run the tool is in [its guide](README.md).

## Where things are

**The problem.** A night's list needs the positions of thousands of objects every few minutes, and should
work without the internet. A plan for one target wants the best position there is.

**The method.** There are two sources:

- **Worked out here, offline**, for the sky list and as a fall-back [1]:
  - the planets from JPL's approximate Keplerian elements, good to about an arcminute for the inner
    planets and a few for the outer ones [2];
  - comets and asteroids from their orbital elements, as two-body orbits, good to a few arcminutes over
    months [3];
  - the Sun and the Moon from low-precision series, good to a few hundredths and a few tenths of a degree
    [4].
- **JPL Horizons** for one target's plan, which asks for its exact track [5]. When Horizons can't
  be reached, the plan works the target out here and says so [6].

The tests check planets at known oppositions and greatest elongations (Venus within 1.5° of its 45.4°
elongation, declinations within 0.5°), and Kepler's equation for ellipses, parabolas and hyperbolas
[7].

**Why.** For planning, an arcminute is far smaller than any field of view. Working the positions out
here makes a list of thousands of targets take a fraction of a second, and needs no internet. The
alternative, asking Horizons for everything, would take minutes and fail offline; a full numerical
ephemeris such as JPL's DE series would add accuracy that planning doesn't need.

## Altitude, refraction and darkness

**The method.** Catalogue positions are precessed to the date, then turned into altitude and azimuth for
your site [8]. The air lifts everything near the horizon; the lift is added with Sæmundsson's formula
for 10 °C and 1010 hPa, about half a degree at the horizon [9]. The tests check the precession
against Meeus's worked example within 1.5″, and the refraction at the horizon, at 10° and at 45°
[10].

**The dark window** depends on the target [11]:

| Target | The Sun below |
|---|---|
| The Moon and the planets | −6° (civil twilight) |
| A comet brighter than magnitude 5 | −12° (nautical twilight) |
| Everything else | −18° (astronomical twilight) |

**Why.** Bright targets are photographed in twilight; faint ones need a dark sky. These are the standard
definitions of twilight, measured on the Sun's geometric altitude [12]. A single dark window for
everything would waste the planets' best hours, or fill a faint galaxy's with sky glow.

## Brightness

**The method.** Each kind of target has its own brightness law [13]:

- the planets from the Astronomical Almanac's expressions, with the phase angle [14];
- asteroids from the H, G system [15];
- comets from their published total-magnitude law, `m = M1 + 5 log Δ + K1 log r`, with the parameters JPL
  lists [16].

The tests check the comet and asteroid laws, and Jupiter's brightness at opposition within 0.2
magnitudes [17].

**Why.** These are the laws the orbit lists come with, so no other data is needed. Comets often differ
from their law by a magnitude or more, which the guide states as a limit.

## Rating targets for your gear

**The problem.** The same target suits one setup and is lost in another. A 3° galaxy needs a lens; a
small nebula needs a long focal length.

**The method.** Each setup's field and image scale come from its camera's sensor and the focal length,
with reducers and Barlows [18]. Then each kind of target is rated from 0 to 1 [19]:

- **Deep-sky objects, the Moon and the Sun** by how much of the field's short side they fill: 30 % to 80 %
  is rated 1. Larger needs a mosaic, whose panels are estimated; much smaller is lost in the frame.
- **Planets** by how many pixels the disc covers, up to what the seeing allows.
- **Comets** by the size of the coma and tail their brightness suggests: a magnitude-3 comet's tail spans
  degrees, a magnitude-11 comet is a small coma.
- **Asteroids and positions** are points of light, so any setup works; ties go to the longer focal length.

The test ranks setups of 200, 800 and 1250 mm for M 31, M 42, M 57, Jupiter and a bright and a faint comet,
and checks each choice [20].

**Why.** Framing is the first question for a target, and the field's short side is what limits it. The
ranges are judgements, not measurements: no study fixes what share of the field looks best, and the
comet sizes are rough by nature. The alternative, a fixed list of targets for each focal length, can't
follow a comet that brightens or a setup you add.

## Sampling

**The method.** For deep sky, comets and asteroids, the seeing (`plan.seeing_arcsec`) should span 1.5 to
4 pixels. For the planets, the Sun and the Moon, the focal ratio should be 3 to 5 times the pixel size in
micrometres [21]. Under or over, the plan and the framing preview say what to change: a longer focal
length, binning, a reducer or a Barlow. The test checks the warnings [22].

**Why.** Sampling theory asks for at least two samples across the finest detail [23]. For long
exposures that detail is the seeing's blur; for lucky imaging it is the telescope's own limit, which the
focal ratio sets. The ranges leave room either side, and are the same rules the processing tools use for
their advice afterwards, so the advice before and after agree.

## How long before a target trails

**The method.** The allowed trail is `plan.max_trail_px` pixels, or half the seeing if that is larger
[24]. On a tracking mount, a moving target trails at its own speed against the stars. On a fixed
tripod, everything trails at the sky's rate, 15.04″ a second times the cosine of the declination.

**Why.** Working from the image scale and the declination gives the limit for this setup and this target.
The common alternatives are rules of thumb such as the 500 rule, which divides 500 by the focal length and
ignores the pixel size; the NPF rule adds the pixel size and aperture [25]. Neither covers a comet's own
motion on a tracking mount.

## The sky list's score

**The method.** Each target's score is three numbers multiplied, scaled so that the night's best is 100
[26]:

1. **The night:** the sine of its altitude, times the Moon's effect, summed over its best
   `sky.session_hours`. With `--time`, its height at that moment.
2. **The fit** of your best setup, as above.
3. **Brightness and interest:** Messier and named objects before anonymous ones, big planets before small
   ones, and asteroids at half weight since they are points of light.

**Why.** The sine of the altitude follows how much air the light passes through. Taking the best few hours
stops a target that is up all night from beating one that is high for a whole session. The interest
weights are judgements; the test checks that a known night lists the expected targets [27].

## Meteor showers and close pairs

**The method.** The showers come from the International Meteor Organization's calendar: the active dates,
the peak's solar longitude (so the peak is found for any year), the radiant and the zenithal hourly rate
(ZHR) [28]. The rate you might see is the ZHR, less as the date leaves the peak, times the sine of the
radiant's altitude, times the Moon's effect [29]. Close pairs are planets, the Moon and comets
brighter than magnitude 9 within `sky.conjunction_deg` of each other.

**Why.** The sine of the radiant's altitude is the IMO's own correction for a low radiant [28]. How
sharply each peak falls, and the Moon's effect, are rough values per shower: a judgement good enough to say
whether a night is worth going out for. The test checks the peaks and the Moon's phases [30].

## Eclipses

**The problem.** Eclipses are rare, and finding them needs the Sun and the Moon precisely. Searching every
minute of two years with a precise ephemeris would be slow.

**The method.** It goes in two steps [31]:

1. **Candidates:** at every new and full Moon, the low-precision Moon says how far it is from the
   ecliptic. The search keeps candidates less than 1.7° from the ecliptic. This works offline.
2. **Details**, from JPL Horizons' Sun and Moon minute by minute:
   - **lunar:** the Earth's umbra and penumbra, enlarged by 2 %, the Moon's path through them, the contact times, the magnitudes, and the Moon's altitude at your site at each
     contact;
   - **solar:** seen from your site, the contacts, the magnitude, the share of the Sun's area covered, and
     the Sun's altitude.

The test finds every eclipse from 2025 to 2027 among the candidates, and checks lunar and solar geometry
on synthetic tables with known answers [32].

**Why.** An eclipse needs the Moon near the ecliptic at new or full Moon [33], so the screen is cheap
and needs no internet; the test shows it finds every eclipse from 2025 to 2027. The air around the Earth
makes its shadow larger than geometry says. The 2 % enlargement of the shadow is Chauvenet's conventional
value; NASA's eclipse catalog uses Danjon's method, which enlarges the Earth's radius and gives a
slightly smaller umbra [34]. A reference test compares the 2025 March 14 lunar eclipse with NASA's
published contacts and umbral magnitude, allowing for differences in the shadow model and ephemeris [35].

## The eclipse shooting plan

**The method.** The eclipse is worked out offline with astrocore's ephemeris; the test checks the 2024
total eclipse from Dallas, with totality between 228 and 238 seconds [36]. Exposures follow Espenak's
eclipse exposure guide, `t = f² / (ISO × 2^Q)`, with a brightness value Q for each subject, bracketed a stop
either side [37][38]. The lunar values are from Espenak's lunar eclipse guide, as written out
in the code. The tests check the formula against the published tables [39].

**Why.** The guide's values come from eclipse photographs, and are the usual starting point. Haze and a
low Sun or Moon need more light, so every exposure is bracketed.

## Framing

**The method.** Fields and mosaic panels are laid out on the tangent plane around the target, at the camera
angle; the best angle is the one, in 5° steps, that needs the fewest panels [40]. The sky image is a
survey cut-out from SkyView, else hips2fits, at that projection. The Sun, the Moon and the planets aren't
where a survey shows them, so each is drawn from a map projected onto its globe as seen at that time. The
globe has the body's size, the face turned to us, its pole and its phase [41]. The tests check the panels' spacing at any
angle, and the Moon's map facing us and lit from the Sun's side [42].

**Why.** On the tangent plane, a camera's rectangular field is a rectangle, so panels and angles are simple
to lay out. A survey image shows what the camera will see, with the right stars; an alternative such as a
plain star chart shows positions but not how faint nebulosity fills the frame.

## References

1. Code: [`astroplan/orbits.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/astroplan/orbits.py).
2. E. M. Standish, "Keplerian elements for approximate positions of the major planets", JPL Solar System Dynamics, [ssd.jpl.nasa.gov/planets/approx_pos.html](https://ssd.jpl.nasa.gov/planets/approx_pos.html).
3. J. Meeus (1998), *Astronomical Algorithms*, 2nd edition, Willmann-Bell: chapters 30, 33, 34 and 35, Kepler's equation and elliptic, parabolic and near-parabolic motion. Code: [`astroplan/orbits.py, kepler_E`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/astroplan/orbits.py#L63).
4. Code: [`astroplan/sky.py, sun_radec`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/astroplan/sky.py#L102) and [`astroplan/sky.py, moon_radec`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/astroplan/sky.py#L111). Tests: [`astroplan/tests/test_plan.py, test_sun_positions`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/tests/test_plan.py#L30); [`astroplan/tests/test_plan.py, test_moon_phases`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/tests/test_plan.py#L39).
5. J. D. Giorgini et al. (1996), "JPL's On-Line Solar System Data Service", [NASA Technical Reports Server 20060036597](https://ntrs.nasa.gov/citations/20060036597). Code: [`astrocore/horizons.py, query`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/horizons.py#L95).
6. Test: [`astroplan/tests/test_sky.py, test_plan_falls_back_to_local_positions`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/tests/test_sky.py#L234).
7. Tests: [`astroplan/tests/test_sky.py, test_planet_events`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/tests/test_sky.py#L32); [`astroplan/tests/test_sky.py, test_kepler_and_conics`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/tests/test_sky.py#L56).
8. Code: [`astroplan/sky.py, precess`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/astroplan/sky.py#L36) and [`astroplan/sky.py, alt_az`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/astroplan/sky.py#L71).
9. J. Meeus (1998), *Astronomical Algorithms*, 2nd edition, Willmann-Bell: chapter 16, atmospheric refraction (Sæmundsson's formula). Code: [`astroplan/sky.py, refraction`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/astroplan/sky.py#L58).
10. Tests: [`astroplan/tests/test_sky.py, test_precession_meeus_example`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/tests/test_sky.py#L265); [`astroplan/tests/test_sky.py, test_refraction`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/tests/test_sky.py#L279).
11. Code: [`astroplan/plan.py, darkness_for`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/astroplan/plan.py#L39) and [`astroplan/plan.py, DARK`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/astroplan/plan.py#L36).
12. U.S. Naval Observatory, "Rise, set, and twilight definitions", [aa.usno.navy.mil/faq/RST_defs](https://aa.usno.navy.mil/faq/RST_defs).
13. Code: [`astroplan/orbits.py, planet_mag`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/astroplan/orbits.py#L33) and [`astroplan/orbits.py, comet_mag`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/astroplan/orbits.py#L199).
14. J. Meeus (1998), *Astronomical Algorithms*, 2nd edition, Willmann-Bell: chapter 41, illuminated fraction and magnitude of the planets.
15. E. Bowell, B. Hapke, D. Domingue, K. Lumme, J. Peltoniemi and A. W. Harris (1989), "Application of photometric models to asteroids", in *Asteroids II*, University of Arizona Press, 524-556.
16. J. Meeus (1998), *Astronomical Algorithms*, 2nd edition, Willmann-Bell: chapter 33, the magnitude of a comet. The parameters: JPL Small-Body Database Query API, [ssd-api.jpl.nasa.gov/doc/sbdb_query.html](https://ssd-api.jpl.nasa.gov/doc/sbdb_query.html).
17. Tests: [`astroplan/tests/test_sky.py, test_magnitude_laws`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/tests/test_sky.py#L71); [`astroplan/tests/test_sky.py, test_planet_sizes_and_brightness`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/tests/test_sky.py#L49).
18. Code: [`astroplan/gear.py, Setup`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/astroplan/gear.py#L24). Test: [`astroplan/tests/test_plan.py, test_setup_field_and_scale`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/tests/test_plan.py#L105).
19. Code: [`astroplan/gear.py, _fill_score`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/astroplan/gear.py#L107), [`astroplan/gear.py, comet_extent_deg`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/astroplan/gear.py#L120) and [`astroplan/gear.py, fit`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/astroplan/gear.py#L135).
20. Test: [`astroplan/tests/test_plan.py, test_fit_ranks_by_size`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/tests/test_plan.py#L115).
21. Code: [`astroplan/gear.py, sampling_notes`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/astroplan/gear.py#L174) and [`astrocore/advisor.py, lucky_sampling`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/advisor.py#L164).
22. Test: [`astroplan/tests/test_frame.py, test_sampling_warnings_before_shooting`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/tests/test_frame.py#L106).
23. C. E. Shannon (1949), "Communication in the presence of noise", *Proceedings of the IRE* 37(1), 10-21, [doi:10.1109/JRPROC.1949.232969](https://doi.org/10.1109/JRPROC.1949.232969).
24. Code: [`astroplan/plan.py, the exposure limits`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/astroplan/plan.py#L96).
25. F. Michaud, "Règle NPF : temps de pose pour éviter le filé d'étoiles", Société Astronomique du Havre, [sahavre.fr](http://www.sahavre.fr/tutoriels/astrophoto/34-regle-npf-temps-de-pose-pour-eviter-le-file-d-etoiles).
26. Code: [`astroplan/whatsup.py, _session`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/astroplan/whatsup.py#L186), [`astroplan/whatsup.py, _interest`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/astroplan/whatsup.py#L194) and [`astroplan/whatsup.py, _bright_factor`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/astroplan/whatsup.py#L207).
27. Test: [`astroplan/tests/test_sky.py, test_sky_night`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/tests/test_sky.py#L154).
28. International Meteor Organization, Meteor Shower Calendar and observing methods, [imo.net](https://www.imo.net/resources/calendar/).
29. Code: [`astroplan/events.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/astroplan/events.py).
30. Test: [`astroplan/tests/test_sky.py, test_events`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/tests/test_sky.py#L198).
31. Code: [`astroplan/eclipses.py, LIMIT_DEG`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/astroplan/eclipses.py#L28), [`astroplan/eclipses.py, lunar`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/astroplan/eclipses.py#L108) and [`astroplan/eclipses.py, solar_local`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/astroplan/eclipses.py#L163).
32. Tests: [`astroplan/tests/test_live.py, test_candidates_find_known_eclipses`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/tests/test_live.py#L96); [`astroplan/tests/test_live.py, test_lunar_geometry`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/tests/test_live.py#L49); [`astroplan/tests/test_live.py, test_solar_local_geometry`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/tests/test_live.py#L76).
33. J. Meeus (1998), *Astronomical Algorithms*, 2nd edition, Willmann-Bell: chapter 54, eclipses.
34. F. Espenak and J. Meeus (2009), *Five Millennium Canon of Lunar Eclipses: −1999 to +3000*, NASA/TP-2009-214172: "Enlargement of Earth's shadows", [eclipse.gsfc.nasa.gov/LEcat5/shadow.html](https://eclipse.gsfc.nasa.gov/LEcat5/shadow.html).
35. F. Espenak, NASA/GSFC, [Total Lunar Eclipse of 2025 Mar 14](https://eclipse.gsfc.nasa.gov/LEplot/LEplot2001/LE2025Mar14T.pdf). The offline comparison uses the published UT contacts and umbral magnitude with bundled [NASA/JPL Horizons](https://ssd.jpl.nasa.gov/horizons) samples.
36. Test: [`astroplan/tests/test_shoot.py, test_total_2024_dallas`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/tests/test_shoot.py#L95).
37. F. Espenak and J. Anderson (2004), *Total Solar Eclipse of 2006 March 29*, NASA/TP-2004-212762: Table 23, solar eclipse exposure guide, [eclipse.gsfc.nasa.gov](https://eclipse.gsfc.nasa.gov/SEmono/TSE2006/TSE2006tab/TSE2006-tab23.html).
38. Code: [`astroplan/shoot.py, exposure_s`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/astroplan/shoot.py#L48) and [`astroplan/shoot.py, bracket`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/astroplan/shoot.py#L87).
39. Tests: [`astroplan/tests/test_shoot.py, test_espenak_solar_table_iso100_f16`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/tests/test_shoot.py#L40); [`astroplan/tests/test_shoot.py, test_espenak_lunar_partial_iso400_f8`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/tests/test_shoot.py#L46).
40. Code: [`astroplan/framing.py, panels`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/astroplan/framing.py#L118), [`astroplan/framing.py, auto_panels`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/astroplan/framing.py#L86) and [`astroplan/framing.py, best_angle`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/astroplan/framing.py#L105).
41. Code: [`astroplan/discs.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/astroplan/discs.py).
42. Tests: [`astroplan/tests/test_frame.py, test_rotation_and_panels`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/tests/test_frame.py#L60); [`astroplan/tests/test_frame.py, test_moon_map_faces_us_and_is_lit_toward_the_sun`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astroplan/tests/test_frame.py#L267).
