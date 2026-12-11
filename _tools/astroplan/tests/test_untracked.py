"""astroplan untracked: the 500 and NPF rules for an untracked (fixed-tripod) exposure.

The numbers are checked against the two published formulas by hand: the 500 rule is 500 / focal
length, and the NPF rule is (35 x N + 30 x p) / f divided by cos(declination)."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import astroplan  # noqa: E402,F401  (finds astrocore)
from astroplan import untracked as U  # noqa: E402
from astroplan.cli import main  # noqa: E402


# ---- the rules --------------------------------------------------------------------------------

def test_five_hundred_is_500_over_the_focal_length():
    assert U.five_hundred(24) == pytest.approx(20.8333, abs=1e-4)
    assert U.five_hundred(200) == pytest.approx(2.5)


def test_npf_matches_the_worked_example():
    """A 24 mm f/2.8 lens on a 4.3 um camera: (35 x 2.8 + 30 x 4.3) / 24 = 9.458 s at the equator."""
    assert U.npf(24, 2.8, 4.3) == pytest.approx(9.4583, abs=1e-4)
    assert U.npf(200, 2.8, 4.3) == pytest.approx((35 * 2.8 + 30 * 4.3) / 200)


def test_npf_at_a_declination_divides_by_cos():
    equator = U.npf(200, 4.0, 3.76, 0.0)
    assert U.npf(200, 4.0, 3.76, 60.0) == pytest.approx(equator * 2, rel=1e-9)      # cos 60 = 0.5
    assert U.npf(200, 4.0, 3.76, -60.0) == pytest.approx(equator * 2, rel=1e-9)     # south of the equator too
    assert U.npf(200, 4.0, 3.76, 0.0) < U.npf(200, 4.0, 3.76, 30.0)


def test_exposures_gives_both_rules():
    got = U.exposures(24, 2.8, 4.3, 30.0)
    assert got["five_hundred_s"] == pytest.approx(500 / 24)
    assert got["npf_s"] == pytest.approx((35 * 2.8 + 30 * 4.3) / 24 / 0.8660254, rel=1e-6)
    assert got["declination_deg"] == 30.0


@pytest.mark.parametrize("args,message", [
    ((0, 2.8, 4.3), "focal length must be a number above 0"),
    ((24, 0, 4.3), "f-number must be a number above 0"),
    ((24, 2.8, -1), "pixel pitch must be a number above 0"),
    ((24, 2.8, 4.3, 91), "not between -90 and 90"),
    ((24, 2.8, 4.3, 90), "no finite answer"),
])
def test_bad_numbers_are_refused(args, message):
    with pytest.raises(ValueError, match=message):
        U.npf(*args)


# ---- the command ------------------------------------------------------------------------------

def test_cli_prints_both_rules(capsys):
    assert main(["untracked", "--focal", "24", "--fnumber", "2.8", "--pixel-um", "4.3"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "24 mm, f/2.8, 4.3 um pixels, the celestial equator (the worst case)"
    assert out[1] == "  500 rule: 20.8 s"
    assert out[2] == "  NPF rule: 9.5 s"


def test_cli_json_puts_the_two_exposures_in_the_events_and_the_text_on_stderr(capsys):
    assert main(["untracked", "--focal", "24", "--fnumber", "2.8", "--pixel-um", "4.3", "--json"]) == 0
    cap = capsys.readouterr()
    events = [json.loads(line) for line in cap.out.splitlines()]
    assert [e["event"] for e in events] == ["run_start", "run_done"]
    assert events[1]["outputs"]["five_hundred_s"] == pytest.approx(500 / 24)
    assert events[1]["outputs"]["npf_s"] == pytest.approx((35 * 2.8 + 30 * 4.3) / 24)
    assert "500 rule: 20.8 s" in cap.err


def test_cli_takes_a_gear_setup(capsys):
    """'Mak' in the test gear file: 1250 mm at an aperture of 90 mm (f/13.9), Canon EOS 4000D at 4.3 um."""
    assert main(["untracked", "--setup", "mak"]) == 0                       # the name is not case sensitive
    out = capsys.readouterr().out.splitlines()
    f_number = 1250 / 90
    assert out[0] == f"Mak: 1250 mm, f/{f_number:.1f}, 4.3 um pixels, the celestial equator (the worst case)"
    assert out[1] == f"  500 rule: {500 / 1250:.1f} s"
    assert out[2] == f"  NPF rule: {U.npf(1250, f_number, 4.3):.1f} s"


def test_cli_takes_the_camera_pixel_pitch(capsys):
    """The pixel pitch comes from the camera in the gear file, not a default: a 3.76 um camera."""
    from conftest import set_gear
    set_gear([("Refractor", "ZWO ASI533MC Pro", 400, 80)])
    assert main(["untracked", "--setup", "Refractor"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "Refractor: 400 mm, f/5.0, 3.76 um pixels, the celestial equator (the worst case)"
    assert out[2] == f"  NPF rule: {U.npf(400, 5.0, 3.76):.1f} s"


def test_cli_uses_the_reduced_focal_length(tmp_path, monkeypatch, capsys):
    """A 0.7x reducer on a 1000 mm f/10 scope makes it 700 mm at f/7: both numbers come from the
    setup, so the NPF rule has to see the reduced focal length, not the optic's own."""
    from astrocore import gear as G
    path = tmp_path / "reducer_gear.json"
    g = G.empty()
    g["cameras"] = [{"name": "Cam", "kind": "dslr", "pixel_um": 4.3, "sensor_mm": [22.3, 14.9]}]
    g["optics"] = [{"name": "Scope", "kind": "telescope", "focal_mm": 1000, "aperture_mm": 100}]
    g["accessories"] = [{"name": "0.7x reducer", "kind": "reducer", "factor": 0.7}]
    g["setups"] = [{"name": "Scope + reducer", "camera": "Cam", "optic": "Scope",
                    "accessories": ["0.7x reducer"]}]
    G.save(g, path)
    monkeypatch.setenv("ASTRO_GEAR", str(path))
    assert main(["untracked", "--setup", "Scope + reducer"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "Scope + reducer: 700 mm, f/7.0, 4.3 um pixels, the celestial equator (the worst case)"
    assert out[1] == f"  500 rule: {500 / 700:.1f} s"
    assert out[2] == f"  NPF rule: {U.npf(700, 7.0, 4.3):.1f} s"


def test_cli_declination(capsys):
    assert main(["untracked", "--focal", "200", "--fnumber", "2.8", "--pixel-um", "4.3", "--dec", "60"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0].endswith("declination 60 deg")
    assert out[2] == f"  NPF rule: {U.npf(200, 2.8, 4.3, 60.0):.1f} s"


def test_cli_errors(capsys):
    # the three numbers, or a setup: not both, and not a gap
    assert main(["untracked", "--setup", "Mak", "--focal", "24"]) == 2
    assert "drop --focal" in capsys.readouterr().err
    assert main(["untracked", "--focal", "24", "--fnumber", "2.8"]) == 2
    assert "all three of --focal" in capsys.readouterr().err
    # a setup that is not in the gear file, named with the ones that are
    assert main(["untracked", "--setup", "Nope"]) == 2
    err = capsys.readouterr().err
    assert "no setup 'Nope'" in err and "'Mak'" in err
    # a lens setup has no aperture, so no f-number: say what to do about it
    assert main(["untracked", "--setup", "200 mm lens"]) == 2
    assert "--fnumber" in capsys.readouterr().err
    # and a declination outside the sky
    assert main(["untracked", "--focal", "24", "--fnumber", "2.8", "--pixel-um", "4.3", "--dec", "95"]) == 2
    assert "not between -90 and 90" in capsys.readouterr().err
