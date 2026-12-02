"""The gear behind a night's frames, from the shared gear file (AstroProc's Gear tab), checked
against the frames.

The gear file is the only source of pixel size, focal length and mirroring. The run names a
setup (--gear-setup NAME) or leaves it to the file (auto: a folder assigned in the Gear tab, a
lens setup for the EXIF focal length, or the camera's locked setup; a camera with two or more
telescope setups and none locked leaves the choice to the image scale measured in locate).

Checks; any that fails pauses the run for you to confirm (--gear-confirmed carries on):

* after the inventory, against the light frames' EXIF: a different camera model; a lens focal
  length that isn't the setup's (5 %, or outside a zoom's range); a lens focal length on a
  telescope setup, or none on a lens setup; frames no setup matches (auto);
* after locate, against what was measured: the image scale from the plate solve (or from the
  comet's motion against the stars and JPL Horizons) more than 10 % from the setup's, which
  usually means a reducer or Barlow missing from the setup. The effective focal length the
  measurement implies is given. When the setup is the scale's to choose, the nearest of the
  camera's telescope setups (within 35 %) is used; two that fit about equally take the
  nearest too, no measurement takes the first setup listed in the Gear tab,
  and none that fits pauses the run and lists them.
* each light frame's own focal length (from how much its stars had to be scaled to line up with
  the reference frame's, measured in locate), in focal_lengths.csv beside track.csv; a change of
  more than 1 % within the night is noted (not a pause).

The result is written to gear.json in the night's folder; locate reads it.
"""
from __future__ import annotations

import csv
import math
from pathlib import Path

from astrocore import gearframes as GF   # the steps shared with deepskyproc and eclipseproc

GEAR_JSON, SCALE_TOLERANCE, AUTO = GF.GEAR_JSON, GF.SCALE_TOLERANCE, GF.AUTO


def _lights(out: Path) -> list[dict]:
    p = out / "manifest.csv"
    if not p.exists():
        return []
    with open(p, newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    lights = [r for r in rows if (r.get("cls") or "") == "light"]
    return lights or rows


_focal = GF.focal


_n = GF.n


def prepare(out: Path, target_folder, choice: str | None, confirmed: bool, rep=None) -> dict:
    """Work out (and record in gear.json) the night's gear and what disagrees with the frames."""
    return GF.prepare(out, _lights(out), target_folder, choice, confirmed, rep, whole="night",
                      no_setups_note="no gear setups yet (AstroProc's Gear tab): pixel size from the built-in camera "
                                     "list, focal length from EXIF, or measured from the comet's motion")


def _disagreements(G, s, cam: str, f: float | None, k: int) -> list[str]:
    return GF.disagreements(s, cam, f, k)


def scale_check(info: dict, measured: float | None, how: str) -> str | None:
    """The measured image scale against the setup's; a message when they disagree by > 10 %."""
    return GF.scale_check(info, measured, how, record_without_expected=False)


FOCAL_DRIFT_TOLERANCE, FOCAL_CSV = GF.FOCAL_DRIFT_TOLERANCE, GF.FOCAL_CSV


def frame_focal(out: Path, info: dict, frames: list[dict], rep=None) -> list[str]:
    """Each frame's focal length, from its scale against the reference frame (locate.json's
    frame_list, "scale_to_reference"; frames placed from the comet's path or the sky have none).
    The reference's focal length is the measured one (implied_focal_mm: from the plate solve, or
    the comet's motion and Horizons) when there is one, else the gear setup's. Written to
    focal_lengths.csv (frame, time, scale to the reference, focal length, stars matched, alignment) and a summary
    in gear.json ("frame_focal"); a change of more than 1 % over the night (refocused, spacing
    slipped, a zoom lens knocked; from the 5th to the 95th percentile, so not one odd frame) is
    reported in "notes". Returns those messages, as deepskyproc does for its stacks."""
    import numpy as np
    meas = [f for f in frames if isinstance(f.get("scale_to_reference"), (int, float))
            and math.isfinite(f["scale_to_reference"]) and f["scale_to_reference"] > 0]
    if len(meas) < 2:
        info.pop("frame_focal", None)
        return []
    ref_f, how = info.get("implied_focal_mm"), info.get("measured_from") or "the measurement"
    if not ref_f:
        ref_f, how = info.get("focal_mm"), "the gear setup"
    ref_f = float(ref_f) if ref_f else None
    sc = np.array([float(f["scale_to_reference"]) for f in meas])
    foc = ref_f / sc if ref_f else None
    rows = [{"frame": Path(f.get("path") or "").name, "time": f.get("timestamp") or "",
             "scale_to_reference": f"{sc[i]:.6f}", "focal_mm": f"{foc[i]:.2f}" if foc is not None else "",
             "stars_matched": f.get("scale_stars") or "", "alignment": f.get("method") or ""}
            for i, f in enumerate(meas)]
    with open(Path(out) / FOCAL_CSV, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["frame", "time", "scale_to_reference", "focal_mm", "stars_matched",
                                           "alignment"])
        w.writeheader()
        w.writerows(sorted(rows, key=lambda r: (not r["time"], r["time"], r["frame"])))
    _p5, _p95, drift = GF.drift(1 / sc)
    summ = {"frames": len(meas), "of_frames": len(frames), "reference_focal_mm": round(ref_f, 1) if ref_f else None,
            "reference_from": how if ref_f else None, "scale_min": round(float(sc.min()), 5),
            "scale_max": round(float(sc.max()), 5), "spread_pct": round(float(sc.max() / sc.min() - 1) * 100, 2),
            "drift_pct": round(drift * 100, 2)}
    if foc is not None:
        summ.update({"focal_min_mm": round(float(foc.min()), 1), "focal_max_mm": round(float(foc.max()), 1),
                     "focal_median_mm": round(float(np.median(foc)), 1)})
    info["frame_focal"] = summ
    msgs = []
    if drift > FOCAL_DRIFT_TOLERANCE:
        what = (f"{summ['focal_min_mm']:.0f}-{summ['focal_max_mm']:.0f} mm" if foc is not None
                else f"scale {sc.min():.4f}-{sc.max():.4f}")
        msg = (f"the focal length changed by {drift * 100:.1f}% over the night ({what}): refocused, spacing "
               "slipped, or a zoom lens moved? The frames are still lined up, but stars at the edges of the "
               "star stack may be softer")
        msgs.append(msg)
        notes = info.setdefault("notes", [])
        if msg not in notes:
            notes.append(msg)
    if rep:
        rep.info("per-frame focal length: " + (
            f"{summ['focal_min_mm']:.1f}-{summ['focal_max_mm']:.1f} mm (median {summ['focal_median_mm']:.1f}, "
            f"{len(meas)} of {len(frames)} frames; reference from {how})" if foc is not None
            else f"scale spread {summ['spread_pct']:.2f}% ({len(meas)} of {len(frames)} frames)"))
    return msgs


def write(out: Path, info: dict) -> None:
    GF.write(out, info)


def read(out: Path) -> dict:
    return GF.read(out)


def _summary_more(info: dict) -> list[str]:
    bits = []
    if info.get("field_deg"):
        bits.append(f"field {info['field_deg'][0]:.2f} x {info['field_deg'][1]:.2f} deg")
    if info.get("mirrored"):
        bits.append("mirrored")
    return bits


def summary(info: dict) -> str:
    return GF.summary(info, "in locate", _summary_more)
