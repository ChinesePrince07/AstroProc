"""The shared gear file: the cameras, optics, accessories and mounts you own, named setups built
from them, and which setup each capture used.

One file serves every tool: astro_gear.json in the tools folder (next to astrocore), or the file
named by the ASTRO_GEAR environment variable. AstroProc's Gear tab edits it; tools only read it.

    gear = load()                          # {} parts when there is no file yet
    for s in setups(gear): print(s.describe())
    m = match(gear, "Canon EOS 4000D", exif_focal_mm=None, folder=r"D:\\Astrophotography\\M 42\\2026-01-05")
    if m and m.setup: m.setup.focal_mm, m.setup.pixel_um, m.how   # m.candidates when m.by_scale

Matching a capture (match): a folder override (the capture folder or one above it), else a lens
setup for this camera whose focal length agrees with the EXIF focal length (5 %, or inside a
zoom's range), else a telescope setup whose focal length agrees with it (5 %, with or without
its accessories: the FOCALLEN a capture program such as NINA, ASIAIR or SharpCap writes in a FITS
header is the telescope's), else, for frames with no focal length (a telescope on a T-ring), the
camera's locked setup, else its only telescope setup. A focal length that fits none of the
camera's setups matches nothing, even with a locked setup: it may be a lens's. A camera with two or more telescope setups
and none of them locked (a Mak with and without a reducer) gives a Match with no setup yet and
the camera's telescope setups as its candidates (how = BY_SCALE): the tool measures its image
scale and pick_by_scale chooses among them. Nothing found -> None, and the
tool uses EXIF and its own settings.

pick_by_scale(candidates, measured): the candidate whose image scale is nearest the measured one,
within PICK_TOLERANCE (35 %). When it is not clearly nearer than the next one (by PICK_MARGIN,
10 %) it is still taken, as a tie (ScalePick.tied; the first listed when the scales are equal),
and the log and the record say so. None within PICK_TOLERANCE chooses nothing, with the runner-up
and every candidate's scale for the message. When the scale can't be measured at all, first_listed
takes the first of the camera's setups, in the Gear tab's order.

Filters are a part of their own ("filters"). A setup lists the ones always in the light path
("filters": a solar film, a continuum filter, an IR-pass, ND plus polariser) and, for a camera
behind a filter wheel, the ones you choose between ("wheel"). The setup works out what the light
is (setup.light: "white-light", "h-alpha", "ca-k", "ir-pass", ...), how much gets through
(setup.transmission) and whether a solar filter is in front (setup.solar_filter), so a tool takes
its processing path from the setup. setup.with_wheel_filter(text) picks the wheel filter a frame's
FILTER header names.

The built-in list of popular gear (database(), find()) is data/gear_db.json; every entry names the
spec page its numbers came from.

This module uses the standard library only, so AstroProc can load it straight from the file.
"""
from __future__ import annotations

import json
import math
import os
import re
import tempfile
from dataclasses import dataclass, field, replace
from pathlib import Path

FILE_NAME = "astro_gear.json"
VERSION = 1
PARTS = ("cameras", "optics", "accessories", "filters", "mounts")
OPTIC_KINDS = ("telescope", "lens")
ACCESSORY_KINDS = ("reducer", "barlow", "teleconverter", "flattener", "corrector", "diagonal", "adc",
                   "filter_wheel", "extension", "other")
# What a filter does to the light. The first group is for the Sun (a solar filter or the narrow
# line a solar telescope isolates), the rest for the Moon, planets and deep sky.
FILTER_KINDS = ("white-light", "continuum", "h-alpha", "ca-k", "nd", "polarizer", "ir-pass", "uv-pass",
                "uv-ir-cut", "colour", "narrowband", "light-pollution", "other")
SOLAR_FILTER_KINDS = ("white-light", "h-alpha", "ca-k")   # these make looking at the Sun possible
FILTER_MEDIA = ("film", "glass", "herschel wedge", "etalon", "interference", "other")
COLOUR_BANDS = ("L", "R", "G", "B")
KIND_CENTRE_NM = {"h-alpha": 656.28, "ca-k": 393.37}      # used when a filter gives no centre
MOUNT_KINDS = ("equatorial", "tracker", "altaz", "fixed")
FOCAL_TOLERANCE = 0.05
DB_PATH = Path(__file__).resolve().parent / "data" / "gear_db.json"


# --------------------------------------------------------------------------- the file

def default_path() -> Path:
    """ASTRO_GEAR if set, else <tools folder>/astro_gear.json (the folder holding astrocore)."""
    env = os.environ.get("ASTRO_GEAR")
    if env:
        return Path(env)
    # <tools>/astrocore/astrocore/gear.py
    return Path(__file__).resolve().parents[2] / FILE_NAME


def empty() -> dict:
    return {"version": VERSION, "cameras": [], "optics": [], "accessories": [], "filters": [],
            "mounts": [], "setups": [], "folders": {}}


def load(path: str | Path | None = None) -> dict:
    """The gear file, normalised (missing parts added). No file -> empty(). A file that cannot be
    read raises ValueError with the reason."""
    p = Path(path) if path else default_path()
    if not p.is_file():
        return empty()
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        raise ValueError(f"{p}: {e}") from e
    if not isinstance(data, dict):
        raise ValueError(f"{p}: not a gear file")
    return normalise(data)


def _is_locked(s: dict) -> bool:
    """A setup locked to its camera: "locked", or "default" in an older gear file."""
    return bool(s["locked"] if "locked" in s else s.get("default"))


def normalise(data: dict) -> dict:
    g = empty()
    for k in PARTS + ("setups",):
        g[k] = [dict(x) for x in (data.get(k) or []) if isinstance(x, dict) and str(x.get("name", "")).strip()]
        for x in g[k]:
            x["name"] = str(x["name"]).strip()
    for x in g["setups"]:                      # the old "default" key (astrocore < 0.35) becomes "locked"
        if "default" in x:
            if _is_locked(x):
                x["locked"] = True
            x.pop("default")
        if "locked" in x and not x["locked"]:
            x.pop("locked")
    g["folders"] = {str(k): str(v) for k, v in (data.get("folders") or {}).items() if str(v).strip()}
    for k, v in data.items():
        if k not in g:
            g[k] = v
    g["version"] = VERSION
    return g


def save(gear: dict, path: str | Path | None = None) -> Path:
    """Check and write the gear file (atomically). Raises ValueError listing the problems."""
    g = normalise(gear)
    problems = validate(g)
    if problems:
        raise ValueError("; ".join(problems))
    p = Path(path) if path else default_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".astro_gear_", suffix=".json", dir=str(p.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(g, f, indent=2, ensure_ascii=False)
            f.write("\n")
        os.replace(tmp, p)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return p


def _num(x) -> float | None:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _pos(x) -> bool:
    v = _num(x)
    return v is not None and v > 0


def validate(gear: dict) -> list[str]:
    """Problems that would make the file useless (empty list = fine)."""
    out: list[str] = []
    g = gear
    for part in PARTS + ("setups",):
        names = [x.get("name", "") for x in g.get(part, [])]
        dup = sorted({n for n in names if names.count(n) > 1})
        if dup:
            out.append(f"{part}: the name{'s' if len(dup) > 1 else ''} {', '.join(dup)} "
                       f"{'are' if len(dup) > 1 else 'is'} used twice")
    for c in g.get("cameras", []):
        if camera_pixel_um(c) is None:
            out.append(f"camera {c['name']}: needs a pixel size (or sensor size and pixel count)")
        if camera_sensor_mm(c) is None:
            out.append(f"camera {c['name']}: needs a sensor size (or pixel size and pixel count)")
    for o in g.get("optics", []):
        if o.get("kind", "telescope") not in OPTIC_KINDS:
            out.append(f"optic {o['name']}: kind must be telescope or lens")
        if not _pos(o.get("focal_mm")):
            out.append(f"optic {o['name']}: needs a focal length")
        lo, hi = _num(o.get("focal_min_mm")), _num(o.get("focal_max_mm"))
        if (lo or hi) and not (lo and hi and 0 < lo < hi):
            out.append(f"optic {o['name']}: a zoom range needs shortest < longest focal length")
    for a in g.get("accessories", []):
        if not _pos(a.get("factor", 1.0)):
            out.append(f"accessory {a['name']}: the focal-length factor must be above 0")
        if a.get("backfocus_mm") is not None and not _pos(a["backfocus_mm"]):
            out.append(f"accessory {a['name']}: backfocus_mm (camera-side spacing, mm) must be above 0")
    for f in g.get("filters", []):
        out.extend(check_filter(f))
    for m in g.get("mounts", []):
        if m.get("kind", "equatorial") not in MOUNT_KINDS:
            out.append(f"mount {m['name']}: kind must be one of {', '.join(MOUNT_KINDS)}")
    cams = {c["name"] for c in g.get("cameras", [])}
    opts = {o["name"] for o in g.get("optics", [])}
    accs = {a["name"] for a in g.get("accessories", [])}
    flts = {f["name"] for f in g.get("filters", [])}
    mnts = {m["name"] for m in g.get("mounts", [])}
    for s in g.get("setups", []):
        n = s["name"]
        if s.get("camera") not in cams:
            out.append(f"setup {n}: camera {s.get('camera')!r} is not in your cameras")
        if s.get("optic") not in opts:
            out.append(f"setup {n}: optic {s.get('optic')!r} is not in your optics")
        for a in s.get("accessories") or []:
            if a not in accs:
                out.append(f"setup {n}: accessory {a!r} is not in your accessories")
        for key, what in (("filters", "filters"), ("wheel", "filter wheel")):
            for f in s.get(key) or []:
                if f not in flts:
                    out.append(f"setup {n}: {what} entry {f!r} is not in your filters")
        both = sorted(set(s.get("filters") or []) & set(s.get("wheel") or []))
        if both:
            out.append(f"setup {n}: {', '.join(both)} cannot be both always in the light path and on the wheel")
        if s.get("mount") and s["mount"] not in mnts:
            out.append(f"setup {n}: mount {s['mount']!r} is not in your mounts")
        if s.get("focal_mm") is not None and not _pos(s.get("focal_mm")):
            out.append(f"setup {n}: the focal length must be above 0")
    setups_ = {s["name"] for s in g.get("setups", [])}
    for folder, sname in (g.get("folders") or {}).items():
        if sname not in setups_:
            out.append(f"folder {folder}: setup {sname!r} does not exist")
    locked: dict[str, list[str]] = {}
    for s in g.get("setups", []):
        if _is_locked(s):
            locked.setdefault(s.get("camera", ""), []).append(s["name"])
    for cam, names in locked.items():
        if len(names) > 1:
            out.append(f"camera {cam}: only one setup can be locked ({', '.join(names)})")
    return out


# --------------------------------------------------------------------------- parts

def camera_pixel_um(c: dict) -> float | None:
    p = _num(c.get("pixel_um"))
    if p and p > 0:
        return p
    s, px = c.get("sensor_mm"), c.get("pixels")
    if s and px and _pos(s[0]) and _pos(px[0]):
        return round(float(s[0]) * 1000 / float(px[0]), 3)
    return None


def camera_sensor_mm(c: dict) -> tuple[float, float] | None:
    s = c.get("sensor_mm")
    if s and len(s) == 2 and _pos(s[0]) and _pos(s[1]):
        return float(s[0]), float(s[1])
    px, p = c.get("pixels"), _num(c.get("pixel_um"))
    if px and len(px) == 2 and p and _pos(px[0]) and _pos(px[1]):
        return round(px[0] * p / 1000, 2), round(px[1] * p / 1000, 2)
    return None


def _by_name(gear: dict, part: str, name: str | None) -> dict | None:
    if not name:
        return None
    for x in gear.get(part, []):
        if x["name"] == name:
            return x
    return None


def norm_model(name: str) -> str:
    """Model names compare case-blind, with spacing, a "Pro" suffix and a "ZWO "/"QHYCCD-" prefix ignored."""
    m = " ".join((name or "").lower().replace("_", " ").split())
    m = re.sub(r"^(zwo |qhyccd-|player one )", "", m)
    return m[:-4] if m.endswith(" pro") else m


def camera_for_model(gear: dict, model: str) -> list[dict]:
    """Your cameras whose name or EXIF/FITS names match this model string."""
    key = norm_model(model)
    if not key:
        return []
    return [c for c in gear.get("cameras", [])
            if key in {norm_model(x) for x in [c["name"], *(c.get("exif") or [])]}]


# --------------------------------------------------------------------------- filters

def check_filter(f: dict) -> list[str]:
    """Problems with one filter entry (empty list = fine)."""
    n, out = f.get("name", "?"), []
    if f.get("kind", "other") not in FILTER_KINDS:
        out.append(f"filter {n}: kind must be one of {', '.join(FILTER_KINDS)}")
    if f.get("medium") is not None and f["medium"] not in FILTER_MEDIA:
        out.append(f"filter {n}: medium must be one of {', '.join(FILTER_MEDIA)}")
    if f.get("band") and f.get("kind") == "colour" and f["band"] not in COLOUR_BANDS:
        out.append(f"filter {n}: a colour filter's band must be one of {', '.join(COLOUR_BANDS)}")
    for key in ("centre_nm", "bandwidth_nm"):
        if f.get(key) is not None and not _pos(f[key]):
            out.append(f"filter {n}: {key} must be above 0")
    if f.get("od") is not None and (_num(f["od"]) is None or _num(f["od"]) < 0):
        out.append(f"filter {n}: the optical density (od) must be 0 or more")
    t = _num(f.get("transmission")) if f.get("transmission") is not None else None
    if f.get("transmission") is not None and not (t and 0 < t <= 1):
        out.append(f"filter {n}: transmission is a share above 0 and up to 1 (0.9 = 90 %)")
    if f.get("od") is not None and t and _num(f["od"]) is not None and abs(10 ** -_num(f["od"]) - t) > 0.1 * t:
        out.append(f"filter {n}: od {f['od']} and transmission {f['transmission']} disagree (give one)")
    r = f.get("range_nm")
    if r is not None:
        lo = _num(r[0]) if isinstance(r, (list, tuple)) and len(r) == 2 else None
        hi = _num(r[1]) if isinstance(r, (list, tuple)) and len(r) == 2 and r[1] is not None else None
        if not (lo and lo > 0) or (isinstance(r, (list, tuple)) and len(r) == 2 and r[1] is not None
                                   and not (hi and hi > lo)):
            out.append(f"filter {n}: range_nm is [shortest, longest] in nm (longest may be null: passes everything above)")
    return out


def filter_od(f: dict) -> float | None:
    """Optical density: given, else from the transmission. None when neither is known."""
    od = _num(f.get("od"))
    if od is not None and od >= 0:
        return od
    t = _num(f.get("transmission"))
    return -math.log10(t) if t and 0 < t <= 1 else None


def filter_transmission(f: dict) -> float | None:
    """Share of the light passed (1 = all): given, else 10^-od. None when neither is known."""
    t = _num(f.get("transmission"))
    if t and 0 < t <= 1:
        return t
    od = _num(f.get("od"))
    return 10 ** -od if od is not None and od >= 0 else None


def filter_centre_nm(f: dict) -> float | None:
    """Centre wavelength: given, else the line the kind names (H-alpha, Ca-K), else the middle of range_nm."""
    c = _num(f.get("centre_nm"))
    if c and c > 0:
        return c
    if f.get("kind") in KIND_CENTRE_NM:
        return KIND_CENTRE_NM[f["kind"]]
    r = f.get("range_nm")
    if r and len(r) == 2 and _pos(r[0]) and r[1] is not None and _pos(r[1]):
        return (float(r[0]) + float(r[1])) / 2
    return None


def filter_band_nm(f: dict) -> tuple[float, float | None] | None:
    """(shortest, longest) wavelength passed, nm; longest None = everything above. From range_nm, else
    centre_nm +- bandwidth_nm/2; None when the filter gives neither."""
    r = f.get("range_nm")
    if r and len(r) == 2 and _pos(r[0]):
        return float(r[0]), (float(r[1]) if r[1] is not None and _pos(r[1]) else None)
    c, bw = filter_centre_nm(f), _num(f.get("bandwidth_nm"))
    if c and bw and bw > 0:
        return c - bw / 2, c + bw / 2
    return None


def _norm_filter(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9.]+", " ", (text or "").lower()).split())


def filter_matches(f: dict, text: str) -> bool:
    """Does a frame's FILTER header (or a folder's name for it) name this filter? It does when the text
    equals the filter's name, one of its `fits` names, or its colour band ("R", "L") compared
    case-blind with spacing and punctuation ignored."""
    key = _norm_filter(text)
    if not key:
        return False
    names = [f.get("name", ""), *(f.get("fits") or [])]
    if f.get("band"):
        names.append(f["band"])
    return key in {_norm_filter(x) for x in names}


# --------------------------------------------------------------------------- setups

@dataclass
class Setup:
    name: str
    camera: dict
    optic: dict
    accessories: list[dict] = field(default_factory=list)
    mount: dict | None = None
    focal_mm: float = 0.0              # effective: optic (or the setup's zoom setting) x accessory factors
    native_focal_mm: float = 0.0       # before accessories
    aperture_mm: float | None = None
    pixel_um: float | None = None
    sensor_mm: tuple[float, float] | None = None
    locked: bool = False               # forced for the camera's frames: the automatic match never overrules it
    mirrored: bool = False
    note: str = ""
    zoom: tuple[float, float] | None = None   # a zoom lens not fixed at one focal length in the setup
    filters: list[dict] = field(default_factory=list)   # always in the light path
    wheel: list[dict] = field(default_factory=list)     # on a filter wheel: one is chosen per capture

    def set_native(self, focal: float) -> None:
        """Use this lens focal length (a zoom's EXIF value); accessories still apply."""
        factor = self.focal_mm / self.native_focal_mm if self.native_focal_mm else 1.0
        self.native_focal_mm = focal
        self.focal_mm = focal * factor

    @property
    def camera_name(self) -> str:
        return self.camera.get("name", "")

    @property
    def is_lens(self) -> bool:
        return self.optic.get("kind") == "lens"

    def with_wheel_filter(self, text: str) -> "Setup | None":
        """A copy of this setup with the wheel filter that a frame's FILTER header (or a folder name)
        names put in the light path, or None when no wheel filter matches. Everything the filters
        decide (light, transmission, bandpass) then follows from the copy."""
        hits = [f for f in self.wheel if filter_matches(f, text)]
        if len(hits) != 1:
            return None
        return replace(self, filters=[*self.filters, hits[0]], wheel=[])

    @property
    def adc(self) -> bool:
        """An atmospheric dispersion corrector is in the setup."""
        return any(a.get("kind") == "adc" for a in self.accessories)

    @property
    def solar_filter(self) -> bool:
        """A filter that makes imaging the Sun possible (white-light, H-alpha or Ca-K) is in the path."""
        return any(f.get("kind") in SOLAR_FILTER_KINDS for f in self.filters)

    @property
    def light(self) -> str | None:
        """What the filters in the path let through, as the tools need to know it: "h-alpha", "ca-k",
        "white-light" (a solar filter, with or without a continuum filter), "narrowband", "ir-pass",
        "uv-pass", "colour" or None (no filter, or only ND, polariser, UV/IR-cut, light-pollution)."""
        kinds = [f.get("kind", "other") for f in self.filters]
        for k in ("h-alpha", "ca-k"):
            if k in kinds:
                return k
        if "white-light" in kinds:
            return "white-light"
        for k in ("narrowband", "ir-pass", "uv-pass", "colour"):
            if k in kinds:
                return k
        return None

    @property
    def continuum(self) -> bool:
        """A solar continuum filter (about 540 nm) is in the path."""
        return any(f.get("kind") == "continuum" for f in self.filters)

    @property
    def band(self) -> str | None:
        """The colour band ("L", "R", "G", "B") of the filter in the path, if it has one."""
        for f in self.filters:
            if f.get("band"):
                return str(f["band"])
        return None

    @property
    def transmission(self) -> float | None:
        """Share of the light all filters pass together, from their od or transmission; None when none
        of them says (filters that give no number are left out)."""
        vals = [t for t in (filter_transmission(f) for f in self.filters) if t is not None]
        if not vals:
            return None
        out = 1.0
        for t in vals:
            out *= t
        return out

    @property
    def bandpass_nm(self) -> tuple[float, float | None] | None:
        """(shortest, longest) wavelength let through, nm, where the filters in the path give it: the
        overlap of their bands (longest None = open-ended). None when no filter gives a band."""
        bands = [b for b in (filter_band_nm(f) for f in self.filters) if b]
        if not bands:
            return None
        lo = max(b[0] for b in bands)
        his = [b[1] for b in bands if b[1] is not None]
        hi = min(his) if his else None
        return (lo, hi) if hi is None or hi > lo else None

    @property
    def tracking(self) -> bool | None:
        if not self.mount:
            return None
        if "tracking" in self.mount:
            return bool(self.mount["tracking"])
        return self.mount.get("kind", "equatorial") != "fixed"

    @property
    def f_ratio(self) -> float | None:
        return self.focal_mm / self.aperture_mm if self.aperture_mm else None

    @property
    def scale_arcsec_px(self) -> float | None:
        return 206.265 * self.pixel_um / self.focal_mm if self.pixel_um and self.focal_mm else None

    @property
    def field_deg(self) -> tuple[float, float] | None:
        if not self.sensor_mm or not self.focal_mm:
            return None
        return tuple(math.degrees(2 * math.atan(s / (2 * self.focal_mm))) for s in self.sensor_mm)

    def describe(self) -> str:
        bits = [f"{self.focal_mm:.0f} mm"]
        if self.f_ratio:
            bits.append(f"f/{self.f_ratio:.1f}")
        if self.scale_arcsec_px:
            bits.append(f"{self.scale_arcsec_px:.2f}\"/px")
        f = self.field_deg
        if f:
            bits.append(f"field {f[0]:.2f}° x {f[1]:.2f}°")
        if self.tracking is False:
            bits.append("no tracking")
        if self.filters:
            bits.append("filter " + " + ".join(f.get("name", "?") for f in self.filters))
        if self.wheel:
            bits.append(f"wheel of {len(self.wheel)}")
        return ", ".join(bits)

    def to_dict(self) -> dict:
        f = self.field_deg
        return {"name": self.name, "camera": self.camera_name, "optic": self.optic.get("name"),
                "accessories": [a.get("name") for a in self.accessories],
                "mount": self.mount.get("name") if self.mount else None,
                "focal_mm": round(self.focal_mm, 1), "aperture_mm": self.aperture_mm,
                "f_ratio": round(self.f_ratio, 2) if self.f_ratio else None,
                "pixel_um": self.pixel_um, "sensor_mm": list(self.sensor_mm) if self.sensor_mm else None,
                "scale_arcsec_px": round(self.scale_arcsec_px, 3) if self.scale_arcsec_px else None,
                "field_deg": [round(x, 3) for x in f] if f else None, "tracking": self.tracking,
                "locked": self.locked, "mirrored": self.mirrored,
                "filters": [f.get("name") for f in self.filters], "wheel": [f.get("name") for f in self.wheel],
                "light": self.light, "solar_filter": self.solar_filter, "adc": self.adc,
                "transmission": round(self.transmission, 6) if self.transmission is not None else None}


def resolve(gear: dict, setup: str | dict) -> Setup | None:
    """A named setup (or a setup dict) with its parts looked up and its numbers worked out.
    None when a part is missing."""
    s = _by_name(gear, "setups", setup) if isinstance(setup, str) else setup
    if not s:
        return None
    cam = _by_name(gear, "cameras", s.get("camera"))
    opt = _by_name(gear, "optics", s.get("optic"))
    if not cam or not opt:
        return None
    accs = [a for a in (_by_name(gear, "accessories", n) for n in s.get("accessories") or []) if a]
    mount = _by_name(gear, "mounts", s.get("mount"))
    native = _num(s.get("focal_mm")) or _num(opt.get("focal_mm")) or 0.0
    factor = 1.0
    for a in accs:
        factor *= _num(a.get("factor", 1.0)) or 1.0
    ap = _num(opt.get("aperture_mm"))
    if not ap and _pos(opt.get("f_number")) and native:
        ap = native / float(opt["f_number"])
    flts = [f for f in (_by_name(gear, "filters", n) for n in s.get("filters") or []) if f]
    wheel = [f for f in (_by_name(gear, "filters", n) for n in s.get("wheel") or []) if f]
    mirrored = bool(s.get("mirrored")) or any(a.get("mirrors") for a in [*accs, *flts])
    lo, hi = _num(opt.get("focal_min_mm")), _num(opt.get("focal_max_mm"))
    zoom = (lo, hi) if opt.get("kind") == "lens" and lo and hi and not _num(s.get("focal_mm")) else None
    return Setup(name=s["name"], camera=cam, optic=opt, accessories=accs, mount=mount,
                 focal_mm=native * factor, native_focal_mm=native, aperture_mm=ap,
                 pixel_um=camera_pixel_um(cam), sensor_mm=camera_sensor_mm(cam),
                 locked=_is_locked(s), mirrored=mirrored, note=str(s.get("note", "")), zoom=zoom,
                 filters=flts, wheel=wheel)


def setups(gear: dict) -> list[Setup]:
    return [r for r in (resolve(gear, s) for s in gear.get("setups", [])) if r]


# --------------------------------------------------------------------------- matching captures

# A camera with 2+ telescope setups and none locked: the image scale chooses
BY_SCALE = "camera, setup chosen by the image scale"          # the match, before the scale is measured
LOCKED = "camera locked"                                       # how, for the setup locked to the camera
BY_FOCAL = "telescope focal length"                            # how, for a telescope that fits the focal length
BY_SCALE_DONE = "camera, then the image scale"                 # how, once the scale has chosen
BY_FIRST_LISTED = "camera, then the first setup listed"        # how, when the scale couldn't be measured
PICK_TOLERANCE = 0.35            # the nearest setup's image scale may be this far from the measured one
PICK_MARGIN = 0.10               # ... and must be this much nearer than the next setup's
PERMANENT = ("to settle it for good, assign the folder a setup or lock one of them to the camera "
             "in AstroProc's Gear tab")


@dataclass
class Match:
    setup: Setup | None          # None only when how is BY_SCALE: see candidates
    how: str                     # "folder", "lens focal length", BY_FOCAL, LOCKED, "only setup", BY_SCALE
    candidates: list[Setup] = field(default_factory=list)   # BY_SCALE: the camera's telescope setups

    @property
    def by_scale(self) -> bool:
        """The setup is still to be chosen among the candidates by the measured image scale."""
        return self.setup is None and bool(self.candidates)


def _norm_path(p: str | Path) -> str:
    s = str(p).replace("\\", "/").rstrip("/")
    return s.lower() if os.name == "nt" or re.match(r"^[A-Za-z]:/", s) else s


def folder_setup(gear: dict, folder: str | Path | None) -> str | None:
    """The setup named for this folder or the nearest folder above it."""
    if not folder or not gear.get("folders"):
        return None
    table = {_norm_path(k): v for k, v in gear["folders"].items()}
    cur = _norm_path(folder)
    while cur:
        if cur in table:
            return table[cur]
        if "/" not in cur:
            break
        cur = cur.rsplit("/", 1)[0]
    return None


def _lens_fits(s: Setup, focal: float) -> float | None:
    """How far off the EXIF focal length is from this lens setup's lens (None: it does not fit).
    EXIF reports the lens's own focal length, before the setup's accessories."""
    if s.zoom:
        lo, hi = s.zoom
        return 0.0 if lo * (1 - FOCAL_TOLERANCE) <= focal <= hi * (1 + FOCAL_TOLERANCE) else None
    want = s.native_focal_mm
    if want and abs(focal - want) <= FOCAL_TOLERANCE * want:
        return abs(focal - want) / want
    return None


def scope_fits(s: Setup, focal: float, native: bool = False) -> float | None:
    """How far off a header's focal length is from this telescope setup's (None: it does not fit,
    within FOCAL_TOLERANCE): its effective focal length (with the reducer or Barlow), or with
    native=True the telescope's own. Capture programs write one or the other."""
    want = s.native_focal_mm if native else s.focal_mm
    if not want or want <= 0:
        return None
    off = abs(focal - want) / want
    return off if off <= FOCAL_TOLERANCE else None


def scope_focal_mismatch(s: Setup, focal: float, one: bool = False) -> str | None:
    """The gear checks' complaint about a header focal length (EXIF or FITS) on telescope setup s, for
    one frame or several (None: it fits its effective focal length or the telescope's own)."""
    if scope_fits(s, focal) is not None or scope_fits(s, focal, native=True) is not None:
        return None
    own = (f"{s.focal_mm:.0f} mm" if abs(s.focal_mm - s.native_focal_mm) < 0.5
           else f"{s.focal_mm:.0f} mm, {s.native_focal_mm:.0f} mm without its accessories")
    where = "its header" if one else "their headers"
    return f"a focal length of {focal:g} mm in {where}, but '{s.name}' is a telescope setup of {own}"


def _match_scope_focal(scopes: list[Setup], focal: float) -> Match | None:
    """The telescope setup a header's focal length points to: one whose effective focal length fits
    (the nearest; a locked one first when two fit as well), else one whose telescope alone fits. Two
    or more fitting only by the telescope's own focal length (a telescope with and without its
    reducer) are left to the image scale (BY_SCALE), unless one is locked."""
    eff = sorted(((d, not s.locked, i, s) for i, s in enumerate(scopes)
                  for d in [scope_fits(s, focal)] if d is not None), key=lambda t: t[:3])
    if eff:
        return Match(eff[0][3], BY_FOCAL)
    nat = [s for s in scopes if scope_fits(s, focal, native=True) is not None]
    locked = [s for s in nat if s.locked]
    if locked or len(nat) == 1:
        return Match((locked or nat)[0], BY_FOCAL)
    return Match(None, BY_SCALE, nat) if nat else None


def match(gear: dict, exif_camera: str | None, exif_focal_mm: float | None = None,
          folder: str | Path | None = None) -> Match | None:
    """Which of your setups took this capture (see the module notes), or None."""
    name = folder_setup(gear, folder)
    if name:
        r = resolve(gear, name)
        if r:
            if r.zoom and _pos(exif_focal_mm):
                r.set_native(float(exif_focal_mm))
            return Match(r, "folder")
    cams = {c["name"] for c in camera_for_model(gear, exif_camera or "")}
    if not cams:
        return None
    mine = [s for s in setups(gear) if s.camera_name in cams]
    focal = _num(exif_focal_mm)
    if focal and focal > 0:
        fits = sorted(((d, i, s) for i, s in enumerate(mine) if s.is_lens
                       for d in [_lens_fits(s, focal)] if d is not None), key=lambda t: (t[0], t[1]))
        if fits:
            s = fits[0][2]
            if s.zoom:
                s.set_native(focal)
            return Match(s, "lens focal length")
        return _match_scope_focal([s for s in mine if not s.is_lens], focal)
    scopes = [s for s in mine if not s.is_lens]
    for s in scopes:
        if s.locked:
            return Match(s, LOCKED)
    if len(scopes) == 1:
        return Match(scopes[0], "only setup")
    if len(scopes) > 1:
        return Match(None, BY_SCALE, scopes)
    return None


# --------------------------------------------------------------------------- choosing by the image scale

def _scale_of(c) -> float | None:
    """A candidate's image scale (arcsec/px): a Setup, or a record with "expected_scale_arcsec_px"."""
    v = c.get("expected_scale_arcsec_px") if isinstance(c, dict) else getattr(c, "scale_arcsec_px", None)
    v = _num(v)
    return v if v and v > 0 else None


def _name_of(c) -> str:
    return str(c.get("setup") or c.get("name") or "") if isinstance(c, dict) else str(getattr(c, "name", ""))


@dataclass
class ScalePick:
    """pick_by_scale's answer. best and runner_up are candidates as given (Setups or records)."""
    measured: float
    best: object | None = None
    runner_up: object | None = None
    best_off: float | None = None        # measured / best's scale - 1
    runner_off: float | None = None
    fits: bool = False                   # best within PICK_TOLERANCE
    clear: bool = False                  # best clearly nearer than the runner-up (or no runner-up)
    ranked: list = field(default_factory=list)   # [(candidate, off)], nearest first; no-scale candidates last

    @property
    def ok(self) -> bool:
        """The nearest is taken: it is within PICK_TOLERANCE, clearly nearer or not (see tied)."""
        return self.best is not None and self.fits

    @property
    def tied(self) -> bool:
        """The nearest is taken but another fits about equally (nearer by less than PICK_MARGIN)."""
        return self.ok and not self.clear

    @property
    def tie_why(self) -> str:
        return "two of them fit about equally"

    @property
    def why(self) -> str:
        """Why nothing was chosen ("" when something was)."""
        if self.ok:
            return ""
        if self.best is None:
            return "none of them has an image scale (a pixel size and focal length) in the gear file"
        return "none of them is within {:.0f}%".format(PICK_TOLERANCE * 100)


def pick_by_scale(candidates, measured: float | None, tolerance: float = PICK_TOLERANCE,
                  margin: float = PICK_MARGIN) -> ScalePick:
    """Among candidates (Setups, or records with "setup" and "expected_scale_arcsec_px"), the one
    whose image scale is nearest the measured one (on a log scale, so 2x coarser and 2x finer are
    as far). Chosen (ok) when it is within `tolerance`; `clear` says whether it is also nearer than
    the next one by `margin` (else it is a tie, `tied`). Equal scales keep the candidates' order."""
    m = _num(measured)
    p = ScalePick(measured=m or 0.0)
    if not m or m <= 0:
        return p
    with_scale = [(i, c, _scale_of(c)) for i, c in enumerate(candidates)]
    scored = sorted(((abs(math.log(m / sc)), i, c, m / sc - 1) for i, c, sc in with_scale if sc),
                    key=lambda t: (round(t[0], 9), t[1]))     # equal distances (to rounding) keep the order
    p.ranked = [(c, off) for _d, _i, c, off in scored] + [(c, None) for _i, c, sc in with_scale if not sc]
    if not scored:
        return p
    d0, _i, p.best, p.best_off = scored[0]
    p.fits = d0 <= math.log(1 + tolerance)
    if len(scored) > 1:
        d1, _j, p.runner_up, p.runner_off = scored[1]
        p.clear = d1 - d0 >= math.log(1 + margin)
    else:
        p.clear = True
    return p


def _off_text(off: float | None) -> str:
    if off is None:
        return "no image scale"
    return f"{abs(off) * 100:.0f}% {'coarser' if off > 0 else 'finer'}"


def describe_candidates(candidates, pick: ScalePick | None = None) -> str:
    """'Mak' 1.620"/px (3% finer), 'Mak + reducer' 2.310"/px (28% coarser): for the messages."""
    offs = {id(c): off for c, off in (pick.ranked if pick else [])}
    order = [c for c, _ in pick.ranked] if pick and pick.ranked else list(candidates)
    bits = []
    for c in order:
        sc = _scale_of(c)
        txt = f"'{_name_of(c)}' " + (f'{sc:.3f}"/px' if sc else "no image scale")
        if pick and sc:
            off = offs.get(id(c))
            if off is not None:
                txt += " (measured: a match)" if abs(off) < 0.005 else f" (measured {_off_text(off)})"
        bits.append(txt)
    return ", ".join(bits)


def pick_record(pick: ScalePick, how: str | None = None) -> dict:
    """What gear.json (or a capture's "gear") keeps of a pick ("scale_pick")."""
    rec = {"measured_scale_arcsec_px": round(pick.measured, 4) if pick.measured else None,
           "chosen": _name_of(pick.best) if pick.ok else None,
           "nearest": _name_of(pick.best) if pick.best is not None else None,
           "nearest_off": round(pick.best_off, 4) if pick.best_off is not None else None,
           "runner_up": _name_of(pick.runner_up) if pick.runner_up is not None else None,
           "runner_up_off": round(pick.runner_off, 4) if pick.runner_off is not None else None,
           "candidates": [{"setup": _name_of(c), "expected_scale_arcsec_px":
                           round(_scale_of(c), 4) if _scale_of(c) else None} for c, _o in pick.ranked],
           "tolerance": PICK_TOLERANCE, "margin": PICK_MARGIN}
    if how:
        rec["measured_from"] = how
    if pick.tied:
        rec["tied"] = True
        rec["why"] = pick.tie_why + "; the nearest was taken"
    elif not pick.ok:
        rec["why"] = pick.why
    return rec


def chosen_text(pick: ScalePick, how: str | None = None) -> str:
    """The log line when the scale chose: which setup, the measured scale and the runner-up (a tie
    says so and why the nearest was taken)."""
    sc = _scale_of(pick.best)
    frm = f" from {how}" if how else ""
    if pick.tied:
        rs = _scale_of(pick.runner_up)
        bits = ([f"the setup gives {sc:.3f}\"/px"] if sc else []) + \
               ([f"'{_name_of(pick.runner_up)}' {rs:.3f}\"/px"] if rs else [])
        return (f"'{_name_of(pick.best)}' taken on a tie: the measured {pick.measured:.3f}\"/px{frm} fits it and "
                f"'{_name_of(pick.runner_up)}' about equally, so the nearest is used"
                + (f" ({', '.join(bits)})" if bits else "") + f" ({PERMANENT})")
    txt = (f"'{_name_of(pick.best)}' chosen by the image scale: measured {pick.measured:.3f}\"/px{frm}"
           + (f", the setup gives {sc:.3f}\"/px" if sc else ""))
    if pick.runner_up is not None:
        rs = _scale_of(pick.runner_up)
        txt += f"; runner-up '{_name_of(pick.runner_up)}'" + (f" {rs:.3f}\"/px" if rs else "")
    return txt + f" ({PERMANENT})"


def first_listed(candidates, why: str) -> tuple[object, dict, str]:
    """The image scale couldn't be measured (why), so it can't choose: the first of the candidates
    (in the Gear tab's order) is taken. Returns (that candidate, the "scale_pick" record, the log
    line). Candidates are Setups or records, as for pick_by_scale."""
    first = candidates[0]
    rec = {"measured_scale_arcsec_px": None, "chosen": _name_of(first), "tied": True, "first_listed": True,
           "why": f"{why}; the first setup listed was taken",
           "candidates": [{"setup": _name_of(c), "expected_scale_arcsec_px":
                           round(_scale_of(c), 4) if _scale_of(c) else None} for c in candidates]}
    note = (f"'{_name_of(first)}' taken, the first listed of {len(list(candidates))} setups: the image scale "
            f"couldn't choose ({why}): {describe_candidates(candidates)} ({PERMANENT})")
    return first, rec, note


def unsettled_text(candidates, pick: ScalePick | None = None, why: str | None = None, what: str = "them") -> str:
    """The pause message when the image scale couldn't choose among a camera's setups."""
    cam = ""
    first = next(iter(candidates), None)
    if first is not None:
        cam = (first.get("camera") if isinstance(first, dict) else getattr(first, "camera_name", "")) or ""
    lead = (f"no gear setup matches {what} by itself: the {cam} has " if cam else
            f"no gear setup matches {what} by itself: the camera has ")
    lead += f"{len(list(candidates))} telescope setups and none is locked, so the image scale chooses"
    if pick is not None and pick.measured:
        reason = why or pick.why
        body = f"; the measured {pick.measured:.3f}\"/px can't choose ({reason}): {describe_candidates(candidates, pick)}"
    else:
        body = f", but {why or 'it could not be measured'}: {describe_candidates(candidates)}"
    return lead + body + f". Choose a setup for the run, or {PERMANENT}"


# --------------------------------------------------------------------------- built-in database

_DB: dict | None = None


def database() -> dict:
    """The built-in gear list (cameras, optics, accessories, mounts), each entry with its source."""
    global _DB
    if _DB is None:
        try:
            _DB = json.loads(DB_PATH.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            _DB = {"cameras": [], "optics": [], "accessories": [], "filters": [], "mounts": []}
    return _DB


def find(part: str, text: str, limit: int = 20) -> list[dict]:
    """Built-in entries of one part whose name (or EXIF name) contains every word of text."""
    words = [w for w in norm_model(text).split() if w]
    out = []
    for e in database().get(part, []):
        hay = " ".join(norm_model(x) for x in [e.get("name", ""), *(e.get("exif") or [])])
        if all(w in hay for w in words):
            out.append(e)
            if len(out) >= limit:
                break
    return out


def from_database(part: str, name: str) -> dict | None:
    """A copy of a built-in entry, ready to add to your gear (named as in the list)."""
    for e in database().get(part, []):
        if e.get("name") == name:
            d = {k: v for k, v in e.items() if k not in ("verified",)}
            d["from_database"] = True
            return json.loads(json.dumps(d))
    return None


def database_camera(model: str) -> dict | None:
    """The built-in entry for a camera model as the camera writes it (EXIF/FITS), or None."""
    key = norm_model(model)
    if not key:
        return None
    for e in database().get("cameras", []):
        if key in {norm_model(x) for x in [e.get("name", ""), *(e.get("exif") or [])]}:
            return e
    return None
