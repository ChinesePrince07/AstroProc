"""Orchestration: the scan and process stages, one capture end to end, and the mosaics.

The stages themselves are astrocore's (astrocore.lucky.disctool, shared with
lunarproc); what is solarproc's own is its DiscTool (the Sun, the eclipse hand-off with the
Moon's disc masked when the frames are processed anyway) and its finish (`write_and_finish`: the
light path, orientation to the Sun's north from the P angle, and finish.py).

Each capture is a "session": session_start -> stage_start(process) -> progress ... -> stage_done ->
capture_done -> session_done. A mosaic (close-ups taken one after another, assembled into a full disc)
is a session of its own after its panels, named like a capture: <folder>/mosaic_HHMM-HHMM.

Results: <library>\\_processed\\Sun\\<date>\\<capture>_processed-<YYYYMMDD-HHMM>_v<version>\\ with
final.png/.tif/.jpg, stack_linear.tif, noise_linear.tif, report.json and session.json; the catalogue
is <library>\\_processed\\Sun\\catalog.csv / catalog.json.
"""
from __future__ import annotations

from . import __version__, need_astrocore
from .config import non_defaults, site_of, targets_of
from .events import TOOL, write_json

need_astrocore()
from astrocore import sunmoon  # noqa: E402
from astrocore.lucky import disctool as D  # noqa: E402
from astrocore.lucky import sources  # noqa: E402
from astrocore.lucky.imgutil import to_uint8, to_uint16  # noqa: E402

from . import finish as F  # noqa: E402

TARGET = "Sun"
GEAR_HELD = D.GEAR_HELD
HANDOFF = D.HANDOFF


def _sun_pa(t):
    sd = sunmoon.sun_disc(t)
    if sd is None:
        return None
    rec = {k: round(sd[k], 3) for k in ("P_deg", "B0_deg", "L0_deg")}
    rec["carrington_rotation"] = sd["carrington_rotation"]
    return sd["P_deg"], rec


def write_and_finish(T, result, out, img, noise, scale, cfg, gear, disc, fs, t_mid, site, moon, r_hint, prog):
    """stack_linear.tif, noise_linear.tif, the light path, orientation and the finished pictures."""
    fc = cfg["finish"]
    D.write_linear(result, out, img, noise, scale)
    lp = D.light_path(T, result, img, gear, r_hint)
    if lp["light"] not in ("white-light", None):
        result["warnings"].append(f"the light is {lp['light']} ({lp['how']}): solarproc {__version__} finishes every "
                                  "capture as white light; its H-alpha and Ca-K finishes are still to come")
    if gear is not None and gear.get("setup") and gear.get("solar_filter") is False and lp["light"] == "white-light" \
            and not gear.get("filters"):
        result["warnings"].append(f"the gear setup '{gear['setup']}' has no solar filter: add the filter you used in "
                                  "AstroProc's Gear tab, so the processing path follows it")
    rot = D.rotation(T, result, fc["orientation"], fs, gear, fc, disc, t_mid, body_pa=_sun_pa)
    final, frep, _geo = F.finish_stack(img, noise, fc, r_hint=r_hint, moon=moon, rotation_deg=rot, scale=scale)
    result["finish"] = frep
    if frep["limb"].get("ok") and frep.get("limb_darkening"):
        ld = frep["limb_darkening"]
        prog.log(f"    limb darkening a {ld['a']:.2f}, b {ld['b']:.2f}; sharpened by {frep.get('psf_sigma_px', 0):.2f} px "
                 f"({frep.get('blur', '')})")
    sources.imwrite(out / "final.tif", to_uint16(final))
    sources.imwrite(out / "final.png", to_uint8(final))
    sources.imwrite(out / "final.jpg", to_uint8(final))


TOOL_SPEC = D.DiscTool(tool=TOOL, version=__version__, body="sun", target=TARGET, finish=write_and_finish,
                       site_of=site_of, targets_of=targets_of, non_defaults=non_defaults, write_json=write_json)


# --------------------------------------------------------------------------- the stages (astrocore's)
def out_root_of(cfg, root=None):
    return D.out_root_of(cfg, root)


def catalog_dir(cfg):
    return D.catalog_dir(TOOL_SPEC, cfg)


def calibration_cache(cfg):
    return D.calibration_cache(TOOL_SPEC, cfg)


def capture_time(rec):
    return D.capture_time(rec)


def eclipse_of(rec, cfg):
    return D.eclipse_of(TOOL_SPEC, rec, cfg)


def build_catalog(cfg, rep, only=None) -> dict:
    return D.build_catalog(TOOL_SPEC, cfg, rep, only)


def stage_scan(cfg, rep, only=None) -> dict:
    return D.stage_scan(TOOL_SPEC, cfg, rep, only)


def plan_captures(cat, select=None, mode="reprocess", out_override=None):
    return D.plan_captures(TOOL_SPEC, cat, select, mode, out_override)


def gear_checks(recs, choice, confirmed, rep) -> dict:
    return D.gear_checks(TOOL_SPEC, recs, choice, confirmed, rep)


def unconfirmed(infos: dict) -> list:
    return D.unconfirmed(infos)


def process_capture(rec, cfg, calibration, prog, out, prev=None, gear=None, keep_work=False, keep_panel=False):
    return D.process_capture(TOOL_SPEC, rec, cfg, calibration, prog, out, prev, gear, keep_work, keep_panel)


def stage_process(cfg, cat, rep, select=None, mode="reprocess", keep_work=False, out_override=None,
                  gear_choice="auto", gear_confirmed=False, mosaic_select=None):
    return D.stage_process(TOOL_SPEC, cfg, cat, rep, select, mode, keep_work, out_override, gear_choice,
                           gear_confirmed, mosaic_select)


_source_of = D.source_of


def _capture_end(rep, rid, res, out) -> list:
    return D.capture_end(TOOL_SPEC, rep, rid, res, out)
