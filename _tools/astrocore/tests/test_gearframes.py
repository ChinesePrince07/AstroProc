"""astrocore.gearframes: the gear check's steps shared by deepskyproc, cometproc and eclipseproc."""
import json
import sys
from collections import Counter
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from astrocore import gearframes as GF  # noqa: E402

GEAR = {"version": 1, "cameras": [
    {"name": "Canon EOS 4000D", "kind": "dslr", "exif": ["Canon EOS 4000D"], "pixel_um": 4.29, "pixels": [6000, 4000]}],
    "optics": [{"name": "Mak 1250", "kind": "telescope", "focal_mm": 1250, "aperture_mm": 90},
               {"name": "Zoom 70-300", "kind": "lens", "focal_min_mm": 70, "focal_max_mm": 300, "aperture_mm": 60}],
    "accessories": [{"name": "reducer", "kind": "reducer", "factor": 0.64}],
    "setups": [{"name": "Mak", "camera": "Canon EOS 4000D", "optic": "Mak 1250", "accessories": ["reducer"], "locked": True},
               {"name": "Zoom", "camera": "Canon EOS 4000D", "optic": "Zoom 70-300"}]}


@pytest.fixture
def gear(tmp_path, monkeypatch):
    p = tmp_path / "gear.json"
    p.write_text(json.dumps(GEAR))
    monkeypatch.setenv("ASTRO_GEAR", str(p))
    g, err = GF.load_gear()
    assert err is None
    return g


def test_match_and_zoom_median_weighted(gear):
    combos = Counter({("Canon EOS 4000D", 180.0): 6, ("Canon EOS 4000D", 200.0): 1, ("Canon EOS 4000D", 210.0): 1})
    s, how, mm, _c = GF.match_frames(gear, combos)
    assert s.name == "Zoom" and mm == []
    GF.set_zoom(s, combos)
    assert GF.setup_fields(s)["focal_mm"] == 180.0          # 6 of 8 frames at 180 mm


def test_mixed_frames_and_grammar(gear):
    combos = Counter({("Canon EOS 4000D", None): 5, ("Nikon D5300", None): 1})
    s, how, mm, _c = GF.match_frames(gear, combos, whole="session")
    assert s.name == "Mak" and how
    assert any("1 frame (Nikon D5300" in m for m in mm)
    assert GF.chosen_disagreements(s, combos) == ["1 frame is from a Nikon D5300, but 'Mak' uses the Canon EOS 4000D"]
    s2, why = GF.resolve_choice(gear, "Nope")
    assert s2 is None and "your setups: Mak, Zoom" in why


def test_scale_check_and_no_setup():
    e = {"setup": "Mak", "pixel_um": 4.29, "focal_mm": 800.0, "expected_scale_arcsec_px": 1.106}
    assert GF.scale_check(e, 1.12, "the plate solve") is None and e["implied_focal_mm"] == 790
    msg = GF.scale_check(e, 1.6, "the plate solve")
    assert "45% coarser" in msg and "about 553 mm" in msg
    blank = {"pixel_um": 4.29}
    assert GF.scale_check(blank, 1.2, "x", record_without_expected=False) is None and "measured_from" not in blank
    ns = GF.no_setup_fields(Counter({("Canon EOS 4000D", 300.0): 3}))
    assert ns["focal_mm"] == 300.0 and ns["expected_scale_arcsec_px"] == pytest.approx(206.265 * ns["pixel_um"] / 300, abs=1e-4)


def test_drift_and_files(tmp_path):
    p5, p95, d = GF.drift([1.0] * 18 + [1.05, 1.1])
    assert p5 == 1.0 and d > 0.01
    GF.write(tmp_path, {"a": float("nan")})
    assert GF.read(tmp_path) == {"a": None} and GF.read(tmp_path / "none") == {}
