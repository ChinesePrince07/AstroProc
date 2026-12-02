"""Unit tests of references and the per-capture fit: the look's numbers (look.py), learning a
reference from a stack and a hand-made result (reference.py, `planetproc fit`), and steering a capture
towards a reference (post.adapt_to_reference). `python -m pytest tests` or `python tests/test_reference.py`."""
from __future__ import annotations

import io
import json
import sys
import tempfile
from contextlib import redirect_stdout
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from planetproc import cli, config, look, post, reference  # noqa: E402
from astrocore.lucky import sources  # noqa: E402
from astrocore.lucky.imgutil import to_lum, to_uint16  # noqa: E402
from test_post import _planet  # noqa: E402

HAND = {"strength": 2.4, "cut": 0.8, "chroma_strength": 2.9, "chroma_cut": 0.69, "black": 0.3,
        "brightness": 0.55, "wb_target": [1.05, 1.0, 0.9]}


def _cfg(**over):
    return config.load_config(None, {"post": over} if over else None)


def _hand_made(stack, params=HAND):
    """What 'someone' made of the stack: planetproc's own finish with known settings."""
    cfg = _cfg(reference="none")
    out, _ = post.process(stack, None, config.planet_profile(cfg, "Jupiter"), cfg, 1.0, lambda *a: None,
                          False, "Jupiter", dict(params), True)
    return out


def _write(path, img):
    sources.imwrite(Path(path), to_uint16(np.clip(img, 0, 1)))


def test_look_numbers_do_not_depend_on_sampling_or_brightness():
    img, _ = _planet(noise=0.0005)
    lum = to_lum(img)
    mask = post.disc_mask(lum, rel=0.12, dilate=0)
    geo = post.geometry(lum, mask)
    a = look.metrics(lum, geo["look"], geo["diameter"])
    assert a and {"coarse", "detail", "fine", "grain"} <= set(a)
    b = look.metrics(3.0 * lum, geo["look"], geo["diameter"])            # brighter: the same look
    assert all(abs(a[k] - b[k]) < 1e-3 * a[k] for k in a)
    big = cv2.resize(lum, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)   # sampled twice as finely
    gb = post.geometry(big, post.disc_mask(big, rel=0.12, dilate=0))
    c = look.metrics(big, gb["look"], gb["diameter"])
    assert all(abs(a[k] - c[k]) < 0.12 * a[k] for k in a), (a, c)
    sharp = post.radial_filter(lum, post.sharpen_transfer(geo["sigma"], 1.5, 0.75))
    d = look.metrics(sharp, geo["look"], geo["diameter"])
    assert d["fine"] > 1.3 * a["fine"] and d["detail"] > 1.2 * a["detail"]   # sharpening raises them
    assert look.metrics(lum[:20, :20], np.ones((20, 20), bool), 20) is None  # too small to measure


def test_solve_finds_the_value_and_respects_the_ends():
    x, fx, n = look.solve(lambda v: v ** 2, 9.0, 0.5, 10.0)
    assert abs(x - 3.0) < 0.1 and n < 20
    assert look.solve(lambda v: v ** 2, 1000.0, 0.5, 10.0)[0] == 10.0
    assert look.solve(lambda v: v ** 2, 0.01, 0.5, 10.0)[0] == 0.5


def test_builtin_reference_and_resolve():
    ref, same = reference.resolve("auto", "Jupiter")
    assert same and ref["planet"] == "Jupiter" and len(ref["pairs"]) >= 4
    assert all(k in ref["params"] for k in reference.PARAM_KEYS)
    assert {"coarse", "detail", "fine"} <= set(ref["targets"])
    sat, same = reference.resolve("auto", "Saturn")
    assert same and sat["planet"] == "Saturn" and sat["lossy"] and len(sat["pairs"]) == 1
    assert all(k in sat["params"] for k in reference.PARAM_KEYS) and sat.get("wb_target")
    other, same = reference.resolve("auto", "Mars")
    assert other is ref and not same                         # Jupiter's parameters, not its look
    assert reference.resolve("none", "Jupiter") == (None, False)
    try:
        reference.resolve("no_such_reference.json", "Jupiter")
    except ValueError as e:
        assert "no_such_reference.json" in str(e)
    else:
        raise AssertionError("a missing reference file is an error")


def test_fit_pair_recovers_how_the_result_was_made():
    stack, _ = _planet(noise=0.002)
    with tempfile.TemporaryDirectory() as td:
        _write(Path(td) / "stack.tif", stack)
        _write(Path(td) / "result.tif", _hand_made(stack))
        pair = reference.fit_pair(Path(td) / "stack.tif", Path(td) / "result.tif", "Jupiter", _cfg(reference="none"),
                                  lambda *a: None)
    p = pair["params"]
    assert pair["difference"] < 0.15 and pair["difference"] < 0.5 * pair["difference_unfitted"], pair
    assert abs(np.log(p["strength"] / HAND["strength"])) < 0.4, p
    assert abs(p["black"] - HAND["black"]) < 0.1, p
    assert abs(p["brightness"] - HAND["brightness"]) < 0.03
    assert abs(pair["wb_target"][0] - 1.05) < 0.03 and abs(pair["wb_target"][2] - 0.9) < 0.03, pair["wb_target"]
    assert pair["look"]["fine"] > 0


def test_align_result_handles_a_shifted_crop_and_refuses_strangers():
    stack, _ = _planet(noise=0.002)
    made = _hand_made(stack)
    m = np.float32([[1, 0, 0.6], [0, 1, -0.4]])
    moved = cv2.warpAffine(made, m, (made.shape[1], made.shape[0]), flags=cv2.INTER_CUBIC)
    crop = moved[30:230, 40:236]
    back, valid, off = reference.align_result(stack, crop)
    assert valid.sum() == crop.shape[0] * crop.shape[1]
    inner = valid & (to_lum(made) > 0.2)
    assert np.abs(back - made)[inner].mean() < 0.02, np.abs(back - made)[inner].mean()
    for bad in (cv2.resize(made, None, fx=1.5, fy=1.5), np.random.default_rng(0).random((120, 120, 3), np.float32)):
        try:
            reference.align_result(stack, bad)
        except ValueError:
            pass
        else:
            raise AssertionError("a resized or unrelated picture is refused")


def test_combine_and_file_round_trip():
    a = {"stack": "a", "result": "ar", "params": dict(strength=1.0, cut=0.7, chroma_strength=1.2, chroma_cut=0.6,
                                                      black=0.1, brightness=0.6),
         "look": {"coarse": 0.05, "detail": 0.8, "fine": 0.5}, "wb_target": [1.0, 1.0, 0.9]}
    b = {"stack": "b", "result": "br", "params": dict(strength=4.0, cut=0.9, chroma_strength=4.8, chroma_cut=0.8,
                                                      black=0.3, brightness=0.5),
         "look": {"coarse": 0.07, "detail": 0.9}, "wb_target": [1.1, 1.0, 0.9]}
    ref = reference.combine([a, b], "Jupiter", "two pairs", "0.7.0")
    assert ref["lossy"] is False
    assert reference.combine([dict(a, lossy=True), dict(b, lossy=True)], "Saturn", "phone", "0.8.2")["lossy"]
    assert abs(ref["params"]["strength"] - 2.0) < 1e-6                 # ratios average as ratios
    assert abs(ref["params"]["black"] - 0.2) < 1e-6 and abs(ref["params"]["cut"] - 0.8) < 1e-6
    assert ref["targets"]["fine"] == 0.5 and ref["wb_target"] == [1.05, 1.0, 0.9]
    with tempfile.TemporaryDirectory() as td:
        f = Path(td) / "ref.json"
        reference.save(ref, f)
        assert reference.load(f) == json.loads(json.dumps(ref))
        f.write_text("{}")
        try:
            reference.load(f)
        except ValueError as e:
            assert "params" in str(e)
        else:
            raise AssertionError("a file without params is refused")


def _finish(stack, noise=None, lossy=False, planet="Jupiter", **over):
    cfg = _cfg(**over)
    return post.process(stack, noise, config.planet_profile(cfg, planet), cfg, 1.0, lambda *a: None, lossy, planet)


def test_per_capture_fit_moves_towards_the_references_look():
    """A blurrier stack gets more sharpening than a sharper one, each ends nearer the reference's
    look than with the reference's values alone, and the limits hold."""
    stack, noise = _planet(noise=0.002)
    with tempfile.TemporaryDirectory() as td:
        _write(Path(td) / "stack.tif", stack)
        _write(Path(td) / "result.tif", _hand_made(stack))
        pair = reference.fit_pair(Path(td) / "stack.tif", Path(td) / "result.tif", "Jupiter", _cfg(reference="none"),
                                  lambda *a: None)
        f = Path(td) / "ref.json"
        reference.save(reference.combine([pair], "Jupiter", "t", "0"), f)
        ref = reference.load(f)
        s0 = ref["params"]["strength"]
        blurry = cv2.GaussianBlur(stack, (0, 0), 2.0)
        crisp = post.radial_filter(to_lum(stack), post.sharpen_transfer(3.0, 0.6, 0.9))
        crisp = np.clip(stack * (crisp / np.maximum(to_lum(stack), 1e-4))[..., None], 0, None)
        out = {}
        for name, st in (("same", stack), ("blurry", blurry), ("crisp", crisp)):
            _, rep = _finish(st, noise, reference=str(f), adapt=1.0)
            out[name] = rep["fit"]
            assert s0 * post.ADAPT_RANGE[0] - 1e-6 <= rep["fit"]["strength"] <= s0 * post.ADAPT_RANGE[1] + 1e-6
        assert abs(np.log(out["same"]["strength_solved"] / s0)) < 0.25, out["same"]   # its own stack: as fitted
        assert out["blurry"]["strength"] > out["same"]["strength"] > out["crisp"]["strength"], out
        _, half = _finish(blurry, noise, reference=str(f), adapt=0.5)
        assert s0 < half["fit"]["strength"] < out["blurry"]["strength"] + 1e-6
        _, off = _finish(blurry, noise, reference=str(f), adapt=0.0)
        assert "fit" not in off and abs(off["sharpen"]["strength"] - s0) < 0.02
        # another planet: the reference's values, no fit to Jupiter's look
        _, sat = _finish(stack, noise, planet="Saturn", reference=str(f), adapt=1.0)
        assert "fit" not in sat and sat["reference"]["for_this_planet"] is False
        # a lossy source is never sharpened more than the reference
        _, lz = _finish(blurry, noise, lossy=True, reference=str(f), adapt=1.0)
        assert lz["fit"].get("held") and lz["sharpen"]["strength"] <= s0 * post.LOSSY_STRENGTH + 0.02
        _, none = _finish(stack, noise, reference="none")
        assert "reference" not in none and "fit" not in none


def test_a_lossy_reference_and_the_black_point_limit():
    """A reference made from a lossy capture is used as it is on lossy captures (no quarter-strength
    rule); Saturn's black point is held to the planet's max_black, so faint rings stay."""
    stack, noise = _planet(noise=0.002)
    _, rep_raw = _finish(stack.copy(), noise.copy(), lossy=True, planet="Jupiter")
    assert "a quarter" in rep_raw["note"]
    _, rep_sat = _finish(stack.copy(), noise.copy(), lossy=True, planet="Saturn")
    assert "lossy capture" in rep_sat["note"] and rep_sat["reference"]["planet"] == "Saturn", rep_sat.get("note")
    sat = reference.BUILTIN["saturn"]
    assert rep_sat["sharpen"]["strength"] > 0.5 * sat["params"]["strength"], rep_sat["sharpen"]
    assert rep_sat["black_point"] <= 0.2 + 1e-6 and rep_sat.get("black_point_capped", 0) > 0.2, rep_sat
    _, rep_raw_sat = _finish(stack.copy(), noise.copy(), lossy=False, planet="Saturn")
    assert "lossy" not in str(rep_raw_sat.get("note") or "")


def test_fit_command_writes_adds_and_refuses():
    stack, _ = _planet(noise=0.002)
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        _write(td / "s1.tif", stack)
        _write(td / "r1.tif", _hand_made(stack))
        _write(td / "r2.tif", _hand_made(stack, dict(HAND, strength=1.2, black=0.1)))

        def run(*argv):
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = cli.main([str(a) for a in argv])
            ev = [json.loads(line) for line in buf.getvalue().splitlines() if line.startswith("{")]
            return code, ev
        code, ev = run("fit", td / "s1.tif", td / "r1.tif", "--planet", "jupiter", "--name", "mine", "--json")
        ref_file = td / "planetproc_reference_jupiter.json"
        assert code == 0 and ref_file.is_file(), ev[-1]
        done = next(e for e in ev if e["event"] == "stage_done")
        assert done["outputs"]["reference"] == str(ref_file) and done["summary"]["pairs"] == 1
        code, ev = run("fit", td / "s1.tif", td / "r2.tif", "--planet", "jupiter", "--json")
        ref = reference.load(ref_file)
        assert code == 0 and len(ref["pairs"]) == 2 and ref["name"] == "mine"
        code, ev = run("fit", td / "s1.tif", td / "r2.tif", "--planet", "jupiter", "--json")     # again: replaced
        assert len(reference.load(ref_file)["pairs"]) == 2 and reference.load(ref_file)["lossy"] is False
        lossy_file = td / "phone.json"
        code, ev = run("fit", td / "s1.tif", td / "r1.tif", "--planet", "saturn", "--lossy", "--out", lossy_file, "--json")
        assert code == 0 and reference.load(lossy_file)["lossy"] is True
        code, ev = run("fit", td / "s1.tif", td / "r1.tif", "--planet", "saturn", "--out", ref_file, "--json")
        assert code == 2 and any(e["event"] == "error" and "Jupiter" in e["message"] for e in ev)
        code, ev = run("fit", td / "s1.tif", td / "nope.tif", "--planet", "jupiter", "--json")
        assert code == 2
        code, ev = run("post", td / "s1.tif", "--planet", "jupiter", "--set", f"post.reference={ref_file}", "--json")
        done = next(e for e in ev if e["event"] == "stage_done")
        assert code == 0 and done["summary"]["reference"]["name"] == "mine" and "fit" in done["summary"]
        code, ev = run("post", td / "s1.tif", "--planet", "jupiter", "--set", "post.reference=missing.json", "--json")
        assert code != 0 and any(e["event"] == "error" and "missing.json" in e["message"] for e in ev)


if __name__ == "__main__":
    import traceback
    bad = 0
    for name, fn in sorted(globals().items()):
        if not name.startswith("test_") or not callable(fn):
            continue
        try:
            fn()
            print("ok  ", name)
        except Exception:  # noqa: BLE001
            bad += 1
            print("FAIL", name)
            traceback.print_exc()
    print("ALL OK" if not bad else f"{bad} FAILED")
    sys.exit(1 if bad else 0)
