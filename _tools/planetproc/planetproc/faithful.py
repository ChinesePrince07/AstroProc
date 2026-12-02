"""The faithful finish: the most the data supports, from measurements alone (no hand-made reference).

Four measurements decide it:

1. Signal and noise at each scale. Two independent half-stacks give the noise (their difference);
   the stack's own spectrum, less that, is the signal. Noise both halves share (the sensor's fixed
   pattern, a video's compression) is not in their difference, so it is measured where only noise
   can be: at scales finer than the telescope resolves, where everything left in the stack is noise.
   The noise estimate is raised to match it there.
2. The blur, from the stack's own spectrum: before the atmosphere blurs it, a planet's detail falls
   off with scale as a power law (f^-3, the spectrum of sharp-edged features such as the limb, the
   belts' edges and the rings); what the stack holds below that line at fine scales is what the
   blur took (blur_from_spectrum). The limb's width is no guide: limb darkening widens it.
3. The resolution limit. The telescope cannot show detail finer than its aperture allows
   (diffraction: cut-off at D/lambda); with the aperture known from the gear setup and the image
   scale measured from the planet's size, nothing finer is restored.
4. The planet's colour: its measured reflectance in the B, V and R bands (Mallama et al. 2017,
   geometric albedos), read at the middle of a colour camera's blue, green and red, sets the disc's
   colour, as it would look in sunlight.

From 1-3, a Wiener filter: each spatial frequency f is multiplied by

    G(f) = T(f) / H(f) * SNR(f) / (1 + SNR(f))

where H is the measured blur, T the diffraction limit (1 without an aperture) and SNR the measured
signal-to-noise. It restores what the blur took where the signal is well above the noise, and stops
where it is not: the least-squares best estimate of the planet as the telescope would show it
without the atmosphere. It needs no hand-made reference and no taste; what remains to taste (more
contrast, a darker black) is left to whoever edits the result.

The general restoration (the Wiener filter, the diffraction limit, the blur from the spectrum, the
halo, the local weights) is astrocore.lucky.restore's,
available here under the old names; what stays here is the planets': their colour, their balance
of scales from Hubble, their true diameters.
"""
from __future__ import annotations

import math

import numpy as np

from . import _lucky  # noqa: F401  (astrocore found, or a clear error)
from astrocore.lucky.restore import (ANCHOR_F, HALO_WIDTHS, HIGH_F, HIGHPASS, LOCAL_EDGES,  # noqa: F401
                                     SCENE_SLOPE, SUPPORT_SNR, TARGET_AT_CUTOFF, TARGET_DIFFRACTION,
                                     TARGET_ORDER, WAVELENGTH_UM, WIENER_K, blur_from_spectrum,
                                     diffraction_cutoff, diffraction_mtf, disc_spectrum, disc_window,
                                     dispersion_smear, filter2d, local_wiener, remove_halo, resolution_report,
                                     restore_transfer, ring_power, smear_correction, snr_curve,
                                     supported_cutoff, target_mtf, to_lum_any, wiener_transfer)
from astrocore.planets import SATURN_RING_RATIO  # Saturn's extent is its rings'

# Geometric albedos in the Johnson-Cousins bands U, B, V, R, I (Mallama, Krobusek and Pavlov 2017,
# Icarus 282, 19-33, Table 7; arXiv 1609.05048), and the bands' effective wavelengths (um)
# (Mallama and Hilton 2018, Table 9). Saturn: the globe without its rings.
ALBEDO_BANDS_UM = (0.360, 0.436, 0.549, 0.700, 0.900)
ALBEDO = {
    "Mercury": (0.087, 0.105, 0.142, 0.172, 0.208),
    "Venus": (0.348, 0.658, 0.689, 0.708, 0.584),
    "Mars": (0.060, 0.088, 0.170, 0.288, 0.330),
    "Jupiter": (0.358, 0.443, 0.538, 0.495, 0.321),
    "Saturn": (0.203, 0.339, 0.499, 0.568, 0.423),
    "Uranus": (0.502, 0.561, 0.488, 0.202, 0.079),
    "Neptune": (0.578, 0.562, 0.442, 0.181, 0.067),
}
# where a typical colour camera's blue, green and red are most sensitive (um)
CAMERA_RGB_UM = (0.600, 0.535, 0.465)


def true_colour(planet):
    """R:G:B (G = 1) of the planet in sunlight, from its albedos; None for a planet not in the table."""
    a = ALBEDO.get((planet or "").strip().capitalize())
    if a is None:
        return None
    r, g, b = (float(np.interp(w, ALBEDO_BANDS_UM, a)) for w in CAMERA_RGB_UM)
    return [round(r / g, 3), 1.0, round(b / g, 3)]


# A planet's balance of detail across scales before the atmosphere blurs it: the amplitude of its
# spectrum per ring of u = cycles per disc diameter, 1 at ANCHOR_U, measured as a stack's is
# (disc_spectrum) on Hubble's OPAL maps of the planet (NASA/ESA HST, OPAL program GO13937, PI A. Simon;
# http://dx.doi.org/10.17909/T9G593).
BALANCE_U_EDGES = np.arange(0.0, 100.25, 0.5)
BALANCE_U = 0.5 * (BALANCE_U_EDGES[:-1] + BALANCE_U_EDGES[1:])
ANCHOR_U = (1.5, 2.5)        # cycles per diameter: scales of 40-70 % of the disc, which
#                              the blur hardly touches; the stack is taken to be unblurred there
BALANCE_POINTS = (2, 2.5, 3, 4, 5, 6, 8, 10, 12, 15, 20, 25, 30, 40, 50, 60, 80, 100)
BALANCE = {
    # amplitude at BALANCE_POINTS (u), from Hubble's OPAL maps (tools/opal_balance.py): the planet drawn as seen
    # from Earth at 12 central meridians a year, limb darkening put back, red/green/blue continuum
    # filters; the geometric mean over the years. Years differ (max/min): Jupiter 1.8-2.5x at u
    # 2.5-10, 1.6-1.8x finer; Saturn's globe 1.1-1.9x except 4-7x at u 8-10 and 20-25 (storms, the
    # hexagon); Uranus 1.1-2.3x; Neptune 1.1-1.9x. BALANCE_YEARS holds each year's (used for a
    # capture within a year of one). Hubble's press portraits, tried first, give 2-3x more fine
    # detail: they are sharpened for publication.
    "Jupiter": (0.9287, 0.5017, 0.4053, 0.3857, 0.4082, 0.3926, 0.1453, 0.1040, 0.0797, 0.0641,
               0.0380, 0.0287, 0.0212, 0.0124, 0.0084, 0.0060, 0.0034, 0.0027),
    "Saturn": (0.9024, 0.5899, 0.5763, 0.2467, 0.1733, 0.1136, 0.0868, 0.0532, 0.0486, 0.0315,
              0.0133, 0.0088, 0.0065, 0.0034, 0.0020, 0.0013, 0.0007, 0.0006),
    "Uranus": (0.8459, 0.5103, 0.4334, 0.1414, 0.1052, 0.0664, 0.0242, 0.0132, 0.0109, 0.0077,
              0.0051, 0.0037, 0.0028, 0.0016, 0.0010, 0.0007, 0.0004, 0.0003),
    "Neptune": (0.8645, 0.5142, 0.4457, 0.1921, 0.1483, 0.1062, 0.0426, 0.0241, 0.0188, 0.0132,
               0.0085, 0.0057, 0.0041, 0.0023, 0.0015, 0.0010, 0.0006, 0.0005),
    # Mars is not in OPAL: from its albedo map (MGS TES bolometric albedo, USGS Astrogeology),
    # drawn from sub-Earth latitudes -25..+25 deg (they differ by 1.1-1.3x), Minnaert k 0.6. Its
    # dust storms and polar caps change what a given night shows.
    "Mars": (0.9787, 0.6933, 0.5724, 0.3810, 0.2907, 0.2138, 0.1268, 0.0841, 0.0640, 0.0471,
            0.0319, 0.0232, 0.0184, 0.0117, 0.0082, 0.0060, 0.0037, 0.0031),
}
BALANCE_YEARS = {
    "Jupiter": {
        2016: (0.9410, 0.3790, 0.3240, 0.5023, 0.5412, 0.4619, 0.1307, 0.0699, 0.0607, 0.0554,
              0.0351, 0.0266, 0.0203, 0.0120, 0.0083, 0.0060, 0.0033, 0.0025),
        2017: (0.9351, 0.3866, 0.3414, 0.4455, 0.4289, 0.3593, 0.1119, 0.0763, 0.0621, 0.0533,
              0.0341, 0.0273, 0.0210, 0.0128, 0.0087, 0.0062, 0.0035, 0.0028),
        2018: (0.9236, 0.4676, 0.3425, 0.3620, 0.4085, 0.3997, 0.1328, 0.1117, 0.0947, 0.0802,
              0.0434, 0.0301, 0.0231, 0.0131, 0.0088, 0.0062, 0.0036, 0.0029),
        2019: (0.9440, 0.6418, 0.4643, 0.3568, 0.3789, 0.3435, 0.1695, 0.1285, 0.0946, 0.0799,
              0.0497, 0.0348, 0.0237, 0.0128, 0.0089, 0.0064, 0.0037, 0.0029),
        2020: (0.9299, 0.5725, 0.4460, 0.3671, 0.3818, 0.3214, 0.1670, 0.0876, 0.0697, 0.0660,
              0.0363, 0.0296, 0.0225, 0.0128, 0.0088, 0.0064, 0.0037, 0.0029),
        2021: (0.9402, 0.7801, 0.6938, 0.2785, 0.2921, 0.3792, 0.2121, 0.1746, 0.1040, 0.0840,
              0.0474, 0.0355, 0.0249, 0.0145, 0.0097, 0.0069, 0.0040, 0.0032),
        2022: (0.9066, 0.4935, 0.3758, 0.3199, 0.3228, 0.3167, 0.1023, 0.1003, 0.0772, 0.0504,
              0.0274, 0.0208, 0.0152, 0.0087, 0.0058, 0.0041, 0.0024, 0.0018),
        2024: (0.9268, 0.4848, 0.3867, 0.4421, 0.4820, 0.4452, 0.1352, 0.1030, 0.0738, 0.0517,
              0.0339, 0.0263, 0.0194, 0.0124, 0.0083, 0.0059, 0.0034, 0.0027),
        2025: (0.9120, 0.4289, 0.3732, 0.4523, 0.5047, 0.5661, 0.1788, 0.1175, 0.0933, 0.0668,
              0.0399, 0.0306, 0.0225, 0.0131, 0.0090, 0.0064, 0.0037, 0.0029),
    },
    "Saturn": {
        2018: (0.8726, 0.6459, 0.6109, 0.2407, 0.1829, 0.1355, 0.1543, 0.0924, 0.0552, 0.0388,
              0.0196, 0.0129, 0.0080, 0.0039, 0.0023, 0.0016, 0.0009, 0.0007),
        2019: (0.8791, 0.6406, 0.5949, 0.2347, 0.1757, 0.1340, 0.1596, 0.0868, 0.0541, 0.0396,
              0.0168, 0.0110, 0.0073, 0.0034, 0.0021, 0.0013, 0.0007, 0.0006),
        2020: (0.8866, 0.6192, 0.5754, 0.2474, 0.1846, 0.1321, 0.1352, 0.0623, 0.0479, 0.0381,
              0.0163, 0.0112, 0.0082, 0.0040, 0.0023, 0.0015, 0.0008, 0.0006),
        2021: (0.8929, 0.6088, 0.5665, 0.2564, 0.1837, 0.1242, 0.1190, 0.0589, 0.0443, 0.0325,
              0.0139, 0.0097, 0.0072, 0.0037, 0.0023, 0.0015, 0.0008, 0.0006),
        2022: (0.8959, 0.5722, 0.5670, 0.2648, 0.1815, 0.1213, 0.1138, 0.0542, 0.0435, 0.0310,
              0.0137, 0.0100, 0.0069, 0.0038, 0.0022, 0.0014, 0.0007, 0.0006),
        2023: (0.9194, 0.5577, 0.5759, 0.2734, 0.1924, 0.1057, 0.0744, 0.0482, 0.0516, 0.0304,
              0.0137, 0.0083, 0.0057, 0.0029, 0.0017, 0.0011, 0.0006, 0.0005),
        2024: (0.9361, 0.5480, 0.5840, 0.2660, 0.1846, 0.0998, 0.0418, 0.0385, 0.0562, 0.0261,
              0.0141, 0.0074, 0.0056, 0.0028, 0.0017, 0.0010, 0.0006, 0.0004),
        2025: (0.9391, 0.5374, 0.5388, 0.1985, 0.1157, 0.0726, 0.0229, 0.0217, 0.0391, 0.0209,
              0.0051, 0.0037, 0.0042, 0.0026, 0.0017, 0.0013, 0.0008, 0.0006),
    },
    "Uranus": {
        2015: (0.8752, 0.5496, 0.4659, 0.1712, 0.1285, 0.0834, 0.0326, 0.0184, 0.0148, 0.0101,
              0.0064, 0.0044, 0.0032, 0.0019, 0.0012, 0.0009, 0.0005, 0.0004),
        2016: (0.8735, 0.5465, 0.4627, 0.1705, 0.1228, 0.0816, 0.0321, 0.0176, 0.0147, 0.0101,
              0.0065, 0.0044, 0.0032, 0.0019, 0.0012, 0.0008, 0.0005, 0.0004),
        2017: (0.8672, 0.5332, 0.4564, 0.1651, 0.1181, 0.0777, 0.0317, 0.0176, 0.0146, 0.0103,
              0.0068, 0.0048, 0.0035, 0.0021, 0.0013, 0.0009, 0.0005, 0.0004),
        2018: (0.8577, 0.5181, 0.4514, 0.1614, 0.1173, 0.0750, 0.0304, 0.0167, 0.0134, 0.0095,
              0.0061, 0.0042, 0.0031, 0.0018, 0.0012, 0.0008, 0.0005, 0.0004),
        2019: (0.8446, 0.4983, 0.4426, 0.1530, 0.1148, 0.0718, 0.0279, 0.0155, 0.0127, 0.0090,
              0.0060, 0.0043, 0.0032, 0.0019, 0.0012, 0.0008, 0.0004, 0.0003),
        2020: (0.8297, 0.4779, 0.4328, 0.1403, 0.1078, 0.0695, 0.0246, 0.0132, 0.0108, 0.0076,
              0.0052, 0.0038, 0.0029, 0.0017, 0.0011, 0.0007, 0.0004, 0.0003),
        2021: (0.8144, 0.4694, 0.4270, 0.1264, 0.0982, 0.0622, 0.0213, 0.0115, 0.0091, 0.0065,
              0.0044, 0.0032, 0.0024, 0.0014, 0.0009, 0.0006, 0.0003, 0.0002),
        2023: (0.8300, 0.4962, 0.4053, 0.1241, 0.0902, 0.0541, 0.0188, 0.0095, 0.0078, 0.0057,
              0.0039, 0.0028, 0.0021, 0.0013, 0.0008, 0.0005, 0.0003, 0.0002),
        2024: (0.8328, 0.5025, 0.3992, 0.1149, 0.0856, 0.0510, 0.0166, 0.0090, 0.0076, 0.0055,
              0.0039, 0.0029, 0.0023, 0.0014, 0.0009, 0.0006, 0.0003, 0.0002),
        2025: (0.8367, 0.5173, 0.3976, 0.1063, 0.0812, 0.0491, 0.0151, 0.0086, 0.0071, 0.0052,
              0.0037, 0.0028, 0.0022, 0.0013, 0.0008, 0.0005, 0.0002, 0.0002),
    },
    "Neptune": {
        2016: (0.8535, 0.4958, 0.4537, 0.1828, 0.1460, 0.1096, 0.0426, 0.0227, 0.0162, 0.0108,
              0.0067, 0.0044, 0.0032, 0.0018, 0.0012, 0.0008, 0.0005, 0.0004),
        2017: (0.8717, 0.5129, 0.4522, 0.2045, 0.1612, 0.1190, 0.0459, 0.0241, 0.0187, 0.0132,
              0.0084, 0.0057, 0.0041, 0.0023, 0.0015, 0.0010, 0.0006, 0.0005),
        2018: (0.8609, 0.4987, 0.4428, 0.1965, 0.1493, 0.1033, 0.0435, 0.0250, 0.0189, 0.0126,
              0.0077, 0.0051, 0.0038, 0.0022, 0.0014, 0.0010, 0.0006, 0.0005),
        2019: (0.8614, 0.5048, 0.4340, 0.1934, 0.1501, 0.1073, 0.0438, 0.0254, 0.0191, 0.0129,
              0.0081, 0.0054, 0.0039, 0.0022, 0.0014, 0.0009, 0.0006, 0.0005),
        2020: (0.8613, 0.5136, 0.4358, 0.1826, 0.1407, 0.1007, 0.0404, 0.0229, 0.0179, 0.0123,
              0.0079, 0.0053, 0.0038, 0.0021, 0.0014, 0.0009, 0.0006, 0.0005),
        2021: (0.8620, 0.5195, 0.4364, 0.1794, 0.1413, 0.1027, 0.0389, 0.0220, 0.0173, 0.0119,
              0.0079, 0.0053, 0.0038, 0.0021, 0.0014, 0.0009, 0.0006, 0.0005),
        2022: (0.8626, 0.5189, 0.4519, 0.2008, 0.1508, 0.1079, 0.0473, 0.0284, 0.0232, 0.0175,
              0.0115, 0.0078, 0.0056, 0.0031, 0.0020, 0.0013, 0.0008, 0.0006),
        2023: (0.8728, 0.5290, 0.4609, 0.2053, 0.1558, 0.1099, 0.0451, 0.0270, 0.0225, 0.0165,
              0.0112, 0.0079, 0.0059, 0.0032, 0.0019, 0.0013, 0.0007, 0.0006),
        2025: (0.8746, 0.5356, 0.4445, 0.1856, 0.1412, 0.0968, 0.0373, 0.0201, 0.0166, 0.0120,
              0.0079, 0.0054, 0.0039, 0.0022, 0.0014, 0.0010, 0.0006, 0.0005),
    },
}


# The disc's extent as post.geometry measures it (where the brightness has fallen to half the
# planet's brightest) is smaller than its true equatorial diameter, which BALANCE's u is counted in:
# limb darkening and the blur move that edge inwards. The ratio, measured on the OPAL renders blurred
# by 3 % of the diameter (tools/opal_balance.py; Jupiter's agrees with the truth test's stacks, 0.85):
EXTENT_RATIO = {"Jupiter": 0.86, "Saturn": 0.95, "Uranus": 0.92, "Neptune": 0.93, "Mars": 0.97}


def true_diameter(planet, extent_px):
    """The planet's equatorial diameter (px) from its measured extent (post.geometry): for BALANCE's
    u. Saturn's extent is the A ring's; the globe is SATURN_RING_RATIO times smaller."""
    name = (planet or "").strip().capitalize()
    if not extent_px:
        return extent_px
    if name == "Saturn":
        return extent_px / SATURN_RING_RATIO
    return extent_px / EXTENT_RATIO.get(name, 1.0)


def balance_curve(planet, year=None):
    """The planet's balance (u, amplitude): that year's when there is one within a year of `year`,
    else the mean; None for a planet without one. Returns (curve, year used or None)."""
    name = (planet or "").strip().capitalize()
    mean = BALANCE.get(name)
    if mean is None:
        return None, None
    years = BALANCE_YEARS.get(name) or {}
    if year and years:
        y = min(years, key=lambda k: abs(k - int(year)))
        if abs(y - int(year)) <= 1:
            return tuple(zip(BALANCE_POINTS, years[y], strict=True)), y
    return tuple(zip(BALANCE_POINTS, mean, strict=True)), None


def blur_from_balance(planet, centers, ps, pn, d_px, year=None):
    """The blur's MTF H at `centers` (cycles/px), from how far the stack's spectrum (ps - pn, measured
    through disc_window) has fallen below the planet's own balance of scales (BALANCE) at the disc's
    size: H^2 = signal / (c * reference^2), c set at ANCHOR_U. H is 1 up to ANCHOR_U, never rises after
    it, and keeps its last value where the signal is lost in the noise. None for a planet without a
    balance curve or a disc too small to anchor."""
    ref, _ = balance_curve(planet, year)
    if ref is None or not d_px:
        return None
    ru, ra = np.asarray(ref, np.float64).T
    u = np.asarray(centers, np.float64) * d_px
    r2 = (10.0 ** np.interp(u, ru, np.log10(ra))) ** 2
    sig = ps - pn
    band = (u >= ANCHOR_U[0]) & (u <= ANCHOR_U[1]) & (sig > 0)
    if not band.any():                    # rings too coarse for the band: the one nearest its middle
        k = int(np.argmin(np.abs(u - 0.5 * sum(ANCHOR_U))))
        if sig[k] <= 0 or not ANCHOR_U[0] / 2 <= u[k] <= ANCHOR_U[1] * 2:
            return None
        band = np.arange(len(u)) == k
    c = float(np.median(sig[band] / r2[band]))
    h = np.ones(len(centers))
    last = 1.0
    for k in range(len(centers)):
        if u[k] > ANCHOR_U[1] and sig[k] > pn[k]:
            last = min(last, math.sqrt(max(sig[k], 0.0) / (c * r2[k])))
        if u[k] > ANCHOR_U[1]:
            h[k] = last
    return np.clip(h, 1e-3, 1.0)
