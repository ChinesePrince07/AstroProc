"""The gear check's shared steps for the tools that work on single frames: deepskyproc, cometproc and
eclipseproc. The lucky-imaging tools' check,
per capture, is astrocore.lucky.gearcheck.

Each tool gathers its frames' (camera, focal length) combinations (the focal length from EXIF, a
lens's, or from a FITS header, the telescope's) and measures its image
scale its own way (plate solve and stars, the comet's motion, the Sun's or Moon's limb); these are
the steps between:

load_gear        the shared gear file, or an empty one and the reason it can't be read
resolve_choice   the setup named for the run (--gear-setup NAME), or the mismatch saying it isn't there
disagreements    what about some frames (camera, focal length) doesn't fit a setup
match_frames     the setup the frames match (auto), the most frames winning, with what didn't match;
                 or, for a camera with 2+ telescope setups and none locked, the candidates the
                 measured image scale chooses from
pending_fields   the record of frames whose setup the image scale is still to choose (the camera,
                 its pixel size, the candidates and their scales)
settle           the measured image scale choosing among the candidates (gear.pick_by_scale): the
                 setup, the measured scale and the runner-up recorded ("scale_pick"; two that fit
                 about equally are a tie, the nearest taken and "tied" recorded); a message
                 (the pause) when none fits
pending_message  when the scale that was to choose couldn't be measured: the first candidate (the
                 Gear tab's order) is taken and recorded, no pause
scale_hint       the candidates' middle image scale, a hint for a plate solve
set_zoom         a zoom lens set to the frames' median EXIF focal length (weighted by frame count)
setup_fields     a setup's record (setup, camera, pixel size, focal length, mirrored, accessories,
                 expected image scale, field)
no_setup_fields  with no setup: the built-in camera list's pixel size, the EXIF focal length
scale_check      a measured image scale against the expected: recorded, and a message when it is
                 more than SCALE_TOLERANCE off, with the effective focal length it implies (settling
                 a pending setup first)
drift            the change of focal length over a session, 5th to 95th percentile (a trend, not
                 one odd frame)
write, read      gear.json in a run folder

Messages and records are the ones the three tools wrote before, so AstroProc reads them unchanged.
"""
from __future__ import annotations

import json
import math
from collections import Counter
from pathlib import Path

GEAR_JSON = "gear.json"
SCALE_TOLERANCE = 0.10              # a measured image scale this far from the setup's is a mismatch
FOCAL_DRIFT_TOLERANCE = 0.01        # a focal length changing more than this in a session is reported
FOCAL_CSV = "focal_lengths.csv"
AUTO = "auto"


def gear_module():
    from . import gear as G
    return G


def focal(v) -> float | None:
    """An EXIF focal length as a number (mm, one decimal), or None."""
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return round(f, 1) if math.isfinite(f) and f > 0 else None


def n(k: int) -> str:
    return f"{k} frame{'s' if k != 1 else ''}"


def load_gear():
    """(gear, read error or None)."""
    G = gear_module()
    try:
        return G.load(), None
    except ValueError as e:
        return G.empty(), str(e)


def choice_of(choice: str | None) -> str:
    return (choice or AUTO).strip() or AUTO


def resolve_choice(g, choice: str):
    """(setup, None) for the setup named for the run, or (None, the mismatch)."""
    s = gear_module().resolve(g, choice)
    if s is None:
        names = ", ".join(x["name"] for x in g.get("setups", [])) or "none yet"
        return None, f"there is no gear setup called '{choice}' (your setups: {names})"
    return s, None


def disagreements(s, cam: str, f: float | None, k: int) -> list[str]:
    """What about these k frames (camera, focal length from EXIF or a FITS header) doesn't fit setup s."""
    G = gear_module()
    out = []
    names = {G.norm_model(x) for x in [s.camera_name, *(s.camera.get("exif") or [])]}
    if cam and G.norm_model(cam) not in names:
        out.append(f"{n(k)} {'is' if k == 1 else 'are'} from a {cam}, but '{s.name}' uses the {s.camera_name}")
    if s.is_lens:
        if not f:
            out.append(f"{n(k)} {'has' if k == 1 else 'have'} no lens focal length in EXIF, but '{s.name}' is a lens "
                       f"setup ({s.native_focal_mm:.0f} mm): a telescope?")
        elif s.zoom:
            lo, hi = s.zoom
            if not lo * (1 - G.FOCAL_TOLERANCE) <= f <= hi * (1 + G.FOCAL_TOLERANCE):
                out.append(f"{n(k)} {'was' if k == 1 else 'were'} taken at {f:g} mm, outside '{s.name}''s zoom "
                           f"({lo:.0f}-{hi:.0f} mm)")
        elif abs(f - s.native_focal_mm) > G.FOCAL_TOLERANCE * s.native_focal_mm:
            out.append(f"{n(k)} {'was' if k == 1 else 'were'} taken at {f:g} mm, but '{s.name}''s lens is "
                       f"{s.native_focal_mm:.0f} mm")
    elif f:
        why = G.scope_focal_mismatch(s, f, one=k == 1)
        if why:
            out.append(f"{n(k)} {'has' if k == 1 else 'have'} {why}")
    return out


def chosen_disagreements(s, combos: Counter) -> list[str]:
    out = []
    for (cam, f), k in combos.most_common():
        out += disagreements(s, cam, f, k)
    return out


def match_frames(g, combos: Counter, folder=None, whole: str = "night", subject: str = "the frames"):
    """The setup most of the frames match (auto): (setup or None, how, mismatches, candidates).
    Frames no setup matches, and frames that match another setup, are mismatches. When most frames
    are from a camera with 2+ telescope setups and none locked, setup is None, how is gear.BY_SCALE
    and candidates are that camera's telescope setups (else [])."""
    G = gear_module()
    mm: list[str] = []
    found: Counter = Counter()
    by_name = {}
    for (cam, f), k in combos.most_common():
        m = G.match(g, cam, f, Path(folder) if folder else None)
        if m is None:
            lens = f"focal length {f:g} mm" if f else "no lens focal length (a telescope?)"
            mm.append(f"{n(k)} ({cam or 'unknown camera'}, {lens}): no gear setup matches them. Add one in "
                      "AstroProc's Gear tab (or lock a setup to the camera), or choose a setup for the run")
            continue
        key = m.setup.name if m.setup is not None else \
            f"the {m.candidates[0].camera_name}'s setup chosen by the image scale"
        found[key] += k
        by_name.setdefault(key, m)
    if not found:
        return None, "", mm, []
    best = found.most_common(1)[0][0]
    if len(found) > 1:
        mm.append(f"{subject} match different setups (" + ", ".join(f"{x}: {n(k)}" for x, k in found.most_common())
                  + f"); '{best}' is used for the whole {whole}. Put them in separate folders, or assign the "
                    "folder a setup in the Gear tab")
    m = by_name[best]
    return m.setup, m.how, mm, list(m.candidates) if m.setup is None else []


def pending_fields(candidates) -> dict:
    """The record of frames whose setup the measured image scale is still to choose: the camera
    and its pixel size (the candidates share them), Mirrored when every candidate agrees (else
    None), and each candidate's setup record ("candidates")."""
    c0 = candidates[0]
    mir = {bool(c.mirrored) for c in candidates}
    return dict(setup=None, camera=c0.camera_name, pixel_um=c0.pixel_um, focal_mm=None,
                mirrored=mir.pop() if len(mir) == 1 else None, accessories=[], expected_scale_arcsec_px=None,
                field_deg=None, candidates=[setup_fields(c) for c in candidates])


def is_pending(entry: dict | None) -> bool:
    """The setup is still to be chosen among candidates by the measured image scale."""
    return bool(entry) and not entry.get("setup") and bool(entry.get("candidates"))


def scale_hint(entry: dict) -> float | None:
    """The candidates' middle image scale (geometric mean, arcsec per full-resolution pixel)."""
    sc = [c["expected_scale_arcsec_px"] for c in entry.get("candidates") or [] if c.get("expected_scale_arcsec_px")]
    return math.exp(sum(math.log(x) for x in sc) / len(sc)) if sc else None


def settle(entry: dict, measured: float, how: str, binned: int = 1) -> tuple[bool, str | None]:
    """The measured image scale (arcsec per full-resolution pixel x binned) choosing among the
    entry's candidates. Returns (picked, the pause message or None). Picked: the entry becomes the
    chosen setup's record, how is gear.BY_SCALE_DONE and "scale_pick" says which, the measured
    scale and the runner-up. Not pending: (False, None), nothing changes."""
    if not is_pending(entry):
        return False, None
    G = gear_module()
    pick = G.pick_by_scale(entry["candidates"], measured / max(binned, 1))
    entry["scale_pick"] = G.pick_record(pick, how)
    if not pick.ok:
        return False, G.unsettled_text(entry["candidates"], pick)
    entry.update({k: v for k, v in pick.best.items()})
    entry["how"] = G.BY_SCALE_DONE
    entry["scale_pick_note"] = G.chosen_text(pick, how)
    return True, None


def pending_message(entry: dict, why: str) -> str | None:
    """The scale that was to choose the setup couldn't be measured (why): the first of the entry's
    candidates, in the Gear tab's order, is taken (how gear.BY_FIRST_LISTED, "scale_pick" and
    "scale_pick_note" say so) and the run goes on. Always None, the pause message it used to be; it does nothing for an entry that isn't waiting for the scale."""
    if not is_pending(entry):
        return None
    G = gear_module()
    first, rec, note = G.first_listed(entry["candidates"], why)
    entry["scale_pick"] = rec
    entry.update({k: v for k, v in first.items()})
    entry["how"] = G.BY_FIRST_LISTED
    entry["scale_pick_note"] = note
    return None


def _median_lens(combos: Counter) -> float | None:
    fs = sorted(f for (_c, f), k in combos.items() for _ in range(k) if f)
    return fs[len(fs) // 2] if fs else None


def set_zoom(setup, combos: Counter) -> None:
    """A zoom lens setup at the frames' median EXIF focal length (each frame counted)."""
    if setup is not None and setup.is_lens and setup.zoom:
        f = _median_lens(combos)
        if f:
            setup.set_native(f)


def setup_fields(setup) -> dict:
    f = setup.focal_mm
    return dict(setup=setup.name, camera=setup.camera_name, pixel_um=setup.pixel_um,
                focal_mm=round(f, 1) if f else None, mirrored=setup.mirrored,
                accessories=[a.get("name") for a in setup.accessories],
                expected_scale_arcsec_px=round(setup.scale_arcsec_px, 4) if setup.scale_arcsec_px else None,
                field_deg=[round(x, 3) for x in setup.field_deg] if setup.field_deg else None)


def no_setup_fields(combos: Counter) -> dict:
    """No setup: the pixel size from the built-in camera list (the most common camera), the focal
    length from EXIF (the median frame's). Also "database_camera", the built-in entry's name."""
    cam0 = combos.most_common(1)[0][0][0] if combos else ""
    e = gear_module().database_camera(cam0) or {}
    out = {"pixel_um": e.get("pixel_um"), "focal_mm": _median_lens(combos), "database_camera": e.get("name") or cam0 or None}
    if out["pixel_um"] and out["focal_mm"]:
        out["expected_scale_arcsec_px"] = round(206.265 * out["pixel_um"] / out["focal_mm"], 4)
    return out


def frames_list(combos: Counter) -> list[dict]:
    return [{"camera": c, "lens_focal_mm": f, "count": k} for (c, f), k in combos.most_common()]


def scale_check(entry: dict, measured: float | None, how: str, binned: int = 1,
                record_without_expected: bool = True) -> str | None:
    """A measured image scale (arcsec per full-resolution pixel x binned) against the entry's
    expected one: recorded in the entry ("measured_scale_arcsec_px", "measured_from",
    "implied_focal_mm", "scale_off"); a message when it is more than SCALE_TOLERANCE off.
    `record_without_expected=False`: nothing is recorded when there is no expected scale.
    A pending entry (is_pending) is settled first: the message is settle's when no setup is within
    PICK_TOLERANCE; with no measurement pending_message takes the first listed (no message)."""
    if not measured or not math.isfinite(measured):
        return pending_message(entry, f"the image scale could not be measured from {how}")
    picked, unsettled = settle(entry, measured, how, binned)
    exp, pu = entry.get("expected_scale_arcsec_px"), entry.get("pixel_um")
    if unsettled:
        entry["measured_scale_arcsec_px"] = round(measured, 4)
        entry["measured_from"] = how
        if pu:
            entry["implied_focal_mm"] = round(206.265 * pu * binned / measured)
        return unsettled
    if not exp and not record_without_expected:
        return None
    entry["measured_scale_arcsec_px"] = round(measured, 4)
    entry["measured_from"] = how
    if pu:
        entry["implied_focal_mm"] = round(206.265 * pu * binned / measured)
    if not exp:
        return None
    exp = exp * binned
    off = measured / exp - 1
    entry["scale_off"] = round(off, 4)
    if abs(off) <= SCALE_TOLERANCE:
        return None
    if picked and abs(off) <= gear_module().PICK_TOLERANCE:
        return None                        # the scale chose this setup: it is the nearest, if not on its nominal
    what = f"'{entry['setup']}'" if entry.get("setup") else "the EXIF focal length"
    msg = (f"the image scale measured from {how} is {measured:.3f}\"/px, {abs(off) * 100:.0f}% "
           f"{'coarser' if off > 0 else 'finer'} than {what} gives ({exp:.3f}\"/px at {entry.get('focal_mm') or 0:.0f} mm)")
    if pu:
        msg += (f": the effective focal length is about {206.265 * pu * binned / measured:.0f} mm (a reducer or "
                "Barlow missing from the setup, or the wrong setup?)")
    return msg


def drift(values) -> tuple[float, float, float]:
    """(5th percentile, 95th percentile, their ratio less 1) of values proportional to the focal length."""
    import numpy as np
    p5, p95 = np.percentile(np.asarray(values, float), [5, 95])
    return float(p5), float(p95), float(p95 / p5 - 1)


def prepare(out, lights: list[dict], folder, choice: str | None, confirmed: bool, rep=None, *,
            whole: str = "night", no_setups_note: str = "", with_camera: bool = False) -> dict:
    """Work out (and record in out/gear.json) the gear of a night's or session's frames (`lights`,
    manifest rows with `camera` and `focal_mm`) and what disagrees with them: the setup chosen for
    the run, else the one the frames match (`folder` breaks ties; `whole` names the batch in the
    messages), else candidates the measured image scale will choose among, else no setup (the
    pixel size from the built-in camera list, the focal length from EXIF; `no_setups_note` is said
    when the gear file has no setups at all).

    with_camera: the record also names the camera (the built-in list's name when there is no setup)
    and has an empty "measured" list, and "mirrored" stays None until it is known (eclipseproc's
    record); otherwise "mirrored" is a bool (cometproc's)."""
    choice = choice_of(choice)
    g, read_error = load_gear()
    combos = Counter((r.get("camera") or "", focal(r.get("focal_mm"))) for r in lights)
    info: dict = {"choice": choice, "file": str(gear_module().default_path()), "setup": None, "how": ""}
    if with_camera:
        info["camera"] = None
    info.update(pixel_um=None, focal_mm=None, mirrored=None if with_camera else False,
                expected_scale_arcsec_px=None, field_deg=None, frames=frames_list(combos))
    if with_camera:
        info["measured"] = []
    info.update(mismatches=[], confirmed=bool(confirmed))
    mm = info["mismatches"]
    if read_error:
        mm.append(f"the gear file can't be read ({read_error})")
    setup = None
    if choice.lower() != AUTO:
        setup, why = resolve_choice(g, choice)
        if why:
            mm.append(why)
        else:
            info["how"] = "chosen for this run"
            mm += chosen_disagreements(setup, combos)
    elif g["setups"]:
        setup, info["how"], more, cands = match_frames(g, combos, folder, whole=whole, subject="the frames")
        mm += more
        if cands:                              # the measured image scale chooses (the tool's scale_check)
            info.update(pending_fields(cands))
            if not with_camera:
                info["mirrored"] = bool(info["mirrored"])
    else:
        info["how"] = "no gear setups yet"
        if rep and no_setups_note:
            rep.info(no_setups_note)
    set_zoom(setup, combos)
    if setup is not None:
        info.update(setup_fields(setup))
    elif not is_pending(info):
        ns = no_setup_fields(combos)
        if with_camera:
            info["camera"] = ns["database_camera"]
        info["pixel_um"], info["focal_mm"] = ns["pixel_um"], ns["focal_mm"]
        if "expected_scale_arcsec_px" in ns:
            info["expected_scale_arcsec_px"] = ns["expected_scale_arcsec_px"]
    write(out, info)
    return info


def summary(info: dict, measured_from: str = "", more=None) -> str:
    """One line on the gear record: the setup, how it was found, its focal length, pixel size and
    image scale (and `more(info)`'s words); or the candidates the image scale measured
    `measured_from` will choose among; or why there is no setup."""
    if info.get("setup"):
        bits = [f"gear: '{info['setup']}' ({info['how']})"]
        if info.get("focal_mm"):
            bits.append(f"{info['focal_mm']:.0f} mm")
        if info.get("pixel_um"):
            bits.append(f"{info['pixel_um']:g} um pixels")
        if info.get("expected_scale_arcsec_px"):
            bits.append(f"{info['expected_scale_arcsec_px']:.3f}\"/px")
        if more:
            bits += more(info)
        return ", ".join(bits)
    if is_pending(info):
        return ("gear: setup to be chosen by the image scale " + (f"measured {measured_from}, among " if measured_from
                                                                  else "among ")
                + gear_module().describe_candidates(info["candidates"]))
    return "gear: no setup (" + (info.get("how") or "none matched") + ")"


def write(out, info: dict) -> None:
    from .events import write_json
    write_json(Path(out) / GEAR_JSON, info)


def read(out) -> dict:
    p = Path(out) / GEAR_JSON
    if not p.exists():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
