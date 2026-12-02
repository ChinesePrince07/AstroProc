"""Restoring a stack from its own measurements: what planetproc's faithful finish, and solarproc's and lunarproc's, have in common.

1. Signal and noise at each scale (snr_curve): the half-stacks' difference is the noise, raised to
   match the stack's own power at scales finer than any telescope resolves (noise both halves share).
2. The blur (blur_from_spectrum): the scene's detail taken to fall as f^-SCENE_SLOPE before the
   atmosphere blurs it; a tool with a better model of its target (planetproc's planets' balance of
   scales) passes its own.
3. The resolution limit (diffraction_cutoff, supported_cutoff): nothing finer than the aperture
   allows, or the data supports, is restored.

From these a Wiener filter (wiener_transfer, or restore_transfer with local_wiener weighing it by the
local noise):

    G(f) = T(f) / H(f) * SNR(f) / (1 + SNR(f))

with H the measured blur and T the target response (a smooth fall to the supported cut-off, times
the aperture's diffraction MTF). Also: the scattered-light halo around a disc (remove_halo), the
disc's spectrum through a smooth window (disc_spectrum), and the smear dispersion leaves in each
colour channel (dispersion_smear, smear_correction).
"""
from __future__ import annotations

import math

import cv2
import numpy as np

WAVELENGTH_UM = 0.55          # the diffraction limit is taken at green
WIENER_K = 1.0               # SNR / (SNR + k): k = 1 is the Wiener filter (least-squares best)
SUPPORT_SNR = 0.5            # where the restoration's target response has fallen to TARGET_AT_CUTOFF:
#                              where the noise is twice the signal (the Wiener factor is the main limit;
#                              at SNR 1 the two together cut detail the data still hold, on a real capture)
HIGH_F = 0.40                 # cycles/px: beyond this a planetary stack holds noise only (checked per capture)


def diffraction_cutoff(aperture_mm, arcsec_px):
    """The aperture's cut-off frequency in cycles per pixel (D / lambda, in the image's sampling)."""
    if not aperture_mm or not arcsec_px:
        return None
    cyc_per_arcsec = (aperture_mm * 1e-3) / (WAVELENGTH_UM * 1e-6) / 206264.8
    return cyc_per_arcsec * arcsec_px


def diffraction_mtf(f, fc):
    """MTF of a clear circular aperture with cut-off fc (cycles/px)."""
    if not fc:
        return np.ones_like(f)
    v = np.clip(np.asarray(f, np.float64) / fc, 0.0, 1.0)
    return (2.0 / math.pi) * (np.arccos(v) - v * np.sqrt(1.0 - v * v))


def snr_curve(ps, pn, centers):
    """Signal-to-noise per ring of the spectrum, and the factor the half-stack noise was raised by to
    account for noise both halves share (the stack's power beyond HIGH_F is all noise)."""
    hi = centers > HIGH_F
    share = 1.0
    if hi.any() and np.all(pn[hi] > 0):
        share = float(max(1.0, np.median(ps[hi] / pn[hi])))
    pn = pn * share
    snr = np.maximum(ps - pn, 0.0) / np.maximum(pn, 1e-30)
    # once the signal has sunk into the noise it is not trusted to come back
    return np.minimum.accumulate(snr), share


SCENE_SLOPE = 3.0            # the planet's power spectrum, unblurred, taken to fall as f^-SCENE_SLOPE
ANCHOR_F = (0.03, 0.12)      # cycles/px: where the stack's spectrum is taken to be (nearly) unblurred


HALO_WIDTHS = (0.03, 0.06, 0.12, 0.25, 0.5)     # the halo's components: Gaussians this many diameters wide


def _halo_parts(x, inside, widths):
    xi = (x * inside).astype(np.float32)
    return [cv2.GaussianBlur(xi, (0, 0), w, borderType=cv2.BORDER_CONSTANT) for w in widths]


def remove_halo(img, lum, sd, sig, d_px, noise=None):
    """Take out the light the atmosphere and the optics scattered far from where it belongs: the
    glow around the planet. The planet has no light beyond its limb, so what the sky holds there
    (from 4 blur sigmas out to half a diameter) is that scattered light. It is fitted as a sum of wide
    Gaussians (HALO_WIDTHS, none narrower than 3 sigmas: the blur's core is the restoration's job) of the planet's own light, non-negative amounts; the same scattered
    light lies over the disc too, and is taken out of every channel there and in the sky:
    y = (stack - halo(y)) / (1 - share), a few times over. Returns (img, noise, report); img
    unchanged (report None) when there is no measurable glow or too little sky around the planet."""
    from scipy.optimize import lsq_linear
    inside = (sd > -2.0 * sig).astype(np.float32)
    sky = (sd < -4.0 * sig) & (sd > -0.5 * d_px)
    if sky.sum() < 200:
        return img, noise, None
    widths = sorted({round(max(w * d_px, 3.0 * sig), 1) for w in HALO_WIDTHS})   # wider than the blur's core
    parts = _halo_parts(lum, inside, widths)
    A = np.vstack([p[sky] for p in parts] + [np.ones(int(sky.sum()), np.float32)]).T
    fit = lsq_linear(A.astype(np.float64), lum[sky].astype(np.float64), bounds=([0.0] * len(parts) + [-np.inf], [np.inf] * (len(parts) + 1)))
    a = fit.x[:-1]
    share = float(a.sum())
    if share < 0.005:
        return img, noise, None
    if share > 0.6:                       # more than that is not a halo but a failed fit
        a, share = a * 0.6 / share, 0.6
    multi = img.ndim == 3
    chans = [img[..., c] for c in range(img.shape[2])] if multi else [img]
    out = []
    for ch in chans:
        y = ch.copy()
        for _ in range(4):
            halo = sum(w * p for w, p in zip(a, _halo_parts(y, inside, widths), strict=True))
            y = (ch - halo) / (1.0 - share)
        out.append(np.maximum(y, 0.0))
    res = np.dstack(out) if multi else out[0]
    if noise is not None:
        noise = noise / (1.0 - share)
    rep = {"share": round(share, 3),
           "parts": {f"{w:.0f}px": round(float(x), 4) for w, x in zip(widths, a, strict=True) if x > 1e-4},
           "sky_before": round(float(np.median(lum[sky])), 5),
           "sky_after": round(float(np.median(to_lum_any(res)[sky])), 5)}
    return res.astype(np.float32), noise, rep


def to_lum_any(x):
    return x.mean(axis=2) if x.ndim == 3 else x


def disc_window(sd, d_px, sig=0.0):
    """The disc's interior (in from the limb by a 25th of its diameter, at least 4 px and 1.5 blur
    sigmas, at most a sixth of it for small discs; the half-stacks differ most at the limb, which
    would count as noise) and the smooth
    window spectra are measured through (that interior blurred by a 20th of the diameter): smooth
    enough that the disc's large-scale shading leaks little into the finer rings."""
    inner = sd > min(max(4.0, d_px / 25.0, 1.5 * sig), d_px / 6.0)
    win = cv2.GaussianBlur(inner.astype(np.float32), (0, 0), max(1.0, min(2.0, d_px / 8.0), d_px / 20.0))
    return inner, win


def ring_power(z, win, edges):
    """Mean power of z * win in rings of frequency (cycles/px) between `edges`."""
    f = np.hypot(np.fft.fftfreq(z.shape[0])[:, None], np.fft.fftfreq(z.shape[1])[None, :])
    n = len(edges) - 1
    ring = np.digitize(f, edges).ravel() - 1
    ok = (ring >= 0) & (ring < n)
    p = np.abs(np.fft.fft2(z * win)).ravel() ** 2
    return np.bincount(ring[ok], p[ok], minlength=n) / np.maximum(np.bincount(ring[ok], minlength=n), 1)


HIGHPASS = 10.0              # disc diameters per sigma of the high-pass (disc_spectrum)


def disc_spectrum(z, sd, d_px, edges, inner=None, win=None, sig=0.0):
    """The power of z on the disc, per ring of frequency (cycles/px) between `edges`. The disc's
    large-scale shading is far stronger than its detail, and through any window some of it leaks into
    the finer rings; so the finer rings are measured on z less a blur of it (sigma a tenth of the
    diameter), with that high-pass's own response divided out, and the coarse rings (where the
    high-pass passes less than 80 %) on z itself."""
    if inner is None or win is None:
        inner, win = disc_window(sd, d_px, sig)
    z = np.asarray(z, np.float32)
    z0 = z - float(np.median(z[inner]))
    plain = ring_power(z0, win, edges)
    s_hp = max(d_px / HIGHPASS, 1.0)
    hp = ring_power(z - cv2.GaussianBlur(z, (0, 0), s_hp), win, edges)
    fc = 0.5 * (edges[:-1] + edges[1:])
    t = 1.0 - np.exp(-2.0 * math.pi ** 2 * s_hp ** 2 * fc ** 2)
    return np.where(t >= 0.8, hp / np.maximum(t, 1e-6) ** 2, plain)


def blur_from_spectrum(centers, ps, pn, d_px):
    """The blur's MTF H at `centers`, from the stack's own spectrum: the planet's detail is taken to
    fall as f^-SCENE_SLOPE before the atmosphere blurs it, so H^2 = signal / (A f^-SCENE_SLOPE), with A
    set where the signal is least blurred (the largest signal * f^SCENE_SLOPE among the rings within
    ANCHOR_F, finer than a quarter of the disc). H is 1 up to there and never rises after it; where
    the signal is lost in the noise it keeps its last value (the Wiener factor stops the restoration
    there). None when no anchor ring holds signal."""
    sig = ps - pn
    lo = max(ANCHOR_F[0], 4.0 / d_px) if d_px else ANCHOR_F[0]
    band = (centers >= lo) & (centers <= ANCHOR_F[1]) & (sig > 0)
    if not band.any():
        return None
    w = np.where(sig > 0, sig, 0.0) * centers ** SCENE_SLOPE
    k0 = int(np.argmax(np.where(band, w, -1.0)))
    h2 = np.ones(len(centers))
    last = 1.0
    for k in range(k0 + 1, len(centers)):
        if sig[k] > pn[k]:                          # trusted only where the signal stands out of the noise
            last = min(last, w[k] / w[k0])
        h2[k] = last
    return np.sqrt(h2)


def supported_cutoff(centers, snr, fc=None):
    """The finest frequency the data supports (cycles/px): where the signal-to-noise falls to
    SUPPORT_SNR (interpolated), and no finer than the telescope's diffraction cut-off `fc`."""
    above = np.nonzero(snr >= SUPPORT_SNR)[0]
    if not len(above):
        f1 = float(centers[0])
    elif above[-1] + 1 >= len(centers):
        f1 = float(centers[-1])
    else:
        k = int(above[-1])
        a, b = math.log(max(snr[k], 1e-6)), math.log(max(snr[k + 1], 1e-6))
        t = (a - math.log(SUPPORT_SNR)) / max(a - b, 1e-9)
        f1 = float(centers[k] + t * (centers[k + 1] - centers[k]))
    return min(f1, fc) if fc else f1


TARGET_ORDER = 4.0            # how sharply the target's response falls near its cut-off
TARGET_AT_CUTOFF = 0.3          # 0.1 left Saturn and Jupiter soft, 0.5 grainy


def target_mtf(f, f_target):
    """The response the result is restored to: 1 at coarse scales, falling smoothly (a super-Gaussian
    of order TARGET_ORDER) to TARGET_AT_CUTOFF at the finest supported frequency. Smooth, so the
    result's point spread function has no rings; flat to well short of the cut-off, so it keeps the
    detail the data supports at full contrast."""
    if not f_target:
        return np.ones_like(np.asarray(f, np.float64))
    return np.exp(math.log(TARGET_AT_CUTOFF) * (np.asarray(f, np.float64) / f_target) ** TARGET_ORDER)


TARGET_DIFFRACTION = True     # restore to the telescope's own diffraction-limited response (not beyond it)


def _target(f, f_target, fc):
    t = target_mtf(f, f_target)
    return t * diffraction_mtf(f, fc) if (TARGET_DIFFRACTION and fc) else t


def wiener_transfer(centers, snr, h=None, f_target=None, max_gain=30.0, fc=None):
    """G(f) for any f (cycles/px): the measured blur `h` (MTF at `centers`; None: none known) undone
    and replaced by that of a perfect telescope whose cut-off is `f_target` (the finest scale the
    data supports), times the Wiener factor SNR / (SNR + WIENER_K). The target's MTF falls smoothly
    to 0 at its cut-off, so the result has a clean point spread function (an Airy pattern) and no
    ringing from cutting the spectrum off abruptly."""
    log_snr = np.log10(np.maximum(snr, 1e-6))
    log_h = np.zeros(len(centers)) if h is None else np.log10(np.maximum(h, 1e-6))

    def transfer(f):
        f = np.asarray(f, np.float64)
        s = 10.0 ** np.interp(f, centers, log_snr, left=log_snr[0], right=-6.0)
        hh = 10.0 ** np.interp(f, centers, log_h, left=0.0, right=log_h[-1])
        g = _target(f, f_target, fc) / hh * s / (WIENER_K + s)
        g = np.clip(g, 1.0, max_gain)
        return g
    return transfer


LOCAL_EDGES = (0.03, 0.045, 0.065, 0.095, 0.14, 0.2, 0.3)   # cycles/px: the bands the local weights act in


def filter2d(x, transfer):
    """x with each frequency (fy, fx in cycles/px) multiplied by transfer(fy, fx) (reflect-padded FFT)."""
    h, w = x.shape
    pad = int(min(64, max(8, min(h, w) // 4)))
    xp = cv2.copyMakeBorder(np.asarray(x, np.float32), pad, pad, pad, pad, cv2.BORDER_REFLECT)
    hh, ww = xp.shape
    fy, fx = np.fft.fftfreq(hh)[:, None], np.fft.rfftfreq(ww)[None, :]
    out = np.fft.irfft2(np.fft.rfft2(xp) * transfer(fy, fx), s=(hh, ww))
    return out[pad:pad + h, pad:pad + w].astype(np.float32)


def _bands(x, edges):
    """x split into bands of frequency that add up to x: below edges[0], between edges, above the
    last (smooth Gaussian steps, so nothing rings)."""
    h, w = x.shape
    pad = int(min(64, max(8, min(h, w) // 4)))
    xp = cv2.copyMakeBorder(np.asarray(x, np.float32), pad, pad, pad, pad, cv2.BORDER_REFLECT)
    hh, ww = xp.shape
    f = np.hypot(np.fft.fftfreq(hh)[:, None], np.fft.rfftfreq(ww)[None, :])
    X = np.fft.rfft2(xp)
    lows = [np.exp(-0.5 * (f / e) ** 2 * 2.0 * math.log(2.0)) for e in edges]   # half at each edge
    parts, prev = [], np.zeros_like(f)
    for lo in lows + [np.ones_like(f)]:
        parts.append(np.fft.irfft2(X * (lo - prev), s=(hh, ww))[pad:pad + h, pad:pad + w].astype(np.float32))
        prev = lo
    return parts


def local_wiener(restored, noise_restored, share=1.0, edges=LOCAL_EDGES):
    """The Wiener factor applied where the noise is, not only per scale: in each band of frequency,
    the restored image's local power P and the (restored) noise image's local power N (over a few
    of the band's periods) give the weight (P - N) / P = SNR / (SNR + 1) at each place. Bright zones
    (more signal) keep their detail; dark belts and the limb's glow, where noise wins, are smoothed.
    Returns (image, mean weight per band)."""
    sb = _bands(restored, edges)
    nb = _bands(noise_restored, edges)
    out = sb[0].copy()
    weights = []
    for k in range(1, len(sb)):
        fc = edges[k - 1] if k - 1 < len(edges) else 0.4
        s = max(2.0, 1.5 / fc)
        p = cv2.GaussianBlur(sb[k] * sb[k], (0, 0), s)
        n = cv2.GaussianBlur(nb[k] * nb[k], (0, 0), s) * share
        wgt = np.clip((p - n) / np.maximum(p, 1e-20), 0.0, 1.0)
        out += wgt * sb[k]
        weights.append(float(np.mean(wgt)))
    return out, weights


def dispersion_smear(shift_rb_px, channel):
    """The smear left inside one colour channel by the atmosphere's dispersion, from the measured
    offset between red and blue (px, the vector blue minus red) after the channels were aligned:
    each channel spans a band of wavelengths, refracted by different amounts. Lengths relative to
    the red-blue offset, from the refraction of air across a colour camera's bands (Edlen):
    blue 0.93, green 0.65, red 0.36."""
    k = {"B": 0.93, "G": 0.65, "R": 0.36}[channel]
    dx, dy = shift_rb_px
    return k * math.hypot(dx, dy), math.atan2(dy, dx)


def smear_correction(length, angle, max_gain=3.0):
    """A transfer (fy, fx) that undoes a straight smear of `length` px at `angle`, beyond its
    average over directions (the radial blur estimate already holds that): ring-mean / directional,
    held to [1/max_gain, max_gain]."""
    th = np.linspace(0.0, math.pi, 90, endpoint=False)
    fr = np.linspace(0.0, 0.75, 151)
    ring = np.abs(np.sinc(length * fr[:, None] * np.cos(th)[None, :])).mean(axis=1)

    def t(fy, fx):
        if length < 0.3:
            return np.ones(np.broadcast(fy, fx).shape)
        proj = fx * math.cos(angle) + fy * math.sin(angle)
        d = np.abs(np.sinc(length * proj))
        mean = np.interp(np.hypot(fy, fx), fr, ring)
        return np.clip(mean / np.maximum(d, 1e-3), 1.0 / max_gain, max_gain)
    return t


def restore_transfer(centers, h, f_target, max_gain=30.0, fc=None):
    """G(f) = target(f) / H(f), held to [1, max_gain]: the restoration before any Wiener factor (for
    local_wiener, which weighs it by the local noise)."""
    log_h = np.zeros(len(centers)) if h is None else np.log10(np.maximum(h, 1e-6))

    def transfer(f):
        f = np.asarray(f, np.float64)
        hh = 10.0 ** np.interp(f, centers, log_h, left=0.0, right=log_h[-1])
        return np.clip(_target(f, f_target, fc) / hh, 1.0, max_gain)
    return transfer


def resolution_report(centers, snr, arcsec_px, fc):
    """The finest scale with signal above the noise, in px and (with an image scale) arcsec, and
    the diffraction limit beside it."""
    above = np.nonzero(snr >= 1.0)[0]
    out = {}
    if len(above):
        f1 = float(centers[above[-1]])
        out["finest_signal_px"] = round(1.0 / f1, 2)
        if arcsec_px:
            out["finest_signal_arcsec"] = round(arcsec_px / f1, 2)
    if fc:
        out["diffraction_limit_px"] = round(1.0 / fc, 2)
        if arcsec_px:
            out["diffraction_limit_arcsec"] = round(arcsec_px / fc, 2)
    return out
