"""The image scale choosing among a camera's telescope setups when none is locked, no folder or lens
focal length settles it: gear.match's candidates, gear.pick_by_scale, and the two checks
that use them (gearframes for deepskyproc, cometproc and eclipseproc; lucky.gearcheck for
planetproc, solarproc and lunarproc). Synthetic: one camera on a Mak with and without a reducer."""
import copy
import json
import sys
from collections import Counter
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from astrocore import gear as G  # noqa: E402
from astrocore import gearframes as GF  # noqa: E402
from astrocore.lucky import gearcheck as LG  # noqa: E402

PX = 6.4                                   # Canon EOS 20D
MAK, RED = 1250.0, 1250.0 * 0.63
S_MAK, S_RED = 206.265 * PX / MAK, 206.265 * PX / RED      # 1.056 and 1.676 "/px

GEAR = {"version": 1,
        "cameras": [{"name": "Canon EOS 20D", "kind": "dslr", "exif": ["Canon EOS 20D"], "pixel_um": PX,
                     "pixels": [3504, 2336]}],
        "optics": [{"name": "Mak 90", "kind": "telescope", "focal_mm": MAK, "aperture_mm": 90},
                   {"name": "200 mm lens", "kind": "lens", "focal_mm": 200}],
        "accessories": [{"name": "Reducer 0.63x", "kind": "reducer", "factor": 0.63}],
        "mounts": [], "filters": [],
        "setups": [{"name": "Mak / Canon EOS 20D", "camera": "Canon EOS 20D", "optic": "Mak 90"},
                   {"name": "Mak + reducer / Canon EOS 20D", "camera": "Canon EOS 20D", "optic": "Mak 90",
                    "accessories": ["Reducer 0.63x"]},
                   {"name": "20D lens", "camera": "Canon EOS 20D", "optic": "200 mm lens"}],
        "folders": {}}
NAMES = ("Mak / Canon EOS 20D", "Mak + reducer / Canon EOS 20D")


def _with(**changes):
    g = copy.deepcopy(GEAR)
    if changes.get("locked"):
        for s in g["setups"]:
            if s["name"] == changes["locked"]:
                s["locked"] = True
    if changes.get("folder"):
        g["folders"] = {changes["folder"][0]: changes["folder"][1]}
    return g


@pytest.fixture
def gear_file(tmp_path, monkeypatch):
    def put(g):
        p = tmp_path / "astro_gear.json"
        p.write_text(json.dumps(g))
        monkeypatch.setenv("ASTRO_GEAR", str(p))
        return G.load()
    return put


# --------------------------------------------------------------------------- gear.match, pick_by_scale
def test_match_gives_candidates_without_a_locked_setup():
    m = G.match(GEAR, "Canon EOS 20D", None)
    assert m is not None and m.setup is None and m.by_scale and m.how == G.BY_SCALE
    assert [c.name for c in m.candidates] == list(NAMES)              # the lens setup isn't one
    assert G.match(GEAR, "Canon EOS 20D", 200.0).setup.name == "20D lens"     # a lens focal length still wins


def test_locked_and_folder_are_not_overruled():
    m = G.match(_with(locked=NAMES[0]), "Canon EOS 20D", None)
    assert m.setup.name == NAMES[0] and m.how == "camera locked" and not m.candidates
    m = G.match(_with(folder=("D:/Astrophotography/M42", NAMES[1])), "Canon EOS 20D", None,
                "D:/Astrophotography/M42/2023-01-10")
    assert m.setup.name == NAMES[1] and m.how == "folder"


@pytest.mark.parametrize("true_scale, want", [(S_MAK, NAMES[0]), (S_RED, NAMES[1]),
                                              (S_MAK * 1.12, NAMES[0]), (S_RED * 0.9, NAMES[1])])
def test_pick_by_scale_chooses_the_right_setup(true_scale, want):
    p = G.pick_by_scale(G.match(GEAR, "Canon EOS 20D", None).candidates, true_scale)
    assert p.ok and p.best.name == want and p.runner_up.name != want


def test_pick_by_scale_takes_the_nearest_on_a_tie_but_not_when_far():
    cands = G.match(GEAR, "Canon EOS 20D", None).candidates
    mid = (S_MAK * S_RED) ** 0.5                                          # as far from both
    p = G.pick_by_scale(cands, mid)
    assert p.ok and p.tied and p.fits and not p.clear and p.why == ""     # a tie is taken
    assert p.best.name == NAMES[0]                                        # equal distances: the first listed
    near = G.pick_by_scale(cands, mid * 0.97)                             # a little nearer the finer one
    assert near.tied and near.best.name == NAMES[0] and near.runner_up.name == NAMES[1]
    assert G.pick_by_scale(list(reversed(cands)), mid).best.name == NAMES[1]    # the order is the tie-breaker
    assert not G.pick_by_scale(cands, S_RED * 0.97).tied                  # a clear pick is not a tie
    p = G.pick_by_scale(cands, S_RED * 2.5)                               # far from both: still nothing
    assert not p.ok and not p.tied and not p.fits and "within 35%" in p.why
    assert not G.pick_by_scale(cands, None).ok
    msg = G.unsettled_text(cands, p)
    assert all(f"'{n}'" in msg for n in NAMES) and "Gear tab" in msg and "lock" in msg


def test_tie_is_recorded_and_said():
    cands = G.match(GEAR, "Canon EOS 20D", None).candidates
    p = G.pick_by_scale(cands, (S_MAK * S_RED) ** 0.5)
    rec = G.pick_record(p, "the plate solve")
    assert rec["chosen"] == NAMES[0] and rec["tied"] is True and "fit about equally" in rec["why"]
    text = G.chosen_text(p, "the plate solve")
    assert "taken on a tie" in text and all(f"'{n}'" in text for n in NAMES) and "Gear tab" in text
    assert "tied" not in G.pick_record(G.pick_by_scale(cands, S_RED), "x") and "tie" not in G.chosen_text(
        G.pick_by_scale(cands, S_RED), "x")


def test_first_listed_when_the_scale_is_not_measured():
    cands = G.match(GEAR, "Canon EOS 20D", None).candidates
    first, rec, note = G.first_listed(cands, "the disc could not be measured")
    assert first.name == NAMES[0] and rec["chosen"] == NAMES[0] and rec["first_listed"] and rec["tied"]
    assert rec["measured_scale_arcsec_px"] is None and [c["setup"] for c in rec["candidates"]] == list(NAMES)
    assert "first listed" in note and "could not be measured" in note and all(f"'{n}'" in note for n in NAMES)


def test_pick_record_says_which_and_the_runner_up():
    cands = G.match(GEAR, "Canon EOS 20D", None).candidates
    rec = G.pick_record(G.pick_by_scale(cands, S_RED * 1.02), "the plate solve")
    assert rec["chosen"] == NAMES[1] and rec["runner_up"] == NAMES[0] and rec["measured_from"] == "the plate solve"
    assert [c["setup"] for c in rec["candidates"]] == [NAMES[1], NAMES[0]]


# --------------------------------------------------------------------------- the frame tools (gearframes)
def _pending_entry(g):
    s, how, mm, cands = GF.match_frames(g, Counter({("Canon EOS 20D", None): 20}))
    assert s is None and how == G.BY_SCALE and mm == [] and len(cands) == 2
    e = {"setup": None, "how": how, "mismatches": []}
    e.update(GF.pending_fields(cands))
    return e


@pytest.mark.parametrize("true_scale, want", [(S_MAK, NAMES[0]), (S_RED, NAMES[1])])
def test_frames_settle_by_the_measured_scale(gear_file, true_scale, want):
    e = _pending_entry(gear_file(GEAR))
    assert GF.is_pending(e) and e["pixel_um"] == PX and e["expected_scale_arcsec_px"] is None
    assert e["mirrored"] is False
    assert abs(GF.scale_hint(e) - (S_MAK * S_RED) ** 0.5) < 1e-3
    assert GF.scale_check(e, true_scale * 1.03, "the plate solve") is None
    assert e["setup"] == want and e["how"] == G.BY_SCALE_DONE and not GF.is_pending(e)
    assert e["scale_pick"]["chosen"] == want and e["scale_pick"]["runner_up"] and abs(e["scale_off"] - 0.03) < 1e-3
    assert e["focal_mm"] == pytest.approx(MAK if want == NAMES[0] else RED, abs=0.1)
    assert want in e["scale_pick_note"] and "runner-up" in e["scale_pick_note"]


def test_frames_settle_with_binning(gear_file):
    e = _pending_entry(gear_file(GEAR))
    assert GF.scale_check(e, S_RED * 2, "the plate solve", binned=2) is None and e["setup"] == NAMES[1]


def test_frames_take_the_nearest_on_a_tie(gear_file):
    e = _pending_entry(gear_file(GEAR))
    assert GF.scale_check(e, (S_MAK * S_RED) ** 0.5, "the plate solve") is None      # no pause
    assert not GF.is_pending(e) and e["setup"] == NAMES[0] and e["how"] == G.BY_SCALE_DONE
    assert e["scale_pick"]["tied"] and e["scale_pick"]["chosen"] == NAMES[0] and "taken on a tie" in e["scale_pick_note"]


def test_frames_still_pause_when_no_setup_is_near(gear_file):
    e = _pending_entry(gear_file(GEAR))
    msg = GF.scale_check(e, S_RED * 3, "the plate solve")
    assert msg and "within 35%" in msg and GF.is_pending(e)
    assert GF.pending_message({"setup": "Mak", "candidates": []}, "x") is None


def test_frames_take_the_first_listed_when_nothing_is_measured(gear_file):
    e = _pending_entry(gear_file(GEAR))
    assert GF.scale_check(e, None, "the comet's motion") is None         # nothing measured: no pause
    assert not GF.is_pending(e) and e["setup"] == NAMES[0] and e["how"] == G.BY_FIRST_LISTED
    assert e["scale_pick"]["chosen"] == NAMES[0] and e["scale_pick"]["first_listed"]
    assert "could not be measured" in e["scale_pick"]["why"] and "first listed" in e["scale_pick_note"]
    assert e["focal_mm"] == pytest.approx(MAK, abs=0.1) and e["expected_scale_arcsec_px"]
    again = dict(e)
    assert GF.pending_message(again, "later") is None and again == e      # settled: nothing changes


def test_frames_locked_wins_and_existing_checks_are_unchanged(gear_file):
    g = gear_file(_with(locked=NAMES[0]))
    s, how, mm, cands = GF.match_frames(g, Counter({("Canon EOS 20D", None): 20}))
    assert s.name == NAMES[0] and how == "camera locked" and cands == []
    e = dict(GF.setup_fields(s), mismatches=[])
    msg = GF.scale_check(e, S_RED, "the plate solve")                     # the reducer's scale: a mismatch,
    assert msg and "reducer or Barlow" in msg and e["setup"] == NAMES[0]  # the locked setup is not overruled
    assert "scale_pick" not in e


def test_frames_mixed_setup_and_candidates(gear_file):
    g = gear_file(GEAR)
    s, how, mm, cands = GF.match_frames(g, Counter({("Canon EOS 20D", None): 5, ("Canon EOS 20D", 200.0): 9}))
    assert s.name == "20D lens" and not cands and any("image scale" in m for m in mm)


# --------------------------------------------------------------------------- the lucky tools (lucky.gearcheck)
def _capture(g, choice="auto"):
    rec = {"camera_model": "Canon EOS 20D", "files": ["D:/Astrophotography/Moon/2026-05-26/IMG_0001.CR2"]}
    return LG.check_capture(g, rec, choice, False)


def test_a_fits_capture_s_focal_length_picks_the_telescope(gear_file):
    """A FITS capture (SharpCap, FireCapture) records the telescope's focal length as FOCALLEN: it
    settles which telescope setup took it, with no wait for the image scale and no mismatch (#55)."""
    g = gear_file(GEAR)
    base = {"camera_model": "Canon EOS 20D", "files": ["D:/Astrophotography/Moon/2026-05-26/moon.fits"]}
    info = LG.check_capture(g, dict(base, lens_focal_mm=RED), "auto", False)
    assert info["setup"] == NAMES[1] and info["how"] == G.BY_FOCAL and info["mismatches"] == []
    info = LG.check_capture(g, dict(base, lens_focal_mm=MAK), NAMES[1], False)    # the telescope's own: fits too
    assert info["mismatches"] == []
    info = LG.check_capture(g, dict(base, lens_focal_mm=500.0), NAMES[0], False)
    assert info["mismatches"] == ["its images have a focal length of 500 mm in their headers, but "
                                  f"'{NAMES[0]}' is a telescope setup of 1250 mm"]


def test_capture_waits_for_the_scale(gear_file):
    info = _capture(gear_file(GEAR))
    assert info["setup"] is None and info["mismatches"] == [] and LG.is_pending(info)
    assert info["how"] == G.BY_SCALE and info["pixel_um"] == PX and len(info["candidates"]) == 2
    assert LG.status(info) == "setup to be chosen by the image scale" and "among" in LG.summary(info)


@pytest.mark.parametrize("true_scale, want", [(S_MAK, NAMES[0]), (S_RED, NAMES[1])])
def test_capture_settles_by_the_scale(gear_file, true_scale, want):
    info = _capture(gear_file(GEAR))
    picked, msg = LG.settle_by_scale(info, true_scale * 0.97, "the Moon's disc")
    assert picked and msg is None and info["setup"] == want and info["how"] == G.BY_SCALE_DONE
    assert info["scale_pick"]["runner_up"] and info["expected_scale_arcsec_px"]


def test_capture_takes_the_nearest_on_a_tie_and_the_first_when_unmeasured(gear_file):
    info = _capture(gear_file(GEAR))
    picked, msg = LG.settle_by_scale(info, (S_MAK * S_RED) ** 0.5)       # a tie: the nearest, no pause
    assert picked and msg is None and not LG.is_pending(info) and info["setup"] == NAMES[0]
    assert info["scale_pick"]["tied"] and "taken on a tie" in info["scale_pick_note"]
    info = _capture(gear_file(GEAR))
    picked, msg = LG.settle_by_scale(info, S_RED * 3)                     # none near: still held
    assert not picked and msg and LG.is_pending(info) and "Gear tab" in msg
    info = _capture(gear_file(GEAR))
    assert LG.pending(info, "the disc could not be measured") is None     # not measured: the first listed
    assert not LG.is_pending(info) and info["setup"] == NAMES[0] and info["how"] == G.BY_FIRST_LISTED
    assert info["scale_pick"]["first_listed"] and "could not be measured" in info["scale_pick_note"]
    assert info["expected_scale_arcsec_px"] and LG.pending(info, "again") is None and info["how"] == G.BY_FIRST_LISTED


def test_capture_locked_and_named_setup_unchanged(gear_file):
    info = _capture(gear_file(_with(locked=NAMES[0])))
    assert info["setup"] == NAMES[0] and info["how"] == "camera locked" and "candidates" not in info
    assert "alternatives" not in info and LG.settle_by_scale(info, S_RED) == (False, None)   # never overruled
    assert info["setup"] == NAMES[0] and "unlock it in AstroProc" in LG.locked_hint(info)
    info = _capture(gear_file(GEAR), choice=NAMES[1])
    assert info["setup"] == NAMES[1] and info["how"] == "chosen for this run" and not LG.is_pending(info)
    assert LG.settle_by_scale(info, S_MAK) == (False, None)                # a setup named for the run stays
