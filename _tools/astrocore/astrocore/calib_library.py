"""Calibration frames: the shared library and per-night sets, and matching them to lights.

The library is any folder named in general.calibration_dirs (default
"Cameras") inside the photo library, laid out like

    Cameras\\<camera>\\Bias|Darks|Flats|Dark Flats\\<description>\\[<sub>]\\*.CR2

The kind comes from the folder names. ISO, exposure, date and camera come
from each file's EXIF, so folder descriptions don't have to be exact. Words in
the description are kept as tags (focal length "200mm"/"1250mm", "FocRed",
"Lpro", temperature "13C", dates) and shown in the plan; flats are matched to
lights by optics (EXIF focal length: a lens reports it, a telescope doesn't)
and then ranked by how well they explain the lights' vignetting.
"""
from __future__ import annotations

import datetime as dt
import math
import os
import re
import statistics
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import frames as _frames

CAL_KINDS = ("bias", "dark", "flat", "darkflat")
MIN_SET_FRAMES = 3          # smaller calibration sets are used only when nothing else fits


def kind_from_text(text: str) -> str:
    """Calibration kind named in a path ('' if none)."""
    t = text.lower().replace("_", " ").replace("-", " ")
    if re.search(r"dark\s*flat|flat\s*dark", t):
        return "darkflat"
    if "bias" in t or "offset" in t:
        return "bias"
    if "dark" in t:
        return "dark"
    if "flat" in t:
        return "flat"
    return ""


def tags_from_text(text: str) -> dict:
    """Descriptive tags from folder names: focal length, reducer, filter, temperature, date."""
    t = text.replace("\\", "/")
    tags: dict = {}
    m = re.search(r"(\d{2,4})\s*mm", t, re.I)
    if m:
        tags["focal_mm"] = int(m[1])
    if re.search(r"foc\s*red|reducer|\bfr\b|\b0\.\d+x\b", t, re.I):
        tags["reducer"] = True
    m = re.search(r"\b(l[\s-]?pro|uhc|cls|l[\s-]?enhance|l[\s-]?extreme|h[\s-]?alpha|oiii|ir[\s-]?cut|lpr)\b", t, re.I)
    if m:
        tags["filter"] = m[1]
    m = re.search(r"(?:^|[_\s/-])(-?\d{1,2})\s*C(?:$|[_\s/-])", t)
    if m:
        tags["temp_c"] = int(m[1])
    m = re.search(r"(20\d\d)-(\d\d)-(\d\d)", t)
    if m:
        tags["date"] = f"{m[1]}-{m[2]}-{m[3]}"
    else:
        m = re.search(r"(?:^|[/_\s-])(\d\d)(\d\d)(\d\d)(?:$|[/_\s-])", t)      # yymmdd
        if m and 1 <= int(m[2]) <= 12 and 1 <= int(m[3]) <= 31:
            tags["date"] = f"20{m[1]}-{m[2]}-{m[3]}"
    return tags


def exposure_slug(t: float) -> str:
    if t is None or not math.isfinite(t) or t <= 0:
        return "unknown"
    if t < 0.25:
        return f"1-{round(1 / t)}s"
    return f"{t:g}s".replace(".", "p")


def fmt_exposure(t: float) -> str:
    if t is None or not math.isfinite(t) or t <= 0:
        return "?"
    if t < 0.25:
        return f"1/{round(1 / t)}"
    return f"{t:g}s"


@dataclass
class CalSet:
    id: str
    kind: str                       # bias | dark | flat | darkflat
    camera: str
    iso: int
    exposure_s: float
    files: list[str] = field(default_factory=list)
    date: str = ""                  # median capture date (YYYY-MM-DD)
    first: str = ""
    last: str = ""
    optics: str = ""                # from EXIF focal length (flats)
    tags: dict = field(default_factory=dict)
    source: str = "library"         # library | session
    folder: str = ""

    def as_dict(self) -> dict:
        return asdict(self)

    @property
    def label(self) -> str:
        return f"{self.kind} ISO{self.iso} {fmt_exposure(self.exposure_s)} ({len(self.files)} frames, {self.date or 'undated'})"


def _median_time(ts: list[str]) -> tuple[str, str, str]:
    times = sorted(t for t in ts if t)
    if not times:
        return "", "", ""
    return times[len(times) // 2][:10], times[0], times[-1]


def cluster_exposures(values: list[float], tol: float = 0.05) -> dict[float, int]:
    """Cluster index per exposure: sorted, a new cluster starts more than tol above the
    cluster's first value (no rounding boundaries that split equal settings)."""
    out: dict[float, int] = {}
    k, first = -1, None
    for v in sorted(set(x for x in values if x is not None and math.isfinite(x) and x > 0)):
        if first is None or v > first * (1 + tol):
            k, first = k + 1, v
        out[v] = k
    return out


def _exp_bucket(t: float, clusters: dict[float, int]) -> int:
    if t is None or not math.isfinite(t) or t <= 0:
        return -1
    return clusters.get(t, -1)


def scan_library(library: Path, gen: dict, cache, progress=None) -> tuple[list[CalSet], list[str]]:
    """All calibration sets in the library's calibration folders. Returns (sets, warnings)."""
    sets: list[CalSet] = []
    warnings: list[str] = []
    folders: dict[Path, list[Path]] = defaultdict(list)
    bases = list(gen["calibration_dirs"])
    if gen.get("calibration_auto_dirs", True) and library.is_dir():
        from .sessions import is_calibration_name, is_target_name
        for d in sorted(os.listdir(library)):
            if (not d.startswith(("_", ".")) and (library / d).is_dir() and is_calibration_name(d)
                    and not is_target_name(d, gen) and d.lower() not in {b.lower() for b in bases}):
                bases.append(d)
    for name in bases:
        base = library / name
        if not base.is_dir():
            continue
        for dirpath, dirs, files in os.walk(base):
            dirs[:] = sorted(d for d in dirs if not d.startswith(("_", ".")))
            for f in files:
                if Path(f).suffix.lower() in _frames.FRAME_EXTS:
                    folders[Path(dirpath)].append(Path(dirpath) / f)
    all_files = [p for fs in folders.values() for p in fs]
    exif = cache.get_many(all_files, progress) if all_files else {}
    for folder, files in sorted(folders.items()):
        rel = folder.relative_to(library).as_posix()
        kind = kind_from_text(rel)
        if not kind:
            declared = {_frames.declared_frame_type(p) for p in files[:5]} - {""}
            kind = declared.pop() if len(declared) == 1 and next(iter(declared)) in CAL_KINDS else ""
        if not kind:
            kind = kind_from_pixels(files, exif)
            if not kind:
                warnings.append(f"calibration folder without bias/dark/flat in its path, and its frames "
                                f"don't look like either, skipped: {rel}")
                continue
            warnings.append(f"calibration folder without bias/dark/flat in its path: taken as {kind} "
                            f"from its frames: {rel}")
        tags = tags_from_text(rel)
        groups: dict[tuple, list[Path]] = defaultdict(list)
        clusters = cluster_exposures([exif.get(str(p), {}).get("exposure_s") for p in files])
        for p in sorted(files):
            ex = exif.get(str(p), {})
            if "error" in ex:
                continue
            groups[(ex.get("camera", ""), int(ex.get("iso", 0) or 0),
                    _exp_bucket(ex.get("exposure_s", float("nan")), clusters))].append(p)
        multi = len(groups) > 1
        for (camera, iso, _), ps in sorted(groups.items(), key=lambda kv: (kv[0][0], kv[0][1], kv[0][2])):
            exps = [exif[str(p)].get("exposure_s", float("nan")) for p in ps]
            exps = [e for e in exps if e is not None and math.isfinite(e)]
            exp = statistics.median(exps) if exps else float("nan")
            date, first, last = _median_time([exif[str(p)].get("timestamp", "") for p in ps])
            focal = statistics.median([exif[str(p)].get("focal_mm", 0.0) or 0.0 for p in ps])
            sid = rel + (f"#ISO{iso}_{exposure_slug(exp)}" if multi else "")
            sets.append(CalSet(id=sid, kind=kind, camera=camera or _camera_from_path(rel), iso=iso,
                               exposure_s=exp, files=[str(p) for p in ps], date=date or tags.get("date", ""),
                               first=first, last=last, optics=_frames.optics_label(focal, gen["telescope_label"]),
                               tags=tags, source="library", folder=str(folder)))
    return sets, warnings


def kind_from_pixels(files: list[Path], exif: dict, bias_max_exposure: float = 0.001,
                     flat_level: float = 0.05) -> str:
    """Bias, dark or flat for a folder whose name doesn't say: from the exposure and how much
    light the first readable frame caught ('' if it can't tell)."""
    for p in files[:3]:
        ex = exif.get(str(p), {})
        if "error" in ex:
            continue
        try:
            img, meta = _frames.read_mosaic(Path(p))
        except Exception:  # noqa: BLE001
            continue
        black = float(sum(meta["black"]) / len(meta["black"]))
        level = (float(_median_sample(img)) - black) / max(meta["clip"] - black, 1.0)
        if level >= flat_level:
            return "flat"
        exp = ex.get("exposure_s")
        if exp is not None and math.isfinite(exp) and exp <= bias_max_exposure:
            return "bias"
        return "dark"
    return ""


def _median_sample(img) -> float:
    import numpy as np
    return float(np.median(img[::7, ::7]))


def _camera_from_path(rel: str) -> str:
    parts = rel.split("/")
    return parts[1] if len(parts) > 2 else ""


def session_sets(frames: list, night: str) -> list[CalSet]:
    """Calibration sets from frames classified bias/dark/flat in one night's own folder."""
    groups: dict[tuple, list] = defaultdict(list)
    clusters = cluster_exposures([f.exposure_s for f in frames if f.cls in ("bias", "dark", "flat", "darkflat")])
    for f in frames:
        if f.cls in ("bias", "dark", "flat", "darkflat"):
            groups[(f.cls, f.camera, f.iso, _exp_bucket(f.exposure_s, clusters))].append(f)
    out = []
    for (kind, camera, iso, _), fs in sorted(groups.items(), key=lambda kv: str(kv[0])):
        exp = statistics.median(f.exposure_s for f in fs)
        date, first, last = _median_time([f.timestamp for f in fs])
        folders = sorted({str(Path(f.path).parent) for f in fs})
        out.append(CalSet(id=f"night {night}/{kind}_ISO{iso}_{exposure_slug(exp)}", kind=kind, camera=camera,
                          iso=iso, exposure_s=exp, files=sorted(f.path for f in fs), date=date or night,
                          first=first, last=last, optics=fs[0].optics,
                          tags=tags_from_text(" ".join(folders)), source="session", folder=folders[0]))
    return out


# --------------------------------------------------------------------------- matching

def _days(a: str, b: str) -> float:
    try:
        return abs((dt.date.fromisoformat(a[:10]) - dt.date.fromisoformat(b[:10])).days)
    except (TypeError, ValueError):
        return 9999.0


def _same_camera(a: str, b: str) -> bool:
    return not a or not b or a.strip().lower() == b.strip().lower()


def candidates(sets: list[CalSet], role: str, camera: str, iso: int, exposure_s: float, night: str,
               optics: str = "", tol: float = 0.15) -> list[CalSet]:
    """Calibration sets usable for one role, best first (same night, then nearest date).

    role: bias (same ISO) | dark (same ISO and exposure) | flat (same optics) |
    flat_dark (dark or dark flat with the flat's ISO and exposure).
    """
    out = []
    for s in sets:
        if not _same_camera(s.camera, camera):
            continue
        if role == "bias":
            ok = s.kind == "bias" and s.iso == iso
        elif role in ("dark", "flat_dark"):
            kinds = ("dark",) if role == "dark" else ("darkflat", "dark")
            ok = (s.kind in kinds and s.iso == iso and math.isfinite(s.exposure_s)
                  and abs(s.exposure_s - exposure_s) <= tol * exposure_s)
        elif role == "flat":
            ok = s.kind == "flat" and (not optics or s.optics == optics)
        else:
            raise ValueError(role)
        if ok:
            out.append(s)

    def key(s: CalSet):
        exp_diff = 0.0
        if role in ("dark", "flat_dark") and math.isfinite(s.exposure_s) and exposure_s > 0:
            exp_diff = abs(math.log(max(s.exposure_s, 1e-6) / exposure_s))
        # a set of only one or two frames makes a noisy master: last resort
        return (len(s.files) < MIN_SET_FRAMES, s.source != "session", _days(s.date, night), exp_diff, -len(s.files))

    return sorted(out, key=key)


def nearest_dark_for_scaling(sets: list[CalSet], camera: str, iso: int, exposure_s: float, night: str,
                             min_frames: int = MIN_SET_FRAMES) -> CalSet | None:
    darks = [s for s in sets if s.kind == "dark" and s.iso == iso and _same_camera(s.camera, camera)
             and math.isfinite(s.exposure_s) and s.exposure_s >= 1.0]
    if not darks:
        return None
    return min(darks, key=lambda s: (len(s.files) < max(min_frames, MIN_SET_FRAMES), s.source != "session",
                                     abs(math.log(s.exposure_s / exposure_s)), _days(s.date, night)))
