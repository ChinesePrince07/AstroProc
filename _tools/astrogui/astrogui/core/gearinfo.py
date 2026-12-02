"""The gear a run used, for the Results tab: read from the tools' own records.

Every processing tool writes what its gear check found:

* cometproc, eclipseproc, deepskyproc: `gear.json` in the night's or session's folder
  (deepskyproc: one entry per light group under "groups");
* planetproc, solarproc, lunarproc: the same record as "gear" in each capture's `session.json` and
  `report.json`.

`find(folder, root)` looks in the folder and the folders above it (up to the `_processed` root),
so a run's subfolders (`finished\\`, `stacks\\`) show their run's gear too. `summary(record)`
turns any of these shapes into a few plain lines. Qt-free; never raises on odd files.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from .helpers import finite_float

GEAR_JSON = "gear.json"
MAX_UP = 4                                 # folders above the one shown that are searched
FOCAL_CSVS = ("focal_lengths.csv", "stacks/focal_lengths.csv")


@dataclass
class GearLine:
    text: str
    kind: str = "info"                     # info | warning | ok


@dataclass
class GearInfo:
    source: Path                           # the file the record came from
    lines: list[GearLine] = field(default_factory=list)
    focal_csv: Path | None = None          # per-frame focal lengths (deepskyproc), if any

    @property
    def warnings(self) -> int:
        return sum(1 for ln in self.lines if ln.kind == "warning")


def _read(path: Path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError, UnicodeDecodeError):
        return None


def _record_in(folder: Path) -> tuple[dict, Path] | None:
    p = folder / GEAR_JSON
    if p.is_file():
        d = _read(p)
        if isinstance(d, dict):
            return d, p
    for name in ("session.json", "report.json"):
        p = folder / name
        if p.is_file():
            d = _read(p)
            if isinstance(d, dict) and isinstance(d.get("gear"), dict):
                return d["gear"], p
    return None


def _within(folder: Path, root: Path | None) -> bool:
    if root is None:
        return True
    try:
        folder.resolve().relative_to(root.resolve())
        return True
    except (ValueError, OSError):
        return False


def find(folder: Path, root: Path | None = None) -> GearInfo | None:
    """The gear record for this folder or the nearest folder above it (not above root)."""
    cur = Path(folder)
    for _ in range(MAX_UP + 1):
        if not _within(cur, root):
            break
        if root is not None and cur.resolve() == Path(root).resolve():
            break                          # the _processed folder itself holds no run
        hit = _record_in(cur)
        if hit:
            rec, src = hit
            info = GearInfo(source=src, lines=summary(rec))
            for c in FOCAL_CSVS:
                if (src.parent / c).is_file():
                    info.focal_csv = src.parent / c
                    break
            return info
        if cur.parent == cur:
            break
        cur = cur.parent
    return None


# --------------------------------------------------------------------------- formatting
def _mm(v) -> str:
    f = finite_float(v)
    return f"{f:.0f} mm" if f else ""


def _scale(v) -> str:
    f = finite_float(v)
    return f'{f:.3f}"/px' if f else ""


FIX_FOR_GOOD = "to make it permanent, assign the folder a setup or lock a setup to the camera in the Gear tab"


def _scale_pick_lines(e: dict, prefix: str = "") -> list[GearLine]:
    """A setup the measured image scale chose among the camera's setups, or couldn't."""
    sp = e.get("scale_pick")
    if not isinstance(sp, dict):
        return []
    if sp.get("chosen") and sp.get("first_listed"):              # the scale wasn't measured
        why = str(sp.get("why") or "the image scale couldn't be measured")
        return [GearLine(prefix + f"'{sp['chosen']}' taken, the first setup listed: {why}; {FIX_FOR_GOOD}", "warning")]
    if sp.get("chosen"):
        text = f"chosen by the measured image scale {_scale(sp.get('measured_scale_arcsec_px'))}".rstrip()
        if sp.get("runner_up"):
            text += f" (runner-up '{sp['runner_up']}'" + (", which fits about equally)" if sp.get("tied") else ")")
        if sp.get("tied"):
            return [GearLine(prefix + text + f"; the nearest was taken on a tie; {FIX_FOR_GOOD}", "warning")]
        return [GearLine(prefix + text + f"; {FIX_FOR_GOOD}")]
    names = ", ".join(f"'{c.get('setup')}'" + (f" {_scale(c.get('expected_scale_arcsec_px'))}"
                                              if _scale(c.get("expected_scale_arcsec_px")) else "")
                      for c in sp.get("candidates") or [] if isinstance(c, dict))
    why = sp.get("why") or "it couldn't choose"
    return [GearLine(prefix + f"the image scale couldn't choose the setup ({why}) among {names}; {FIX_FOR_GOOD}",
                     "warning")]


def _setup_line(e: dict, prefix: str = "") -> GearLine:
    setup = e.get("setup")
    bits = []
    how = e.get("how")
    if setup:
        bits.append(f"setup '{setup}'" + (f" ({how})" if how else ""))
    elif e.get("candidates"):
        bits.append("setup to be chosen by the image scale among "
                    + ", ".join(f"'{c.get('setup')}'" for c in e["candidates"] if isinstance(c, dict)))
    else:
        bits.append("no gear setup" + (f" ({how})" if how else "")
                    + ": pixel size from the built-in camera list, focal length from EXIF")
    optics = ", ".join(x for x in (_mm(e.get("focal_mm")), _scale(e.get("expected_scale_arcsec_px"))) if x)
    if optics:
        bits.append(f"- {optics}")
    return GearLine(prefix + " ".join(bits))


def _measured_lines(e: dict, prefix: str = "") -> list[GearLine]:
    """Measured image scale and the focal length it implies (one per measurement)."""
    out: list[GearLine] = []
    meas = e.get("measured")
    items: list[dict] = []
    if isinstance(meas, list):                              # eclipseproc: one per body measured
        items = [m for m in meas if isinstance(m, dict)]
    elif finite_float(e.get("measured_scale_arcsec_px")):   # cometproc, deepskyproc, planetproc
        src = e.get("measured_from")
        if not src and isinstance(meas, dict):
            src = meas.get("used")
        items = [{"from": src, "measured_scale_arcsec_px": e.get("measured_scale_arcsec_px"),
                  "implied_focal_mm": e.get("implied_focal_mm"), "scale_off": e.get("scale_off")}]
    exp = finite_float(e.get("expected_scale_arcsec_px"))
    for m in items:
        ms = finite_float(m.get("measured_scale_arcsec_px"))
        if not ms:
            continue
        text = f"measured {_scale(ms)}"
        if m.get("from"):
            text += f" from {m['from']}"
        f = finite_float(m.get("implied_focal_mm"))
        if f:
            text += f": about {f:.0f} mm"
        off = finite_float(m.get("scale_off"))
        if off is None and exp:
            off = ms / exp - 1
        kind = "info"
        if off is not None:
            text += f" ({abs(off) * 100:.0f}% {'coarser' if off > 0 else 'finer'} than the setup)"
            kind = "warning" if abs(off) > 0.10 else "ok"
        out.append(GearLine(prefix + text, kind))
    return out


def _frame_focal_lines(ff, prefix: str = "") -> list[GearLine]:
    """The per-frame focal lengths' summary (focal_lengths.csv): one record, or one per group."""
    if not isinstance(ff, dict) or not ff:
        return []
    if "frames" not in ff:                                  # eclipseproc: {group: summary}
        many = len(ff) > 1
        out: list[GearLine] = []
        for name, sub in ff.items():
            out += _frame_focal_lines(sub, prefix + (f"{name}: " if many else ""))
        return out
    pct = ff.get("focal_min_mm") is None and ff.get("focal_p5_mm") is not None   # eclipseproc: 5-95 %
    lo = finite_float(ff.get("focal_p5_mm" if pct else "focal_min_mm"))
    hi = finite_float(ff.get("focal_p95_mm" if pct else "focal_max_mm"))
    med = finite_float(ff.get("focal_median_mm"))
    n, of = ff.get("frames"), ff.get("of_frames")
    bits = []
    if med:
        bits.append(f"median {med:.0f} mm")
    drift = finite_float(ff.get("drift_pct"))
    if drift is not None and drift >= 0.5:
        bits.append(f"drifting {drift:.1f}% over the night")
    if n:
        bits.append(f"{n} of {of} frames" if of and of != n else f"{n} frames")
    if lo and hi and round(lo) != round(hi):
        text = f"per frame: {lo:.0f}-{hi:.0f} mm"
        if pct:
            bits.insert(0, "5-95% of frames")
    elif lo and hi and not med:
        text = f"per frame: {lo:.0f} mm"
    elif med:
        text = f"per frame: {med:.0f} mm"
        bits = bits[1:]
    else:
        sp = finite_float(ff.get("spread_pct"))
        if sp is None:
            return []
        text = f"per frame: image scale within {sp:.2f}%"
    if bits:
        text += " (" + ", ".join(bits) + ")"
    return [GearLine(prefix + text)]


def summary(rec: dict) -> list[GearLine]:
    """A few plain lines about a gear record of any tool."""
    if not isinstance(rec, dict):
        return []
    lines: list[GearLine] = []
    groups = rec.get("groups")
    if isinstance(groups, dict) and groups:                 # deepskyproc: per light group
        for name, e in groups.items():
            if not isinstance(e, dict):
                continue
            pre = f"{name}: " if len(groups) > 1 else ""
            lines.append(_setup_line(e, pre))
            lines += _scale_pick_lines(e, pre)
            lines += _measured_lines(e, pre)
            lines += _frame_focal_lines(e.get("frame_focal"), pre)
    else:
        lines.append(_setup_line(rec))
        lines += _scale_pick_lines(rec)
        lines += _measured_lines(rec)
        lines += _frame_focal_lines(rec.get("frame_focal"))
    if rec.get("note"):
        lines.append(GearLine(str(rec["note"])))
    mism = [str(m) for m in (rec.get("mismatches") or []) if m]
    if not mism and isinstance(groups, dict):
        # deepskyproc keeps every group's mismatches at the top too; use the groups' only without them
        for e in groups.values():
            if isinstance(e, dict):
                mism += [str(m) for m in (e.get("mismatches") or []) if m and str(m) not in mism]
    # deepskyproc lists a group's mismatch both with and without "<group>: " in front: keep one
    names = list(groups) if isinstance(groups, dict) else []
    prefixed = {m.split(": ", 1)[1] for m in mism if any(m.startswith(f"{n}: ") for n in names)}
    if len(names) <= 1:
        mism = [m for m in mism if not any(m.startswith(f"{n}: ") for n in names) or m.split(": ", 1)[1] not in mism]
    else:
        mism = [m for m in mism if m not in prefixed]
    for m in mism:
        lines.append(GearLine(m, "warning"))
    if mism:
        lines.append(GearLine("confirmed: the run carried on with this setup (--gear-confirmed)"
                              if rec.get("confirmed") else
                              "not confirmed: the run paused here for you to check the gear", "ok"
                              if rec.get("confirmed") else "warning"))
    return lines
