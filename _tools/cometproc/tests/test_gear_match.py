"""cometproc takes the gear only from the shared gear file (astrocore.gear) and checks it against
the frames' EXIF and the measured image scale."""
import csv
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cometproc import gearcheck  # noqa: E402
from cometproc.config import IGNORED, load_config  # noqa: E402
from astrocore import gear as G  # noqa: E402


@pytest.fixture
def gear_file(tmp_path, monkeypatch):
    g = G.empty()
    g["cameras"] = [G.from_database("cameras", "Canon EOS 4000D"), G.from_database("cameras", "Canon EOS 20D")]
    g["optics"] = [G.from_database("optics", "Orion StarMax 90mm Maksutov-Cassegrain"),
                   {"name": "200 mm lens", "kind": "lens", "focal_mm": 200, "f_number": 2.8},
                   G.from_database("optics", "Canon EF-S 55-250mm f/4-5.6")]
    g["accessories"] = [{"name": "Reducer", "kind": "reducer", "factor": 0.64},
                        G.from_database("accessories", "Star diagonal (mirrors the image)")]
    g["setups"] = [{"name": "Mak", "camera": "Canon EOS 4000D", "optic": "Orion StarMax 90mm Maksutov-Cassegrain",
                    "locked": True},
                   {"name": "Mak reduced", "camera": "Canon EOS 4000D",
                    "optic": "Orion StarMax 90mm Maksutov-Cassegrain",
                    "accessories": ["Reducer", "Star diagonal (mirrors the image)"]},
                   {"name": "Lens", "camera": "Canon EOS 4000D", "optic": "200 mm lens"},
                   {"name": "Zoom", "camera": "Canon EOS 4000D", "optic": "Canon EF-S 55-250mm f/4-5.6"}]
    g["folders"] = {str(tmp_path / "comet" / "reduced"): "Mak reduced"}
    p = G.save(g, tmp_path / "astro_gear.json")
    monkeypatch.setenv("ASTRO_GEAR", str(p))
    return tmp_path


def night(tmp_path, rows, name="n") -> Path:
    out = tmp_path / "out" / name
    out.mkdir(parents=True)
    with open(out / "manifest.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["path", "camera", "focal_mm", "cls"])
        w.writeheader()
        for i, (cam, f, n) in enumerate(rows):
            for k in range(n):
                w.writerow({"path": f"/x/{i}_{k}.CR2", "camera": cam, "focal_mm": f, "cls": "light"})
    return out


def test_auto_match(gear_file):
    out = night(gear_file, [("Canon EOS 4000D", "", 10)])
    g = gearcheck.prepare(out, gear_file / "comet", "auto", False)
    assert g["setup"] == "Mak" and g["how"] == "camera locked" and g["focal_mm"] == 1250 and not g["mismatches"]
    assert g["pixel_um"] == pytest.approx(4.3) and g["expected_scale_arcsec_px"] == pytest.approx(0.7096, abs=1e-3)
    assert json.loads((out / "gear.json").read_text())["setup"] == "Mak"
    out = night(gear_file, [("Canon EOS 4000D", "", 10)], "r")
    g = gearcheck.prepare(out, gear_file / "comet" / "reduced", "auto", False)
    assert g["setup"] == "Mak reduced" and g["focal_mm"] == pytest.approx(800) and g["mirrored"]
    out = night(gear_file, [("Canon EOS 4000D", 135, 10)], "z")
    g = gearcheck.prepare(out, gear_file / "comet", "auto", False)
    assert g["setup"] == "Zoom" and g["focal_mm"] == 135 and not g["mismatches"]


def test_auto_mismatches(gear_file):
    out = night(gear_file, [("Canon EOS 20D", "", 4)])
    g = gearcheck.prepare(out, gear_file / "comet", "auto", False)
    assert g["setup"] is None and "no gear setup matches" in g["mismatches"][0]
    out = night(gear_file, [("Canon EOS 4000D", "", 6), ("Canon EOS 4000D", 200, 3)], "mix")
    g = gearcheck.prepare(out, gear_file / "comet", "auto", False)
    assert g["setup"] == "Mak" and "different setups" in g["mismatches"][0]


def test_chosen_setup_checks(gear_file):
    out = night(gear_file, [("Canon EOS 20D", 200, 5)])
    g = gearcheck.prepare(out, gear_file / "comet", "Mak", True)
    text = " | ".join(g["mismatches"])
    assert "from a Canon EOS 20D" in text and "telescope setup" in text and g["confirmed"]
    out = night(gear_file, [("Canon EOS 4000D", 300, 5)], "b")
    assert "but 'Lens''s lens is 200 mm" in gearcheck.prepare(out, None, "Lens", False)["mismatches"][0]
    out = night(gear_file, [("Canon EOS 4000D", "", 5)], "c")
    assert "no lens focal length" in gearcheck.prepare(out, None, "Lens", False)["mismatches"][0]
    out = night(gear_file, [("Canon EOS 4000D", "", 5)], "d")
    assert "no gear setup called" in gearcheck.prepare(out, None, "Nope", False)["mismatches"][0]


def test_scale_check(gear_file):
    out = night(gear_file, [("Canon EOS 4000D", "", 10)])
    g = gearcheck.prepare(out, gear_file / "comet", "auto", False)
    assert gearcheck.scale_check(g, 0.72, "the plate solve") is None
    msg = gearcheck.scale_check(g, 1.11, "the plate solve")
    assert "about 799 mm" in msg and g["implied_focal_mm"] == 799


def test_no_gear_file():
    out = Path(__import__("tempfile").mkdtemp())
    with open(out / "manifest.csv", "w", newline="") as fh:
        fh.write("path,camera,focal_mm,cls\n/x/a.CR2,Canon EOS 20D,200,light\n")
    g = gearcheck.prepare(out, None, "auto", False)
    assert g["setup"] is None and not g["mismatches"] and g["focal_mm"] == 200 and g["pixel_um"] == pytest.approx(6.42)


def test_old_gear_settings_ignored(tmp_path):
    p = tmp_path / "s.json"
    p.write_text(json.dumps({"camera": {"pixel_um": 5.0}, "optics": {"focal_mm": 1250, "mirrored": False}}))
    s = load_config(p)
    assert "camera" not in s and "optics" not in s
    assert "s.json: camera.pixel_um" in IGNORED and "s.json: optics.focal_mm" in IGNORED


def test_the_measured_scale_chooses_without_a_locked_setup(gear_file):
    """No locked setup among the 4000D's telescope setups: the inventory doesn't pause; locate's
    measured scale chooses the setup, or pauses listing them."""
    g = G.load()
    for s in g["setups"]:
        s.pop("locked", None)
    G.save(g, G.default_path())
    out = night(gear_file, [("Canon EOS 4000D", "", 30)])
    info = gearcheck.prepare(out, gear_file / "comet" / "plain", "auto", False)
    assert info["setup"] is None and info["mismatches"] == [] and len(info["candidates"]) == 2
    assert "image scale" in gearcheck.summary(info)
    reduced = G.resolve(g, "Mak reduced").scale_arcsec_px
    assert gearcheck.scale_check(info, reduced * 1.02, "the plate solve") is None
    assert info["setup"] == "Mak reduced" and info["how"] == G.BY_SCALE_DONE and info["mirrored"] is True
    assert gearcheck.read(out)["setup"] is None                    # the cli writes it after locate
    info = gearcheck.prepare(out, gear_file / "comet" / "plain", "auto", False)
    assert gearcheck.scale_check(info, None, "the comet's motion and JPL Horizons") is None
    assert info["how"] == G.BY_FIRST_LISTED and info["setup"] == info["scale_pick"]["chosen"]     # not measured:
    assert info["scale_pick"]["first_listed"] and not gearcheck.GF.is_pending(info)             # the first listed
    # a folder assigned a setup still wins
    info = gearcheck.prepare(out, gear_file / "comet" / "reduced", "auto", False)
    assert info["setup"] == "Mak reduced" and info["how"] == "folder"
