"""Filters, a filter wheel and an ADC in the shared gear file."""
import json

import pytest

from astrocore import gear


def _g():
    g = gear.empty()
    g["cameras"] = [gear.from_database("cameras", "Canon EOS 4000D"),
                    {"name": "Mono cam", "kind": "astro", "pixel_um": 3.75, "sensor_mm": [11.3, 7.1],
                     "pixels": [3008, 1880], "colour": False}]
    g["optics"] = [gear.from_database("optics", "Orion StarMax 90mm Maksutov-Cassegrain")]
    g["accessories"] = [gear.from_database("accessories", 'ZWO ADC 1.25" (atmospheric dispersion corrector)'),
                        {"name": "Barlow 2x", "kind": "barlow", "factor": 2.0}]
    names = ["Baader AstroSolar Safety Film OD 5.0", 'Baader Solar Continuum 1.25" (540 nm, 7.5 nm)',
             'Antlia CaK 3 nm 1.25"', 'Baader UV/IR-Cut / L 1.25"', 'Baader CMOS R 1.25"',
             'Baader CMOS G 1.25"', 'Baader CMOS B 1.25"', 'Baader IR-Pass 685 nm 1.25"',
             'Baader ND 0.9 (12.5 %) 1.25"', "Baader Polarization Filter 1.25\"", "DayStar Quark (Chromosphere)"]
    g["filters"] = [gear.from_database("filters", n) for n in names]
    assert all(g["filters"]), [n for n, f in zip(names, g["filters"], strict=True) if not f]
    g["setups"] = [
        {"name": "Sun white light", "camera": "Canon EOS 4000D", "optic": g["optics"][0]["name"],
         "filters": ["Baader AstroSolar Safety Film OD 5.0"]},
        {"name": "Sun continuum", "camera": "Mono cam", "optic": g["optics"][0]["name"],
         "filters": ["Baader AstroSolar Safety Film OD 5.0", 'Baader Solar Continuum 1.25" (540 nm, 7.5 nm)']},
        {"name": "Sun CaK", "camera": "Mono cam", "optic": g["optics"][0]["name"], "filters": ['Antlia CaK 3 nm 1.25"']},
        {"name": "Moon wheel", "camera": "Mono cam", "optic": g["optics"][0]["name"],
         "accessories": ["ZWO ADC 1.25\" (atmospheric dispersion corrector)"],
         "wheel": ['Baader UV/IR-Cut / L 1.25"', 'Baader CMOS R 1.25"', 'Baader CMOS G 1.25"',
                   'Baader CMOS B 1.25"', 'Baader IR-Pass 685 nm 1.25"']},
        {"name": "Moon ND", "camera": "Canon EOS 4000D", "optic": g["optics"][0]["name"],
         "filters": ['Baader ND 0.9 (12.5 %) 1.25"', 'Baader Polarization Filter 1.25"']},
        {"name": "Bare", "camera": "Canon EOS 4000D", "optic": g["optics"][0]["name"]},
    ]
    return g


def test_database_filters_are_valid_and_sourced():
    db = gear.database()["filters"]
    assert len(db) >= 15
    for f in db:
        assert f["source"].startswith("http"), f["name"]
        assert gear.check_filter(f) == [], (f["name"], gear.check_filter(f))
        assert f["kind"] in gear.FILTER_KINDS
    kinds = {f["kind"] for f in db}
    assert {"white-light", "continuum", "h-alpha", "ca-k", "nd", "polarizer", "ir-pass", "uv-ir-cut",
            "colour", "light-pollution"} <= kinds
    assert gear.find("filters", "solar continuum")
    adc = [a for a in gear.database()["accessories"] if a["kind"] == "adc"]
    assert adc and adc[0]["factor"] == 1.0 and adc[0]["source"]


def test_whole_file_validates_and_round_trips(tmp_path):
    g = _g()
    assert gear.validate(g) == []
    p = gear.save(g, tmp_path / "g.json")
    back = gear.load(p)
    assert [f["name"] for f in back["filters"]] == [f["name"] for f in g["filters"]]
    assert back["setups"][1]["filters"] == g["setups"][1]["filters"]
    assert back["setups"][3]["wheel"] == g["setups"][3]["wheel"]


def test_old_file_without_filters_still_loads(tmp_path):
    p = tmp_path / "old.json"
    p.write_text(json.dumps({"version": 1, "cameras": [], "optics": [], "accessories": [], "mounts": [],
                             "setups": [], "folders": {}}), encoding="utf-8")
    g = gear.load(p)
    assert g["filters"] == [] and gear.validate(g) == []


def test_light_transmission_and_solar_flags():
    g = _g()
    wl = gear.resolve(g, "Sun white light")
    assert wl.light == "white-light" and wl.solar_filter and not wl.continuum
    assert wl.transmission == pytest.approx(1e-5)
    assert wl.bandpass_nm is None
    cont = gear.resolve(g, "Sun continuum")
    assert cont.light == "white-light" and cont.solar_filter and cont.continuum
    lo, hi = cont.bandpass_nm
    assert (lo, hi) == pytest.approx((536.25, 543.75))
    cak = gear.resolve(g, "Sun CaK")
    assert cak.light == "ca-k" and cak.solar_filter and cak.transmission is None
    assert gear.filter_centre_nm(cak.filters[0]) == 393.3
    nd = gear.resolve(g, "Moon ND")
    assert nd.light is None and not nd.solar_filter
    assert nd.transmission == pytest.approx(0.125)       # the polariser gives no number and is left out
    bare = gear.resolve(g, "Bare")
    assert bare.light is None and bare.transmission is None and bare.filters == [] and bare.wheel == []
    d = wl.to_dict()
    assert d["filters"] == ["Baader AstroSolar Safety Film OD 5.0"] and d["light"] == "white-light"
    assert d["solar_filter"] is True and d["adc"] is False
    assert "filter Baader AstroSolar" in wl.describe()


def test_default_centres_and_od_from_transmission():
    assert gear.filter_centre_nm({"kind": "h-alpha"}) == pytest.approx(656.28)
    assert gear.filter_centre_nm({"kind": "ca-k"}) == pytest.approx(393.37)
    assert gear.filter_centre_nm({"kind": "colour", "range_nm": [400, 510]}) == 455
    assert gear.filter_centre_nm({"kind": "ir-pass", "range_nm": [685, None]}) is None
    assert gear.filter_od({"transmission": 0.125}) == pytest.approx(0.903, abs=0.001)
    assert gear.filter_transmission({"od": 3.8}) == pytest.approx(10 ** -3.8)
    assert gear.filter_band_nm({"range_nm": [685, None]}) == (685.0, None)
    assert gear.filter_band_nm({"kind": "ca-k", "bandwidth_nm": 3}) == pytest.approx((391.87, 394.87))
    assert gear.filter_band_nm({"kind": "nd"}) is None


def test_ir_pass_and_colour_overlap():
    g = _g()
    g["setups"].append({"name": "IR + cut", "camera": "Mono cam", "optic": g["optics"][0]["name"],
                        "filters": ['Baader IR-Pass 685 nm 1.25"', 'Baader UV/IR-Cut / L 1.25"']})
    s = gear.resolve(g, "IR + cut")
    assert s.light == "ir-pass"
    assert s.bandpass_nm is None                             # 685+ nm and 420-685 nm do not overlap
    r = gear.resolve({**g, "setups": [{"name": "R", "camera": "Mono cam", "optic": g["optics"][0]["name"],
                                       "filters": ['Baader CMOS R 1.25"']}]}, "R")
    assert r.light == "colour" and r.band == "R" and r.bandpass_nm == (595.0, 690.0)


def test_wheel_picks_by_header_text():
    g = _g()
    s = gear.resolve(g, "Moon wheel")
    assert s.light is None and s.wheel and s.filters == []
    for text, band in (("R", "R"), ("r", "R"), ("Baader CMOS G 1.25\"", "G"), (" b ", "B"), ("L", "L")):
        w = s.with_wheel_filter(text)
        assert w is not None and w.band == band and w.wheel == [], text
        assert s.wheel and s.filters == []                   # the original is untouched
    assert s.with_wheel_filter("Ha") is None
    assert s.with_wheel_filter("") is None
    assert s.with_wheel_filter("Baader IR-Pass 685 nm 1.25\"").light == "ir-pass"
    # fits names in the entry also match
    g["filters"][7]["fits"] = ["IR685"]
    assert gear.resolve(g, "Moon wheel").with_wheel_filter("ir685").light == "ir-pass"


def test_adc_and_accessory_kinds():
    g = _g()
    s = gear.resolve(g, "Moon wheel")
    assert s.adc and s.focal_mm == pytest.approx(1250)       # the ADC changes no focal length
    assert not gear.resolve(g, "Bare").adc
    for k in ("adc", "filter_wheel", "extension"):
        assert k in gear.ACCESSORY_KINDS


def test_a_filter_can_mirror_like_a_diagonal():
    g = _g()
    g["filters"].append({"name": "Wedge", "kind": "white-light", "medium": "herschel wedge", "od": 3.0,
                         "mirrors": True})
    g["setups"].append({"name": "Wedge setup", "camera": "Canon EOS 4000D", "optic": g["optics"][0]["name"],
                        "filters": ["Wedge"]})
    assert gear.resolve(g, "Wedge setup").mirrored is True
    assert gear.resolve(g, "Sun white light").mirrored is False


def test_validation_problems():
    g = _g()
    g["filters"] += [
        {"name": "bad kind", "kind": "rose-tinted"},
        {"name": "bad od", "kind": "nd", "od": -1},
        {"name": "bad t", "kind": "nd", "transmission": 1.5},
        {"name": "disagree", "kind": "nd", "od": 3, "transmission": 0.5},
        {"name": "bad range", "kind": "colour", "band": "R", "range_nm": [700, 600]},
        {"name": "bad band", "kind": "colour", "band": "X"},
        {"name": "bad medium", "kind": "white-light", "medium": "glitter"},
        {"name": "bad bw", "kind": "narrowband", "centre_nm": 656, "bandwidth_nm": 0},
        {"name": "Antlia CaK 3 nm 1.25\"", "kind": "ca-k"},
    ]
    g["setups"] += [
        {"name": "ghost", "camera": "Mono cam", "optic": g["optics"][0]["name"], "filters": ["nope"], "wheel": ["nada"]},
        {"name": "both", "camera": "Mono cam", "optic": g["optics"][0]["name"],
         "filters": ['Baader CMOS R 1.25"'], "wheel": ['Baader CMOS R 1.25"']},
    ]
    text = "; ".join(gear.validate(g))
    for needle in ("bad kind: kind must be", "bad od: the optical density", "bad t: transmission",
                   "disagree: od 3 and transmission 0.5 disagree", "bad range: range_nm", "bad band: a colour",
                   "bad medium: medium must", "bad bw: bandwidth_nm", "filters: the name Antlia CaK",
                   "setup ghost: filters entry 'nope' is not in your filters",
                   "setup ghost: filter wheel entry 'nada' is not in your filters",
                   "setup both: Baader CMOS R 1.25\" cannot be both"):
        assert needle in text, (needle, text)
    with pytest.raises(ValueError):
        gear.save(g, "/tmp/never_written_gear.json")
