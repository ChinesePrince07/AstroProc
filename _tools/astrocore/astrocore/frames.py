"""Per-frame loading and measurement.

Each raw file is reduced to a few numbers (sky level, noise, star count,
star size and shape, saturation) plus a small stretched thumbnail.
Classification and grouping happen later in inventory.py.

Brightness values are normalised so that 0 = black level and 1 = sensor clipping.
"""
from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import stars as _stars

RAW_EXTS = {".cr2", ".cr3", ".nef", ".arw", ".dng", ".orf", ".rw2", ".raf", ".pef"}
# every extension read as a light/calibration frame: camera raw, plus formats added with register_reader
FRAME_EXTS = set(RAW_EXTS)
JPEG_EXTS = {".jpg", ".jpeg"}
THUMB_WIDTH = 240


@dataclass
class Frame:
    path: str
    jpeg_pair: str = ""
    camera: str = ""
    timestamp: str = ""             # camera clock, ISO 8601
    night: str = ""                 # YYYY-MM-DD of the evening the night began
    exposure_s: float = float("nan")
    iso: int = 0
    focal_mm: float = 0.0           # from EXIF; 0 = no lens data (telescope)
    optics: str = ""                # "200mm", "telescope", ...
    width: int = 0
    height: int = 0
    black: float = 0.0              # raw ADU
    clip: float = 0.0               # raw ADU used as saturation level
    sky: float = 0.0                # median sky level (0..1 of full scale)
    lit: float = float("nan")       # centre minus corners, raw ADU (> 0: lit like a flat; a dark should be ~0 or below)
    noise: float = 0.0              # pixel noise (same units)
    p99_9: float = 0.0
    sat_frac: float = 0.0
    stars: int = 0
    fwhm_px: float = float("nan")   # median star FWHM, full-resolution pixels
    elong: float = float("nan")     # median star elongation (major/minor axis)
    auto_class: str = ""
    cls: str = ""                   # final class (auto unless set by hand)
    group: str = ""                 # light group / calibration set
    quality: str = ""               # "ok" or the rejection reasons
    score: float = float("nan")     # 0..1 rank within the light group (1 = best)
    notes: str = ""

    def add_note(self, text: str) -> None:
        self.notes = f"{self.notes}; {text}" if self.notes else text

    @property
    def time(self) -> dt.datetime | None:
        try:
            return dt.datetime.fromisoformat(self.timestamp) if self.timestamp else None
        except ValueError:
            return None


def night_of(timestamp: str, split_hour: int = 12) -> str:
    """The evening date a frame's night began on (frames before split_hour belong to the night before)."""
    try:
        t = dt.datetime.fromisoformat(timestamp)
    except (TypeError, ValueError):
        return ""
    return (t - dt.timedelta(hours=split_hour)).date().isoformat()


def optics_label(focal_mm: float, telescope_label: str = "telescope") -> str:
    if focal_mm and focal_mm > 0 and math.isfinite(focal_mm):
        return f"{int(round(focal_mm))}mm"
    return telescope_label


# --------------------------------------------------------------------------- EXIF

def _ratio_to_float(v) -> float:
    try:
        return float(v.num) / float(v.den) if v.den else float("nan")
    except AttributeError:
        return float(v)


# --------------------------------------------------------------------------- metadata

_TIFF_TYPES = {1: ("B", 1), 2: ("s", 1), 3: ("H", 2), 4: ("I", 4), 5: ("II", 8), 7: ("B", 1),
               9: ("i", 4), 10: ("ii", 8), 11: ("f", 4), 12: ("d", 8)}
_TAGS = {0x0110: "Model", 0x829A: "ExposureTime", 0x8827: "ISO", 0x8833: "ISO2", 0x9003: "DateTimeOriginal",
         0x9291: "SubSecTimeOriginal", 0x920A: "FocalLength", 0x0132: "DateTime",
         0xA432: "LensSpecification", 0xA434: "LensModel"}


def tiff_tags(data: bytes) -> dict:
    """The few tags astrocore needs, from a TIFF structure (IFD0, its next IFDs and the
    Exif IFD). A tiny reader: enough for raw files exifread can't open (Canon CR3 keeps
    its EXIF as small TIFF blocks inside an MP4-like container)."""
    import struct
    if len(data) < 8 or data[:2] not in (b"II", b"MM"):
        return {}
    e = "<" if data[:2] == b"II" else ">"
    out: dict = {}
    seen = set()
    todo = [struct.unpack(e + "I", data[4:8])[0]]
    while todo:
        off = todo.pop()
        if off in seen or off <= 0 or off + 2 > len(data):
            continue
        seen.add(off)
        (n,) = struct.unpack(e + "H", data[off:off + 2])
        for i in range(min(n, 512)):
            p = off + 2 + 12 * i
            if p + 12 > len(data):
                break
            tag, typ, cnt = struct.unpack(e + "HHI", data[p:p + 8])
            if tag == 0x8769:                                # Exif IFD
                todo.append(struct.unpack(e + "I", data[p + 8:p + 12])[0])
                continue
            if tag not in _TAGS or typ not in _TIFF_TYPES:
                continue
            fmt, size = _TIFF_TYPES[typ]
            nbytes = size * cnt
            raw = data[p + 8:p + 12] if nbytes <= 4 else \
                data[struct.unpack(e + "I", data[p + 8:p + 12])[0]:][:nbytes]
            try:
                if typ == 2:
                    val = raw[:cnt].split(b"\0")[0].decode("latin-1").strip()
                elif typ in (5, 10) and cnt > 1 and _TAGS[tag] == "LensSpecification":
                    nums = struct.unpack(e + fmt[0] * (2 * cnt), raw[:8 * cnt])
                    val = [a / b if b else 0.0 for a, b in zip(nums[::2], nums[1::2], strict=True)]
                elif typ in (5, 10):
                    a, b = struct.unpack(e + fmt, raw[:8])
                    val = a / b if b else 0.0
                else:
                    val = struct.unpack(e + fmt, raw[:size])[0]
            except (struct.error, UnicodeDecodeError):
                continue
            out.setdefault(_TAGS[tag], val)
        nxt = off + 2 + 12 * n
        if nxt + 4 <= len(data):
            todo.append(struct.unpack(e + "I", data[nxt:nxt + 4])[0])
    return out


def _cr3_blocks(path: Path) -> list[bytes]:
    """The TIFF blocks (CMT1 = camera, CMT2 = exposure) inside a Canon CR3 file's header."""
    import struct
    with open(path, "rb") as fh:
        head = fh.read(4 << 20)
    blocks = []
    for name in (b"CMT1", b"CMT2"):
        i = head.find(name)
        if i >= 4:
            (size,) = struct.unpack(">I", head[i - 4:i])
            blocks.append(head[i + 4:i - 4 + size])
    return blocks


def lens_reported(model, spec) -> bool | None:
    """Did the camera record a lens? `model` is the LensModel tag and `spec` the LensSpecification
    values (min/max focal length, min/max aperture), each None when the file has no such tag.

    True if either names a lens (a model, or a non-zero focal length); False if the file has
    the tag(s) but they are empty, as for a telescope on a T-ring or any lens the body can't
    talk to: the body then still writes a placeholder FocalLength (a Canon EOS 4000D writes 50);
    None if the file has neither tag (older bodies, phones), where nothing says either way."""
    if model is None and spec is None:
        return None
    if model is not None and str(model).strip().strip("\0"):
        return True
    try:
        if spec is not None and any(float(v) > 0 for v in spec):
            return True
    except (TypeError, ValueError):
        return None
    return False


def _metadata_from_tags(t: dict) -> dict:
    out: dict = {}
    if t.get("ExposureTime"):
        out["exposure_s"] = float(t["ExposureTime"])
    iso = t.get("ISO") or t.get("ISO2")
    if iso:
        out["iso"] = int(iso)
    if t.get("FocalLength") is not None and \
            lens_reported(t.get("LensModel"), t.get("LensSpecification")) is not False:
        out["focal_mm"] = float(t["FocalLength"])
    d = t.get("DateTimeOriginal") or t.get("DateTime")
    if d:
        try:
            ts = dt.datetime.strptime(str(d).strip(), "%Y:%m:%d %H:%M:%S")
            digits = "".join(ch for ch in str(t.get("SubSecTimeOriginal", "")) if ch.isdigit())
            if digits:
                ts += dt.timedelta(seconds=float("0." + digits))
            out["timestamp"] = ts.isoformat(timespec="milliseconds")
        except ValueError:
            pass
    if t.get("Model"):
        out["camera"] = str(t["Model"]).strip()
    return out


def _raf_block(path: Path) -> bytes:
    """The EXIF TIFF block of a Fuji RAF file (inside its embedded JPEG preview)."""
    import struct
    with open(path, "rb") as fh:
        head = fh.read(100)
        if not head.startswith(b"FUJIFILMCCD-RAW"):
            return b""
        off, length = struct.unpack(">II", head[84:92])
        fh.seek(off)
        jpg = fh.read(min(length, 1 << 20))
    i = jpg.find(b"Exif\0\0")
    return jpg[i + 6:] if i >= 0 else b""


def read_exif_fallback(path: Path) -> dict:
    """Metadata without exifread: CR3 blocks, RAF's embedded EXIF, else the file read as TIFF
    (CR2, NEF, ARW, DNG, PEF ...)."""
    tags: dict = {}
    if path.suffix.lower() == ".cr3":
        for b in _cr3_blocks(path):
            for k, v in tiff_tags(b).items():
                tags.setdefault(k, v)
    elif path.suffix.lower() == ".raf":
        tags = tiff_tags(_raf_block(path))
    else:
        with open(path, "rb") as fh:
            head = fh.read(4 << 20)
        tags = tiff_tags(head)
    return _metadata_from_tags(tags)


# --------------------------------------------------------------------------- reader registry
#
# Camera raw files are read here (rawpy + EXIF). Other formats plug in through register_reader:
# astrocore.readers registers FITS and JPEG/TIFF/PNG when a tool opts in with readers.install().
# read_mosaic / read_exif look the file's extension up and fall back to the raw readers.

_READERS: dict[str, dict] = {}


def register_reader(exts, mosaic=None, exif=None, frame: bool = True, frame_type=None) -> None:
    """Read files with these extensions with `mosaic(path) -> (array, meta)` and
    `exif(path) -> dict` (either may be None to keep the raw reader). frame=True also makes the
    file search pick them up as frames; frame=False is for formats a tool finds itself.
    frame_type(path) -> 'light', 'dark', 'flat', 'bias', 'darkflat' or '': what the file says it
    is (a FITS IMAGETYP), used when no folder name says so."""
    for e in exts:
        e = e.lower() if e.startswith(".") else "." + e.lower()
        _READERS[e] = {"mosaic": mosaic, "exif": exif, "frame_type": frame_type}
        if frame:
            FRAME_EXTS.add(e)


_INSTALLERS: list = []


def note_installer(fn) -> None:
    """Remember a reader set-up (a module-level function that takes no arguments, such as
    astrocore.readers.install) so astrocore.workers.pool runs it again in every worker. A worker
    that is spawned (always on Windows) starts with an empty registry: it imports astrocore, not
    the tool that called the set-up."""
    if fn not in _INSTALLERS:
        _INSTALLERS.append(fn)


def installers() -> tuple:
    """The reader set-ups noted with note_installer, in the order they were noted."""
    return tuple(_INSTALLERS)


def registered_reader(path) -> dict:
    return _READERS.get(Path(path).suffix.lower(), {})


def declared_frame_type(path) -> str:
    """The frame type the file itself declares ('' for camera raw files, which don't)."""
    fn = registered_reader(path).get("frame_type")
    try:
        return fn(Path(path)) if fn else ""
    except Exception:  # noqa: BLE001 - an unreadable header declares nothing
        return ""


def read_exif(path: Path, gps: bool = False) -> dict:
    """Exposure, ISO, timestamp, focal length and camera model of any registered format; with
    gps=True also where the camera was ("gps": {"lat", "lon"[, "h"]}) when the file says."""
    fn = registered_reader(path).get("exif")
    return fn(Path(path)) if fn else read_raw_exif(Path(path), gps=gps)


def read_mosaic(path: Path) -> tuple[np.ndarray, dict]:
    """Full-resolution mosaic and layout info of any registered format (see read_raw_mosaic)."""
    fn = registered_reader(path).get("mosaic")
    return fn(Path(path)) if fn else read_raw_mosaic(Path(path))


def read_raw_exif(path: Path, gps: bool = False) -> dict:
    """Exposure, ISO, timestamp, focal length and camera model: exifread (pure Python), and
    astrocore's own small reader for what exifread can't open (Canon CR3) or misses. gps=True:
    the camera's position too (gps_from_tags)."""
    try:
        out = _read_exif_exifread(path, gps=gps)
    except Exception:  # noqa: BLE001 - exifread missing or unable to parse this format
        out = {}
    if not out.get("timestamp") or not out.get("exposure_s") or not out.get("camera"):
        try:
            for k, v in read_exif_fallback(Path(path)).items():
                out.setdefault(k, v)
        except OSError:
            pass
    return out


def _read_exif_exifread(path: Path, gps: bool = False) -> dict:
    import exifread

    with open(path, "rb") as fh:
        tags = exifread.process_file(fh, details=False)

    def get(*names):
        for n in names:
            if n in tags:
                return tags[n]
        return None

    out: dict = {}
    t = get("EXIF ExposureTime")
    if t is not None and t.values:
        out["exposure_s"] = _ratio_to_float(t.values[0])
    iso = get("EXIF ISOSpeedRatings", "EXIF PhotographicSensitivity")
    if iso is not None and iso.values:
        out["iso"] = int(iso.values[0])
    fl = get("EXIF FocalLength")
    if fl is not None and fl.values:
        lm, ls = get("EXIF LensModel"), get("EXIF LensSpecification")
        try:
            spec = [_ratio_to_float(v) for v in ls.values] if ls is not None else None
        except (TypeError, ValueError):
            spec = None
        # no lens recorded (a telescope on a T-ring): the body's FocalLength is a placeholder
        if lens_reported(lm.values if lm is not None else None, spec) is not False:
            out["focal_mm"] = _ratio_to_float(fl.values[0])
    dto = get("EXIF DateTimeOriginal", "Image DateTime")
    if dto is not None:
        try:
            ts = dt.datetime.strptime(str(dto.values).strip(), "%Y:%m:%d %H:%M:%S")
            sub = get("EXIF SubSecTimeOriginal")
            if sub is not None:
                digits = "".join(ch for ch in str(sub.values) if ch.isdigit())
                if digits:
                    ts += dt.timedelta(seconds=float("0." + digits))
            out["timestamp"] = ts.isoformat(timespec="milliseconds")
        except ValueError:
            pass
    model = get("Image Model")
    if model is not None:
        out["camera"] = str(model.values).strip()
    if gps:
        where = gps_from_tags(tags)
        if where:
            out["gps"] = where
    return out


def gps_from_tags(tags: dict, rounded: bool = True) -> dict | None:
    """Where the camera was (a phone, a camera with GPS): {"lat", "lon" (degrees, east positive),
    "h" (m, if recorded)} from exifread's GPS tags, else None. rounded=False: as recorded (cometproc's)."""
    def deg(tag):
        v = tags.get(tag)
        if v is None or not getattr(v, "values", None):
            return None
        try:
            vals = [float(x.num) / float(x.den) if getattr(x, "den", 1) else float("nan") for x in v.values]
        except (AttributeError, TypeError, ValueError):
            return None
        return vals[0] + vals[1] / 60 + vals[2] / 3600 if len(vals) >= 3 else vals[0]
    lat, lon = deg("GPS GPSLatitude"), deg("GPS GPSLongitude")
    if lat is None or lon is None or not (np.isfinite(lat) and np.isfinite(lon)) or (lat == 0 and lon == 0) \
            or abs(lat) > 90 or abs(lon) > 180:
        return None
    if str(tags.get("GPS GPSLatitudeRef", "N")).strip().upper().startswith("S"):
        lat = -lat
    if str(tags.get("GPS GPSLongitudeRef", "E")).strip().upper().startswith("W"):
        lon = -lon
    out = {"lat": round(lat, 6), "lon": round(lon, 6)} if rounded else {"lat": lat, "lon": lon}
    alt = tags.get("GPS GPSAltitude")
    if alt is not None and getattr(alt, "values", None):
        try:
            a = float(alt.values[0].num) / float(alt.values[0].den)
            ref = tags.get("GPS GPSAltitudeRef")
            below = ref is not None and getattr(ref, "values", None) and int(ref.values[0]) == 1
            out["h"] = -a if below else a
            if rounded:
                out["h"] = round(out["h"], 1)
        except (AttributeError, ZeroDivisionError, IndexError, TypeError, ValueError):
            pass
    return out


# --------------------------------------------------------------------------- raw

def _clip_level(img: np.ndarray, black: float, white: float) -> float:
    """libraw's white level can sit above where Canon sensors actually clip.
    If many pixels pile up at the frame maximum, use that as the clip level."""
    peak = float(img.max())
    if peak > black + 0.5 * (white - black) and np.count_nonzero(img >= peak - 1) > 1e-5 * img.size:
        return peak
    return white


def read_raw_mosaic(path: Path) -> tuple[np.ndarray, dict]:
    """Full-resolution Bayer mosaic in raw ADU (float32), plus layout info.

    meta: black (per-channel list), white, clip, cfa (2x2 colour indices of the
    top-left cell, 0=R 1=G 2=B 3=G2), shape.
    """
    import rawpy

    with rawpy.imread(str(path)) as raw:
        img = raw.raw_image_visible.astype(np.float32)
        colors = np.asarray(raw.raw_colors_visible)
        black = [float(b) for b in raw.black_level_per_channel]
        white = float(raw.white_level)
    binned = 1
    if not is_bayer(colors):
        # Fuji X-Trans (6 x 6 pattern) and other non-Bayer layouts: average each block into one
        # Bayer cell, so everything downstream works on an ordinary RGGB mosaic
        img, black, binned = bin_to_bayer(img, colors, black)
        cfa = np.array([[0, 1], [3, 2]], np.int8)
    else:
        cfa = np.asarray(colors[:2, :2], dtype=np.int8)
    meta = {"black": black, "white": white, "cfa": cfa.tolist(), "shape": img.shape,
            "clip": _clip_level(img, float(np.mean(black)), white), "binned": binned}
    return img, meta


def is_bayer(colors: np.ndarray) -> bool:
    """Whether the colour layout repeats every 2 x 2 pixels (an ordinary Bayer sensor)."""
    c = np.asarray(colors)
    if c.ndim != 2 or c.shape[0] < 4 or c.shape[1] < 4:
        return True
    probe = c[:12, :12]
    tile = np.tile(probe[:2, :2], (probe.shape[0] // 2 + 1, probe.shape[1] // 2 + 1))[:probe.shape[0], :probe.shape[1]]
    return bool(np.array_equal(probe, tile))


def bin_to_bayer(img: np.ndarray, colors: np.ndarray, black: list[float]) -> tuple[np.ndarray, list[float], int]:
    """A non-Bayer mosaic (X-Trans) as an RGGB mosaic: each block of b x b sensor pixels (b = 3
    when every 3 x 3 block holds all three colours, as on X-Trans, else 6) becomes one 2 x 2 cell
    holding the block's mean red, green, green, blue. Linear, so dark and flat calibration stay
    exact; the image is 2/b the size (X-Trans: 2/3, like pixels 1.5x as large).
    colors: LibRaw colour index per pixel (0 R, 1 G, 2 B, 3 second G)."""
    c = np.asarray(colors)
    g = (c == 1) | (c == 3)
    masks = [c == 0, g, c == 2]
    b = 3
    period = c[:6, :6]
    for y in range(0, 6, 3):
        for x in range(0, 6, 3):
            blk = period[y:y + 3, x:x + 3]
            if not ((blk == 0).any() and ((blk == 1) | (blk == 3)).any() and (blk == 2).any()):
                b = 6
    h, w = (img.shape[0] // b) * b, (img.shape[1] // b) * b
    planes = []
    for m in masks:
        mm = m[:h, :w].astype(np.float32)
        sm = (img[:h, :w] * mm).reshape(h // b, b, w // b, b).sum(axis=(1, 3))
        n = mm.reshape(h // b, b, w // b, b).sum(axis=(1, 3))
        planes.append(sm / np.maximum(n, 1))
    out = np.empty((2 * (h // b), 2 * (w // b)), np.float32)
    out[0::2, 0::2] = planes[0]
    out[0::2, 1::2] = planes[1]
    out[1::2, 0::2] = planes[1]
    out[1::2, 1::2] = planes[2]
    bl = list(black) + [black[-1]] * (4 - len(black)) if black else [0.0] * 4
    g_black = bl[1] if len(bl) > 1 else bl[0]
    return out, [bl[0], g_black, bl[2], g_black], b


def superpixel(mosaic: np.ndarray, cfa) -> np.ndarray:
    """Half-resolution RGB from each 2x2 cell (R, mean of greens, B)."""
    h, w = (mosaic.shape[0] // 2) * 2, (mosaic.shape[1] // 2) * 2
    planes: dict[int, list] = {}
    for dy in (0, 1):
        for dx in (0, 1):
            planes.setdefault(int(cfa[dy][dx]), []).append(mosaic[dy:h:2, dx:w:2])
    g = (planes[1][0] + planes[3][0]) / 2 if 3 in planes else planes[1][0]
    return np.stack([planes[0][0], g, planes[2][0]], axis=-1).astype(np.float32)


def cell_max(mosaic: np.ndarray) -> np.ndarray:
    """Highest of the four Bayer pixels in each 2x2 cell (for saturation tests at half resolution)."""
    h, w = (mosaic.shape[0] // 2) * 2, (mosaic.shape[1] // 2) * 2
    m = mosaic[:h, :w]
    return np.maximum(np.maximum(m[0::2, 0::2], m[0::2, 1::2]), np.maximum(m[1::2, 0::2], m[1::2, 1::2]))


def block_mean(x: np.ndarray, f: int) -> np.ndarray:
    if f <= 1:
        return x
    h, w = (x.shape[0] // f) * f, (x.shape[1] // f) * f
    shp = (h // f, f, w // f, f) + x.shape[2:]
    return x[:h, :w].reshape(shp).mean(axis=(1, 3))


# --------------------------------------------------------------------------- analysis

def analyze(mosaic: np.ndarray, meta: dict, star_sigma: float = 5.0, sat_level: float = 0.85) -> tuple[dict, np.ndarray]:
    """Measure one raw frame (uncalibrated). Returns (metrics, small RGB image 0..1 of full scale)."""
    black = float(np.mean(meta["black"]))
    rng = max(meta["clip"] - black, 1.0)
    rgb = (superpixel(mosaic, meta["cfa"]) - black) / rng
    lum = rgb.mean(axis=2)
    level = (cell_max(mosaic) - black) / rng
    st = _stars.detect(lum, sigma=star_sigma, max_stars=400, saturation=sat_level, raw_level=level)
    shape = _stars.shape_stats(st)
    sample = lum[::4, ::4]
    from scipy import ndimage
    m = {
        "sky": float(np.median(sample)),
        "noise": float(st["noise"]),
        # bright structure (nebula, stars) above the sky, with single hot pixels filtered out
        "p99_9": float(np.percentile(ndimage.median_filter(lum[::2, ::2], size=3), 99.9)),
        "sat_frac": float(np.mean(level[::2, ::2] >= 0.98)),
        "stars": int(st["count"]),
        # measured at half resolution; reported in full-resolution pixels
        "fwhm_px": 2.0 * shape["fwhm"] if math.isfinite(shape["fwhm"]) else float("nan"),
        "elong": shape["elong"],
    }
    m["lit"] = illumination_adu(lum) * rng
    f = max(1, int(round(rgb.shape[1] / THUMB_WIDTH)))
    return m, block_mean(rgb, f)


def illumination_adu(lum: np.ndarray) -> float:
    """Centre minus corners (trimmed means), in the units of lum.

    Light through the optics is vignetted: brighter in the middle than in the corners.
    A true dark frame has no such shape (amplifier glow even makes edges brighter), so a
    clearly positive value marks a 'dark' that caught light (cover leak, cloud, twilight)."""
    h, w = lum.shape

    def tmean(a):
        v = a.ravel()
        lo, hi = np.percentile(v, [5, 95])
        v = v[(v >= lo) & (v <= hi)]
        return float(v.mean()) if v.size else float("nan")
    c = tmean(lum[int(0.35 * h):int(0.65 * h), int(0.35 * w):int(0.65 * w)])
    b = max(4, int(0.08 * min(h, w)))
    corners = [lum[:b, :b], lum[:b, -b:], lum[-b:, :b], lum[-b:, -b:]]
    return c - float(np.mean([tmean(x) for x in corners]))


def make_thumb(small: np.ndarray, kind: str = "light") -> np.ndarray:
    """8-bit RGB thumbnail. Lights: background-neutralised asinh stretch; others: linear."""
    from PIL import Image

    x = small.astype(np.float32)
    if kind == "light":
        bg = np.median(x.reshape(-1, 3), axis=0)
        x = x - bg
        spread = float(np.percentile(x.mean(axis=2), 99.7)) or 1e-6
        k = 20.0
        y = np.arcsinh(k * np.clip(x / max(spread, 1e-6), 0, None)) / np.arcsinh(k)
    else:
        hi = float(np.percentile(x, 99.5)) or 1e-6
        lo = float(np.percentile(x, 0.5))
        y = (x - lo) / max(hi - lo, 1e-6)
    im = Image.fromarray((np.clip(y, 0, 1) * 255).astype(np.uint8))
    th = max(1, round(im.height * THUMB_WIDTH / im.width))
    return np.asarray(im.resize((THUMB_WIDTH, th), Image.LANCZOS))


# --------------------------------------------------------------------------- worker

def process_file(path_str: str, jpeg_pair: str = "", star_sigma: float = 5.0, sat_level: float = 0.85,
                 split_hour: int = 12, telescope_label: str = "telescope",
                 thumb: bool = True) -> tuple[dict, np.ndarray | None]:
    """Top-level worker (must be picklable for multiprocessing)."""
    fr = Frame(path=path_str, jpeg_pair=jpeg_pair)
    small = None
    try:
        for k, v in read_exif(Path(path_str)).items():
            setattr(fr, k, v)
    except Exception as e:  # noqa: BLE001 - keep going, record why
        fr.add_note(f"EXIF read failed: {e}")
    fr.night = night_of(fr.timestamp, split_hour)
    fr.optics = optics_label(fr.focal_mm, telescope_label)
    try:
        mosaic, meta = read_mosaic(Path(path_str))
        fr.height, fr.width = mosaic.shape
        fr.black, fr.clip = float(np.mean(meta["black"])), float(meta["clip"])
        metrics, small = analyze(mosaic, meta, star_sigma, sat_level)
        for k, v in metrics.items():
            setattr(fr, k, v)
    except Exception as e:  # noqa: BLE001
        fr.auto_class = fr.cls = "error"
        fr.add_note(f"raw read failed: {e}")
    return fr.__dict__.copy(), small


# --------------------------------------------------------------------------- test hook

def _install_test_readers() -> None:
    """For the test suite only: ASTROCORE_TEST_READERS=<path to a .py file> swaps the raw and
    EXIF readers for that file's install(frames) - in every worker process too, whichever way
    the operating system starts them (Windows starts each worker fresh)."""
    import os
    src = os.environ.get("ASTROCORE_TEST_READERS")
    if not src:
        return
    import importlib.util
    import sys
    name = "_astrocore_test_readers"
    mod = sys.modules.get(name)
    if mod is None:
        spec = importlib.util.spec_from_file_location(name, src)
        mod = importlib.util.module_from_spec(spec)
        sys.modules[name] = mod
        spec.loader.exec_module(mod)
    mod.install(sys.modules[__name__])


_install_test_readers()
