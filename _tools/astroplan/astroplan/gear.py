"""Gear setups (camera + optics) and how well a target suits each one.

The setups come only from the shared gear file (astro_gear.json, edited in AstroProc's Gear tab);
gear.use picks some of them. A setup's field of view and image scale come from the camera's
sensor and the focal length there (reducers and Barlows included). fit() rates a target in a
setup from 0 (no use) to 1 (ideal), with a one-line reason:

* deep-sky objects and the Moon: by how much of the field they fill (best about 30-80% of the
  short side; bigger needs a mosaic, much smaller is lost in the frame);
* planets: by how many pixels their disc covers (more is better, up to what the seeing allows);
* comets: by the coma and tail their brightness suggests (a bright comet's tail spans degrees);
* asteroids and positions: points of light, any setup will do; longer focal lengths show the
  motion of a near-Earth asteroid sooner.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from . import targets as T


@dataclass
class Setup:
    name: str
    camera: str
    focal_mm: float
    pixel_um: float
    sensor_mm: tuple[float, float]
    aperture_mm: float | None = None
    mount: str = "tracking"
    note: str | None = None         # e.g. an assumed sensor size

    @property
    def scale_arcsec_px(self) -> float:
        return 206.265 * self.pixel_um / self.focal_mm

    @property
    def field_deg(self) -> tuple[float, float]:
        return (2 * math.degrees(math.atan(self.sensor_mm[0] / 2 / self.focal_mm)),
                2 * math.degrees(math.atan(self.sensor_mm[1] / 2 / self.focal_mm)))

    @property
    def f_ratio(self) -> float | None:
        return self.focal_mm / self.aperture_mm if self.aperture_mm else None

    def describe(self) -> str:
        fw, fh = self.field_deg
        fr = f", f/{self.f_ratio:.1f}" if self.f_ratio else ""
        return (f"{self.name}: {self.camera}, {self.focal_mm:.0f} mm{fr}: {self.scale_arcsec_px:.2f}\"/px, field "
                f"{fw:.2f} x {fh:.2f} deg ({fw * 60:.0f}' x {fh * 60:.0f}')")

    def to_dict(self) -> dict:
        return {"name": self.name, "camera": self.camera, "focal_mm": self.focal_mm, "pixel_um": self.pixel_um,
                "sensor_mm": list(self.sensor_mm), "aperture_mm": self.aperture_mm, "mount": self.mount,
                "scale_arcsec_px": self.scale_arcsec_px, "field_deg": list(self.field_deg), "note": self.note}


class NoGear(ValueError):
    pass


def shared_gear(settings: dict | None = None) -> tuple[dict | None, str]:
    """The shared gear file (None if it can't be read) and where it is."""
    from astrocore import gear as shared
    path = shared.default_path()
    try:
        return shared.load(path), str(path)
    except ValueError as e:
        return None, f"{path} ({e})"


def from_shared(s) -> Setup:
    """An astroplan setup from an astrocore.gear setup."""
    pu = s.pixel_um or 4.3
    smm = s.sensor_mm
    note = None
    if not smm:
        smm = (22.3, 14.9)
        note = f"sensor size of '{s.camera_name}' unknown: APS-C (22.3 x 14.9 mm) assumed (add it in the Gear tab)"
    return Setup(s.name, s.camera_name, float(s.focal_mm), float(pu), (float(smm[0]), float(smm[1])),
                 float(s.aperture_mm) if s.aperture_mm else None,
                 "fixed" if s.tracking is False else "tracking", note)


def all_setups(settings: dict | None = None) -> list[Setup]:
    """Every setup in the shared gear file (the only place gear comes from)."""
    from astrocore import gear as shared
    g, where = shared_gear(settings)
    if g is None:
        raise NoGear(f"the gear file can't be read: {where}")
    return [from_shared(s) for s in shared.setups(g)]


def setups(settings: dict) -> list[Setup]:
    """The setups to compare: gear.use (names), else all of them. Raises NoGear when there are none."""
    all_ = all_setups(settings)
    if not all_:
        raise NoGear(f"no gear setups yet: add your camera, telescope or lens and a setup in AstroProc's Gear tab "
                     f"({shared_gear()[1]})")
    use = settings["gear"].get("use") or []
    return [s for s in all_ if s.name in use] if use else all_


# --------------------------------------------------------------------------- how well a target suits a setup

def _fill_score(r: float) -> float:
    """Fraction of the field's short side an object fills -> 0..1 (1 between 0.3 and 0.8)."""
    if r <= 0 or not math.isfinite(r):
        return 0.3
    if r < 0.3:
        return max(0.05, (r / 0.3) ** 0.6)
    if r <= 0.8:
        return 1.0
    if r <= 1.0:
        return 1.0 - 1.5 * (r - 0.8)
    return max(0.05, 0.7 / r)                       # needs a mosaic


def comet_extent_deg(mag: float) -> float:
    """A rough size of what's worth framing of a comet of this total magnitude (coma + tail)."""
    if not math.isfinite(mag):
        return 0.3
    if mag < 3:
        return 8.0
    if mag < 5:
        return 3.0
    if mag < 7:
        return 1.0
    if mag < 9:
        return 0.4
    return 0.15


def fit(tgt: T.Target, s: Setup, night: dict | None = None, seeing_arcsec: float = 3.0) -> tuple[float, str]:
    """How well tgt suits setup s (0..1) and why. night: the plan's values at the target's best
    time (magnitude, ang_diam ...) for moving targets."""
    short = min(s.field_deg)
    night = night or {}
    if tgt.kind == T.DEEPSKY:
        size = tgt.maj_arcmin / 60 if math.isfinite(tgt.maj_arcmin) else float("nan")
        if not math.isfinite(size):
            return 0.5, "size not in the catalogue"
        r = size / short
        sc = _fill_score(r)
        if r > 1:
            n = math.ceil(size / (0.85 * short)) * math.ceil((tgt.min_arcmin / 60 if math.isfinite(tgt.min_arcmin)
                                                              else size) / (0.85 * max(s.field_deg)))
            return sc, f"{size * 60:.0f}' wide: {r * 100:.0f}% of the field's short side, needs a mosaic (~{max(n, 2)} panels)"
        return sc, f"{size * 60:.1f}' wide: fills {r * 100:.0f}% of the field's short side"
    if tgt.kind in (T.MOON, T.SUN):
        diam = night.get("ang_diam") or (1865.0 if tgt.kind == T.MOON else 1919.0)
        r = (diam / 3600) / short
        return _fill_score(r), f"{diam / 60:.1f}' {tgt.name}: {r * 100:.0f}% of the field's short side" + \
            (" (a mosaic for the whole disc)" if r > 1 else "")
    if tgt.kind == T.PLANET:
        diam = night.get("ang_diam")
        if not diam or not math.isfinite(diam):
            return 0.5, "disc size unknown"
        px = diam / s.scale_arcsec_px
        useful = diam / max(seeing_arcsec / 3.0, 0.2)        # pixels beyond ~seeing/3 add nothing
        sc = min(1.0, px / max(min(useful, 200.0), 1.0))
        return max(0.02, sc), f"{diam:.1f}\" disc: {px:.0f} px across"
    if tgt.kind == T.COMET:
        ext = comet_extent_deg(night.get("magnitude", float("nan")))
        r = ext / short
        mag = night.get("magnitude", float("nan"))
        what = f"magnitude {mag:.1f}" if math.isfinite(mag) else "magnitude unknown"
        return _fill_score(r), f"{what}: coma and tail about {ext:.1f} deg, {r * 100:.0f}% of the field's short side"
    # asteroids and positions: points of light
    return 1.0, "a point of light: any field will do"


def sampling_notes(s: Setup, tgt: T.Target, seeing: float) -> list[tuple[str, str]]:
    """The setup's sampling before shooting (astrocore.advisor): [(readout, advice or "")].
    Planets, the Sun and the Moon: the f-ratio against the pixel size (lucky imaging, when the
    aperture is known); everything else: the seeing setting in pixels."""
    from astrocore import advisor
    if tgt.kind in (T.PLANET, T.SUN, T.MOON) and s.f_ratio:
        ls = advisor.lucky_sampling(s.f_ratio, s.pixel_um, s.focal_mm)
        word = {"under": "undersampled", "well": "well sampled", "over": "oversampled"}[ls["verdict"]]
        return [(f"{word} for lucky imaging: {ls['text']}", ls["advice"])]
    sm = advisor.sampling(seeing / s.scale_arcsec_px, seeing, s.scale_arcsec_px, measured=False)
    return [(sm["text"], sm["advice"])]


def rank(tgt: T.Target, ss: list[Setup], night: dict | None = None, seeing_arcsec: float = 3.0) -> list[dict]:
    """Setups best first: [{"setup", "score", "why"}]."""
    out = []
    for s in ss:
        sc, why = fit(tgt, s, night, seeing_arcsec)
        out.append({"setup": s, "score": sc, "why": why})
    # ties: the longer focal length, then the finer image scale first
    return sorted(out, key=lambda d: (-round(d["score"], 3), -d["setup"].focal_mm, d["setup"].scale_arcsec_px))
