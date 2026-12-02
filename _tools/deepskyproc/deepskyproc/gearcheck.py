"""The gear behind each light group of a night, from the shared gear file (AstroProc's Gear tab),
checked against the frames.

The gear file is the only source of pixel size and focal length. The run names a setup
(--gear-setup NAME) or leaves it to the file (auto, per light group -- a night's groups already
split by optics: a folder assigned in the Gear tab, a lens setup for the EXIF focal length, or
the camera's locked setup for frames with no EXIF focal length; a camera with two or more
telescope setups and none locked leaves the choice to the image scale the plate solve measures).

Checks; any that fails pauses the run for you to confirm (--gear-confirmed carries on):

* after the inventory, against the light frames' EXIF: a different camera model; a lens focal
  length that isn't the setup's (5 %, or outside a zoom's range); a lens focal length on a
  telescope setup, or none on a lens setup; frames no setup matches, and a group whose frames
  match different setups (auto);
* after stacking, against what was measured: each stack is plate-solved (ASTAP, when installed;
  platesolve.check_stacks) and its image scale compared with the setup's; more than 10 % off
  usually means a reducer or Barlow missing from the setup. The effective focal length the
  measurement implies is given. A group whose setup the scale is to choose (none locked among its
  camera's telescope setups) gets the nearest setup (within 35 %);
  two that fit about equally take the nearest too, no plate solve takes the first setup listed in the
  Gear tab, and none that fits pauses the run and lists them;
* each light frame's own focal length (from how much its stars had to be scaled to line up with
  the stack's reference), in stacks/focal_lengths.csv; a change of more than 1 % within the
  night is noted (not a pause).

The result is gear.json in the night's folder (and "gear" in its session.json).
"""
from __future__ import annotations

import csv
import json
import math
from collections import Counter
from pathlib import Path

from astrocore import gearframes as GF   # the steps shared with cometproc and eclipseproc

GEAR_JSON, SCALE_TOLERANCE, AUTO = GF.GEAR_JSON, GF.SCALE_TOLERANCE, GF.AUTO


_focal = GF.focal


_n = GF.n


def _light_groups(out: Path) -> dict[str, Counter]:
    """{light group: Counter((camera, EXIF lens focal length)) of its frames}."""
    p = out / "manifest.csv"
    groups: dict[str, Counter] = {}
    if not p.exists():
        return groups
    with open(p, newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if (r.get("cls") or "") == "light" and r.get("group"):
                groups.setdefault(r["group"], Counter())[(r.get("camera") or "", _focal(r.get("focal_mm")))] += 1
    return groups


def disagreements(G, s, cam: str, f: float | None, k: int) -> list[str]:
    """What about these frames (camera, EXIF lens focal length) doesn't fit setup s."""
    return GF.disagreements(s, cam, f, k)


def _group_entry(setup, how: str, combos: Counter) -> dict:
    e = {"setup": None, "how": how, "camera": None, "pixel_um": None, "focal_mm": None, "mirrored": False,
         "expected_scale_arcsec_px": None, "field_deg": None, "frames": GF.frames_list(combos), "mismatches": []}
    if setup is not None:
        e.update(GF.setup_fields(setup))
    return e


def prepare(out: Path, target_folder, choice: str | None, confirmed: bool, rep=None) -> dict:
    """Work out (and write to gear.json) each light group's gear and what disagrees with the frames."""
    choice = GF.choice_of(choice)
    auto = choice.lower() == AUTO
    g, read_error = GF.load_gear()
    groups = _light_groups(out)
    info: dict = {"choice": choice, "file": str(GF.gear_module().default_path()), "groups": {}, "mismatches": [],
                  "confirmed": bool(confirmed), "paused_after": None}
    mm = info["mismatches"]
    if read_error:
        mm.append(f"the gear file can't be read ({read_error})")
    chosen = None
    if not auto:
        chosen, why = GF.resolve_choice(g, choice)
        if why:
            mm.append(why)
    no_setups = not g["setups"]
    if no_setups and auto:
        info["note"] = "no gear setups yet"
        if rep:
            rep.info("no gear setups yet (AstroProc's Gear tab): pixel size from the built-in camera list, focal "
                     "length from EXIF")
    for grp, combos in sorted(groups.items()):
        setup, how, gm, cands = None, "", [], []
        if chosen is not None:
            setup, how = GF.resolve_choice(g, choice)[0], "chosen for this run"
            gm += GF.chosen_disagreements(setup, combos)
        elif auto and not no_setups:
            setup, how, gm, cands = GF.match_frames(g, combos, target_folder, whole="group", subject="its frames")
        GF.set_zoom(setup, combos)
        e = _group_entry(setup, how or ("no gear setups yet" if no_setups else "none matched"), combos)
        if cands:                              # the plate solve's image scale chooses (check_stacks)
            e.update(GF.pending_fields(cands))
        elif setup is None:                    # EXIF and the built-in camera list
            ns = GF.no_setup_fields(combos)
            e["pixel_um"], e["focal_mm"] = ns["pixel_um"], ns["focal_mm"]
            if "expected_scale_arcsec_px" in ns:
                e["expected_scale_arcsec_px"] = ns["expected_scale_arcsec_px"]
        e["mismatches"] = gm
        mm += [f"{grp}: {m}" for m in gm]
        info["groups"][grp] = e
    write(out, info)
    return info


def group_gear(info: dict) -> dict:
    """{group: {"setup", "pixel_um", "focal_mm"}} for the stack stage (groups with a setup only)."""
    return {grp: {"setup": e["setup"], "pixel_um": e["pixel_um"], "focal_mm": e["focal_mm"]}
            for grp, e in (info.get("groups") or {}).items() if e.get("setup")}


def scale_check(entry: dict, measured: float | None, binned: int = 1, how: str = "the plate solve") -> str | None:
    """A group's measured image scale against its setup's; a message when > 10 % off."""
    return GF.scale_check(entry, measured, how, binned)


def check_stacks(out: Path, info: dict, settings: dict, library: Path | None, object_name: str, rep=None) -> list[str]:
    """Plate-solve each stack of the night and compare its image scale with the gear's. Returns
    the disagreements (also recorded in gear.json)."""
    import numpy as np
    from astrocore import platesolve as _ps
    from astrocore import skycat as _sc
    from astrocore.render import read_float
    msgs: list[str] = []
    if not settings.get("platesolve", {}).get("check_stacks", True):
        return _unsettled(out, info, "the stacks aren't plate-solved (platesolve.check_stacks is off)")
    stacks_csv = out / "stacks" / "stacks.csv"
    if not stacks_csv.exists():
        return _unsettled(out, info, "there are no stacks to plate-solve")
    with open(stacks_csv, newline="", encoding="utf-8") as fh:
        rows = [r for r in csv.DictReader(fh) if (r.get("use") or "yes").strip().lower() != "no"]
    obj = _sc.find(object_name)
    ra, dec = (obj.ra, obj.dec) if obj else (None, None)
    for r in rows:
        grp = r["group"]
        entry = info.setdefault("groups", {}).setdefault(grp, {"setup": None, "mismatches": []})
        d = out / "stacks" / grp
        try:
            report = json.loads((d / "report.json").read_text(encoding="utf-8"))
            img = read_float(d / "stack_float32.tif")
        except (OSError, ValueError) as e:
            entry["scale_check"] = f"not checked ({e})"
            continue
        binned = int(report.get("binned", 1) or 1)
        hint = report.get("image_scale_arcsec_px")
        if not hint and GF.is_pending(entry) and GF.scale_hint(entry):
            hint = GF.scale_hint(entry) * binned          # the candidates' middle scale; a blind try follows
        lum = np.nan_to_num(img.mean(axis=2)).astype(np.float32)
        w, why = _ps.solve_picture(lum, settings, library, d / "platesolve", hint, ra, dec, rep, name=grp)
        if w is None:
            entry["scale_check"] = f"not checked ({why})"
            if why in ("ASTAP not installed", "plate solving off (platesolve.enabled)"):
                break                          # same for every stack
            continue
        was_pending = GF.is_pending(entry)
        msg = scale_check(entry, float(w.scale_arcsec), binned)
        entry["scale_check"] = ("unsettled" if was_pending and GF.is_pending(entry)
                                else "disagrees" if msg else "agrees")
        if rep and entry.get("scale_pick_note") and was_pending:
            rep.info(f"{grp}: gear: {entry['scale_pick_note']}")
        if rep:
            rep.info(f"{grp}: plate solve {w.scale_arcsec:.3f}\"/px"
                     + (f" (gear: {entry['expected_scale_arcsec_px'] * binned:.3f}\"/px)"
                        if entry.get("expected_scale_arcsec_px") else "")
                     + (f", about {entry['implied_focal_mm']} mm" if entry.get("implied_focal_mm") else ""))
        if msg:
            entry.setdefault("mismatches", []).append(msg)
            msgs.append(f"{grp}: {msg}")
    msgs += _unsettled(None, info, "its stack couldn't be plate-solved")
    info.setdefault("mismatches", []).extend(m for m in msgs if m not in info["mismatches"])
    write(out, info)
    return msgs


def _unsettled(out: Path | None, info: dict, why: str) -> list[str]:
    """The groups whose setup the plate solve's scale was to choose but didn't measure: a pause
    message each (recorded in gear.json when out is given)."""
    msgs = []
    for grp, e in sorted((info.get("groups") or {}).items()):
        if (e.get("scale_pick") or {}).get("measured_scale_arcsec_px"):
            continue                           # measured, and settle already said why it can't choose
        sc = str(e.get("scale_check") or "")
        reason = f"{why} ({sc[len('not checked ('):-1]})" if sc.startswith("not checked (") else why
        m = GF.pending_message(e, reason)
        if m:
            e.setdefault("scale_check", f"not checked ({why})")
            e.setdefault("mismatches", []).append(m)
            msgs.append(f"{grp}: {m}")
    if out is not None and msgs:
        info.setdefault("mismatches", []).extend(m for m in msgs if m not in info["mismatches"])
        write(out, info)
    return msgs


FOCAL_DRIFT_TOLERANCE, FOCAL_CSV = GF.FOCAL_DRIFT_TOLERANCE, GF.FOCAL_CSV


def frame_focal(out: Path, info: dict, rep=None) -> list[str]:
    """Each light frame's focal length, measured from how much its stars had to be scaled to
    line up with the stack's reference frame (the stack report's "scale"). The reference's focal
    length is the plate-solved one when the stack was solved (implied_focal_mm), else the gear's
    (or EXIF's). Written to focal_lengths.csv (frame, group, time, scale, focal length) and a
    summary per group in gear.json; a group whose focal length changed by more than 1 % within
    the night (a refocus, spacing that slipped, a zoom lens knocked) is reported. Returns those
    messages. Note: the stack only accepts frames within 3 % of the reference's scale."""
    import numpy as np
    out = Path(out)
    stacks = out / "stacks"
    if not stacks.is_dir():
        return []
    times: dict[str, str] = {}
    man = out / "manifest.csv"
    if man.exists():
        try:
            with open(man, newline="", encoding="utf-8") as fh:
                times = {Path(r.get("path") or "").name: (r.get("timestamp") or "") for r in csv.DictReader(fh)}
        except (OSError, csv.Error):
            times = {}
    rows, msgs = [], []
    for rp in sorted(stacks.glob("*/report.json")):
        try:
            report = json.loads(rp.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        grp = report.get("group") or rp.parent.name
        frames = [f for f in report.get("frames") or [] if isinstance(f.get("scale"), (int, float))
                  and math.isfinite(f["scale"]) and f["scale"] > 0]
        if len(frames) < 2:
            continue
        entry = info.setdefault("groups", {}).setdefault(grp, {"setup": None, "mismatches": []})
        ref_f, how = entry.get("implied_focal_mm"), "plate solve"
        if not ref_f:
            ref_f, how = entry.get("focal_mm") or report.get("focal_mm"), "gear or EXIF"
        ref_f = float(ref_f) if ref_f else None
        sc = np.array([float(f["scale"]) for f in frames])
        foc = ref_f / sc if ref_f else None
        for i, f in enumerate(frames):
            name = Path(f.get("path") or "").name
            rows.append({"frame": name, "group": grp, "time": times.get(name, ""),
                         "scale_to_reference": f"{sc[i]:.6f}",
                         "focal_mm": f"{foc[i]:.2f}" if foc is not None else ""})
        spread = float(sc.max() / sc.min() - 1)
        # the trend over the night, not one odd frame: from the 5th to the 95th percentile
        _p5, _p95, drift = GF.drift(1 / sc)
        summ = {"frames": len(frames), "reference_focal_mm": round(ref_f, 1) if ref_f else None,
                "reference_from": how if ref_f else None,
                "scale_min": round(float(sc.min()), 5), "scale_max": round(float(sc.max()), 5),
                "spread_pct": round(spread * 100, 2), "drift_pct": round(drift * 100, 2)}
        if foc is not None:
            summ.update({"focal_min_mm": round(float(foc.min()), 1), "focal_max_mm": round(float(foc.max()), 1),
                         "focal_median_mm": round(float(np.median(foc)), 1)})
        entry["frame_focal"] = summ
        if drift > FOCAL_DRIFT_TOLERANCE:
            what = (f"{summ['focal_min_mm']:.0f}-{summ['focal_max_mm']:.0f} mm" if foc is not None
                    else f"scale {sc.min():.4f}-{sc.max():.4f}")
            msg = (f"the focal length changed by {drift * 100:.1f}% over the night ({what}): refocused, "
                   "spacing slipped, or a zoom lens moved? The stack still lines the frames up, but stars "
                   "at the edges may be softer")
            msgs.append(f"{grp}: {msg}")
            entry.setdefault("notes", [])
            if msg not in entry["notes"]:
                entry["notes"].append(msg)
        if rep:
            rep.info(f"{grp}: per-frame focal length "
                     + (f"{summ['focal_min_mm']:.1f}-{summ['focal_max_mm']:.1f} mm (median {summ['focal_median_mm']:.1f}, "
                        f"reference from the {how})" if foc is not None else f"scale spread {spread * 100:.2f}%"))
    if rows:
        with open(stacks / FOCAL_CSV, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=["frame", "group", "time", "scale_to_reference", "focal_mm"])
            w.writeheader()
            w.writerows(sorted(rows, key=lambda r: (r["group"], not r["time"], r["time"], r["frame"])))
    return msgs


def write(out: Path, info: dict) -> None:
    GF.write(out, info)


def read(out: Path) -> dict:
    return GF.read(out)


def summary(grp: str, e: dict) -> str:
    if e.get("setup"):
        bits = [f"{grp}: gear '{e['setup']}' ({e.get('how')})"]
        if e.get("focal_mm"):
            bits.append(f"{e['focal_mm']:.0f} mm")
        if e.get("pixel_um"):
            bits.append(f"{e['pixel_um']:g} um pixels")
        if e.get("expected_scale_arcsec_px"):
            bits.append(f"{e['expected_scale_arcsec_px']:.3f}\"/px")
        if e.get("field_deg"):
            bits.append(f"field {e['field_deg'][0]:.2f} x {e['field_deg'][1]:.2f} deg")
        return ", ".join(bits)
    if GF.is_pending(e):
        return (f"{grp}: gear setup to be chosen by the plate solve's image scale among "
                + GF.gear_module().describe_candidates(e["candidates"]))
    src = "EXIF + built-in camera list"
    extra = (f", {e['focal_mm']:.0f} mm" if e.get("focal_mm") else "") + \
            (f", {e['pixel_um']:g} um pixels" if e.get("pixel_um") else "")
    return f"{grp}: no gear setup ({e.get('how') or 'none matched'}); {src}{extra}"


def record(out: Path) -> dict:
    """The part of gear.json kept in session.json."""
    info = read(out)
    if not info:
        return {}
    return {"choice": info.get("choice"), "confirmed": info.get("confirmed"), "mismatches": info.get("mismatches", []),
            "groups": {g: {k: e.get(k) for k in ("setup", "how", "focal_mm", "pixel_um", "expected_scale_arcsec_px",
                                                  "measured_scale_arcsec_px", "implied_focal_mm", "scale_off",
                                                  "scale_check", "frame_focal", "scale_pick")}
                       for g, e in (info.get("groups") or {}).items()}}


def confirm(out: Path) -> bool:
    """Mark a night's gear check as confirmed (continuing with --gear-confirmed). True if it changed."""
    info = read(out)
    if not info or info.get("confirmed") or not info.get("mismatches"):
        return False
    info["confirmed"] = True
    write(out, info)
    return True
