import importlib.util
import json
import sys
from pathlib import Path

import pytest

from astrocore import gear


def _mine():
    g = gear.empty()
    g["cameras"] = [gear.from_database("cameras", "Canon EOS 4000D"), gear.from_database("cameras", "Canon EOS 20D")]
    g["optics"] = [gear.from_database("optics", "Orion StarMax 90mm Maksutov-Cassegrain"),
                   {"name": "200 mm lens", "kind": "lens", "focal_mm": 200, "f_number": 2.8},
                   gear.from_database("optics", "Canon EF-S 55-250mm f/4-5.6")]
    g["accessories"] = [{"name": "Reducer 0.64x", "kind": "reducer", "factor": 0.64}]
    g["mounts"] = [gear.from_database("mounts", "Sky-Watcher EQ6-R Pro"),
                   gear.from_database("mounts", "Fixed tripod (no tracking)")]
    g["setups"] = [
        {"name": "Mak", "camera": "Canon EOS 4000D", "optic": "Orion StarMax 90mm Maksutov-Cassegrain",
         "mount": "Sky-Watcher EQ6-R Pro", "locked": True},
        {"name": "Mak reduced", "camera": "Canon EOS 4000D", "optic": "Orion StarMax 90mm Maksutov-Cassegrain",
         "accessories": ["Reducer 0.64x"], "mount": "Sky-Watcher EQ6-R Pro"},
        {"name": "200 lens", "camera": "Canon EOS 4000D", "optic": "200 mm lens", "mount": "Fixed tripod (no tracking)"},
        {"name": "zoom", "camera": "Canon EOS 4000D", "optic": "Canon EF-S 55-250mm f/4-5.6"},
        {"name": "20D lens", "camera": "Canon EOS 20D", "optic": "200 mm lens"},
    ]
    return g


def test_database_has_sources():
    db = gear.database()
    for part in gear.PARTS:
        assert db[part], part
        for e in db[part]:
            assert e.get("source"), e["name"]
    c = gear.database_camera("Canon EOS 4000D")
    assert c["sensor_mm"] == [22.3, 14.9] and c["pixels"] == [5184, 3456]
    assert gear.database_camera("ZWO ASI2600MC Pro")["pixel_um"] == 3.76
    assert gear.find("cameras", "asi 533")


def test_resolve_numbers():
    g = _mine()
    assert gear.validate(g) == []
    s = gear.resolve(g, "Mak")
    assert s.focal_mm == 1250 and s.aperture_mm == 90 and abs(s.f_ratio - 13.89) < 0.01
    assert abs(s.scale_arcsec_px - 206.265 * 4.3 / 1250) < 1e-6
    assert s.tracking is True
    w, h = s.field_deg
    assert abs(w - 1.022) < 0.01 and abs(h - 0.683) < 0.01
    r = gear.resolve(g, "Mak reduced")
    assert r.focal_mm == pytest.approx(800) and r.native_focal_mm == 1250
    assert gear.resolve(g, "200 lens").tracking is False
    assert gear.resolve(g, "200 lens").aperture_mm == pytest.approx(200 / 2.8)


def test_match_rules(tmp_path):
    g = _mine()
    m = gear.match(g, "Canon EOS 4000D", None)
    assert m.setup.name == "Mak" and m.how == "camera locked"
    m = gear.match(g, "Canon EOS 4000D", 200.0)
    assert m.setup.name == "200 lens" and m.how == "lens focal length"
    m = gear.match(g, "Canon EOS 4000D", 135.0)          # inside the zoom's range
    assert m.setup.name == "zoom" and m.setup.focal_mm == 135
    assert gear.match(g, "Canon EOS 4000D", 600.0) is None
    assert gear.match(g, "Canon EOS 20D", None) is None   # no telescope setup for the 20D
    assert gear.match(g, "NIKON D5300", None) is None
    assert gear.match(g, "canon eos rebel t100", 200).setup.name == "200 lens"   # EXIF alias
    g["folders"] = {r"D:\Astrophotography\M42": "Mak reduced"}
    m = gear.match(g, "Canon EOS 4000D", None, r"d:\astrophotography\M42\2026-01-05\raw")
    assert m.setup.name == "Mak reduced" and m.how == "folder"


def test_a_header_focal_length_matches_a_telescope_setup():
    """FITS FOCALLEN (NINA, ASIAIR, SharpCap) is the telescope's focal length, with or without its
    reducer or Barlow: it matches a telescope setup that fits it, not only lens setups (#55)."""
    g = _mine()
    m = gear.match(g, "Canon EOS 4000D", 1250.0)
    assert m.setup.name == "Mak" and m.how == gear.BY_FOCAL
    m = gear.match(g, "Canon EOS 4000D", 812.0)             # the reducer's 800 mm, 1.5 % off
    assert m.setup.name == "Mak reduced" and m.how == gear.BY_FOCAL   # though "Mak" is locked
    assert gear.match(g, "Canon EOS 4000D", 200.0).setup.name == "200 lens"   # a lens setup first
    assert gear.match(g, "Canon EOS 4000D", 600.0) is None   # fits nothing: maybe a lens; the lock doesn't force it
    # the telescope's own focal length, written without the reducer: the effective one is preferred, ...
    g["setups"][0]["locked"] = False
    assert gear.match(g, "Canon EOS 4000D", 1250.0).setup.name == "Mak"
    # ... with only reduced and Barlowed setups, it fits both: the image scale chooses, unless one is locked
    g["accessories"].append({"name": "Barlow 2x", "kind": "barlow", "factor": 2.0})
    g["setups"][0]["accessories"] = ["Barlow 2x"]
    m = gear.match(g, "Canon EOS 4000D", 1250.0)
    assert m.by_scale and {c.name for c in m.candidates} == {"Mak", "Mak reduced"}
    g["setups"][1]["locked"] = True
    m = gear.match(g, "Canon EOS 4000D", 1250.0)
    assert m.setup.name == "Mak reduced" and m.how == gear.BY_FOCAL
    assert gear.match(g, "Canon EOS 4000D", 2500.0).setup.name == "Mak"     # the Barlow's effective 2500 mm


def test_scope_focal_mismatch_says_what_the_setup_is():
    g = _mine()
    mak, red = gear.resolve(g, "Mak"), gear.resolve(g, "Mak reduced")
    assert gear.scope_focal_mismatch(mak, 1260.0) is None
    assert gear.scope_focal_mismatch(mak, 600.0, one=True).startswith("a focal length of 600 mm in its header, ")
    assert gear.scope_focal_mismatch(red, 805.0) is None and gear.scope_focal_mismatch(red, 1250.0) is None
    assert gear.scope_focal_mismatch(mak, 600.0) == \
        "a focal length of 600 mm in their headers, but 'Mak' is a telescope setup of 1250 mm"
    assert gear.scope_focal_mismatch(red, 600.0) == ("a focal length of 600 mm in their headers, but 'Mak reduced' "
                                                     "is a telescope setup of 800 mm, 1250 mm without its accessories")


def test_validate_and_save(tmp_path):
    g = _mine()
    g["setups"].append({"name": "Mak", "camera": "nope", "optic": "Orion StarMax 90mm Maksutov-Cassegrain"})
    g["setups"][1]["locked"] = True
    probs = " | ".join(gear.validate(g))
    assert "used twice" in probs and "not in your cameras" in probs and "only one setup" in probs
    with pytest.raises(ValueError):
        gear.save(g, tmp_path / "g.json")
    g = _mine()
    p = gear.save(g, tmp_path / "g.json")
    back = gear.load(p)
    assert [s["name"] for s in back["setups"]] == [s["name"] for s in g["setups"]]
    assert gear.load(tmp_path / "missing.json") == gear.empty()
    (tmp_path / "bad.json").write_text("{", encoding="utf-8")
    with pytest.raises(ValueError):
        gear.load(tmp_path / "bad.json")


def test_default_path(monkeypatch, tmp_path):
    monkeypatch.setenv("ASTRO_GEAR", str(tmp_path / "x.json"))
    assert gear.default_path() == tmp_path / "x.json"
    monkeypatch.delenv("ASTRO_GEAR")
    assert gear.default_path().name == gear.FILE_NAME
    assert (gear.default_path().parent / "astrocore" / "astrocore" / "gear.py").is_file()


def test_loads_standalone(tmp_path):
    """AstroProc loads gear.py straight from its file, outside the astrocore package."""
    spec = importlib.util.spec_from_file_location("gear_alone", gear.__file__)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["gear_alone"] = mod          # dataclasses look the module up while it loads
    spec.loader.exec_module(mod)
    assert mod.database()["cameras"]
    p = mod.save(_mine(), tmp_path / "g.json")
    assert json.loads(Path(p).read_text())["setups"]


def test_old_default_key_is_read_as_locked_and_rewritten(tmp_path):
    """Older gear files say "default": true: still a locked setup, saved as "locked"."""
    g = _mine()
    for s in g["setups"]:
        s.pop("locked", None)
    g["setups"][0]["default"] = True
    g["setups"][1]["default"] = False
    p = tmp_path / "old.json"
    p.write_text(json.dumps(g), encoding="utf-8")
    loaded = gear.load(p)
    assert loaded["setups"][0].get("locked") is True and all("default" not in s for s in loaded["setups"])
    assert "locked" not in loaded["setups"][1]
    m = gear.match(loaded, "Canon EOS 4000D", None)
    assert m.setup.name == "Mak" and m.how == gear.LOCKED == "camera locked"
    assert gear.match(g, "Canon EOS 4000D", None).how == gear.LOCKED          # an unnormalised dict too
    gear.save(loaded, p)
    saved = json.loads(p.read_text(encoding="utf-8"))
    assert saved["setups"][0]["locked"] is True and all("default" not in s for s in saved["setups"])


def test_two_locked_setups_for_one_camera_are_a_problem():
    g = _mine()
    g["setups"][1]["locked"] = True
    assert any("only one setup can be locked" in x for x in gear.validate(g))
    g["setups"][1].pop("locked")
    g["setups"][1]["default"] = True            # the old key counts too
    assert any("only one setup can be locked" in x for x in gear.validate(g))
