"""astrocore.lucky.sources: the frame sources of the lucky-imaging tools. SER, video and image
sequences moved from planetproc; camera raw files and FITS are new. Synthetic files throughout: raw
files are stood in by a fake reader (a .npy beside each file, like cometproc's), FITS files are real."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from astrocore import frames, readers  # noqa: E402
from astrocore.lucky import sources as S  # noqa: E402

H, W = 24, 32
BLACK, WHITE = 512.0, 4095.0


def _scene(seed=0, h=H, w=W, hi=3000):
    return np.random.default_rng(seed).integers(0, hi, (h, w)).astype(np.float32)


# --------------------------------------------------------------------------- camera raw
@pytest.fixture
def fake_raw(monkeypatch):
    """Registers .nef as a reader of 'raw' files made by make(): pixels in a .npy, facts in a .json."""
    def mosaic(path):
        m = json.loads(Path(str(path) + ".json").read_text())
        img = np.load(Path(path).with_suffix(".npy")).astype(np.float32)
        return img, {"black": m["black"], "white": m["white"], "cfa": m["cfa"], "shape": img.shape,
                     "clip": WHITE}

    def exif(path):
        return dict(json.loads(Path(str(path) + ".json").read_text())["exif"])

    monkeypatch.setitem(frames._READERS, ".nef", {"mosaic": mosaic, "exif": exif, "frame_type": None})

    def make(folder, name, img, black=(BLACK,) * 4, cfa=((0, 1), (3, 2)), timestamp=None, exposure=0.01):
        p = Path(folder) / name
        p.write_bytes(b"not a real raw file")
        np.save(p.with_suffix(".npy"), img)
        exif_d = {"camera": "Nikon Z fc", "exposure_s": exposure, "iso": 800, "focal_mm": 900.0}
        if timestamp:
            exif_d["timestamp"] = timestamp
        Path(str(p) + ".json").write_text(json.dumps(
            {"black": list(black), "white": WHITE, "cfa": [list(r) for r in cfa], "exif": exif_d}))
        return p
    return make


def test_raw_black_level_bayer_and_range(tmp_path, fake_raw):
    img = _scene(1) + BLACK
    p = fake_raw(tmp_path, "a.NEF", img, black=(500.0, 510.0, 520.0, 530.0), cfa=((2, 1), (3, 0)))
    src = S.open_source(p)
    assert src.kind == "raw" and (src.n_frames, src.width, src.height, src.channels) == (1, W, H, 1)
    assert src.bayer == "BGGR"                                    # cfa indices 2 1 / 3 0 -> B G / G R
    assert src.max_value == int(round(WHITE - np.mean([500, 510, 520, 530])))
    (_, fr), = list(src.iter_frames())
    assert fr.dtype == np.uint16 and fr.shape == (H, W)
    # each colour lost its own black level: B 520 at (0,0), G 510 at (0,1), G2 530 at (1,0), R 500 at (1,1)
    want = img.copy()
    want[0::2, 0::2] -= 520; want[0::2, 1::2] -= 510; want[1::2, 0::2] -= 530; want[1::2, 1::2] -= 500
    assert np.array_equal(fr, np.clip(np.rint(want), 0, 65535).astype(np.uint16))
    assert fr.min() >= 0 and fr.max() <= src.max_value + 25


def test_raw_burst_times_order_and_skips(tmp_path, fake_raw):
    ps = [fake_raw(tmp_path, f"f{i}.NEF", _scene(i) + BLACK, timestamp=f"2026-11-17T02:08:0{i}") for i in range(4)]
    odd = fake_raw(tmp_path, "odd.NEF", _scene(9, h=H + 2) + BLACK, timestamp="2026-11-17T02:08:09")
    src = S.open_source([*ps[:2], odd, *ps[2:]])
    assert src.kind == "raw" and src.n_frames == 5
    got = [i for i, _ in src.iter_frames()]
    assert got == [0, 1, 3, 4]                                     # the other-sized frame is skipped
    ts = src.timestamps()
    assert np.allclose(np.diff(ts), [1, 8, -7, 1])                 # EXIF times, whole seconds
    assert [i for i, _ in src.iter_frames([3, 0])] == [0, 3]       # increasing order, like the others
    d = S.describe(src)
    assert d["camera"] == "Nikon Z fc" and d["exposure_s"] == 0.01 and d["iso"] == 800 and d["bayer"] == "RGGB"
    assert d["start_utc"] == pytest.approx(ts[0])


def test_raw_time_from_filename_when_no_exif(tmp_path, fake_raw):
    p = fake_raw(tmp_path, "IMG_20261117_020815.NEF", _scene() + BLACK)
    ts = S.open_source(p).timestamps()
    assert ts is not None and len(ts) == 1
    assert S.open_source(fake_raw(tmp_path, "plain.NEF", _scene() + BLACK)).timestamps() is None


# --------------------------------------------------------------------------- FITS
def _fits(path, data, **hdr):
    readers.write_fits(Path(path), np.asarray(data), hdr)
    return Path(path)


def _cube(path, cube, **hdr):
    """A mono cube as a FITS file (write_fits handles any number of planes)."""
    return _fits(path, cube, **hdr)


def test_fits_mono_sequence_with_filter_and_times(tmp_path):
    frames_ = [_scene(i, hi=60000) for i in range(3)]
    ps = [_fits(tmp_path / f"s{i}.fits", fr, FILTER="Ha 0.7A", INSTRUME="ZWO ASI174MM", EXPTIME=0.004,
                GAIN=200, **{"DATE-OBS": f"2026-11-17T14:00:0{i}.250"}) for i, fr in enumerate(frames_)]
    src = S.open_source(ps)
    assert src.kind == "fits" and src.n_frames == 3 and src.channels == 1 and src.bayer is None
    assert src.max_value == 65535
    for (_i, fr), want in zip(src.iter_frames(), frames_, strict=True):
        assert fr.dtype == np.uint16 and np.array_equal(fr, want.astype(np.uint16))
    assert np.allclose(np.diff(src.timestamps()), 1.0)
    d = S.describe(src)
    assert d["filter"] == "Ha 0.7A" and d["camera"] == "ZWO ASI174MM" and d["gain"] == 200 and d["exposure_s"] == 0.004


def test_fits_bayer_patterns_and_row_order(tmp_path):
    img = _scene(3, hi=60000)
    assert S.open_source(_fits(tmp_path / "a.fit", img, BAYERPAT="GBRG")).bayer == "GBRG"
    assert S.open_source(_fits(tmp_path / "b.fit", img, BAYERPAT="RGGB", XBAYROFF=1)).bayer == "GRBG"
    assert S.open_source(_fits(tmp_path / "c.fit", img, BAYERPAT="RGGB", YBAYROFF=1)).bayer == "GBRG"
    flipped = S.open_source(_fits(tmp_path / "d.fit", img, BAYERPAT="RGGB", ROWORDER="BOTTOM-UP"))
    assert flipped.bayer == "GBRG"                                  # rows reversed: G B / R G
    (_, fr), = list(flipped.iter_frames())
    assert np.array_equal(fr, img[::-1].astype(np.uint16))


def test_fits_rgb_planes_come_out_bgr(tmp_path):
    planes = np.stack([_scene(1, hi=60000), _scene(2, hi=60000), _scene(3, hi=60000)])
    src = S.open_source(_fits(tmp_path / "rgb.fits", planes))
    assert src.channels == 3 and src.bayer is None
    (_, fr), = list(src.iter_frames())
    assert fr.shape == (H, W, 3)
    assert np.array_equal(fr[..., 2], planes[0].astype(np.uint16))   # BGR: red last
    assert np.array_equal(fr[..., 0], planes[2].astype(np.uint16))


def test_fits_cube_and_end_time(tmp_path):
    cube = np.stack([_scene(i, hi=60000) for i in range(5)])
    p = _cube(tmp_path / "cube.fits", cube, **{"DATE-OBS": "2026-11-17T14:00:00", "DATE-END": "2026-11-17T14:00:04"})
    src = S.open_source(p)
    assert src.n_frames == 5 and src.channels == 1
    assert [i for i, _ in src.iter_frames([1, 3])] == [1, 3]
    assert np.array_equal(dict(src.iter_frames([3]))[3], cube[3].astype(np.uint16))
    assert np.allclose(np.diff(src.timestamps()), 1.0)
    no_end = S.open_source(_cube(tmp_path / "c2.fits", cube, **{"DATE-OBS": "2026-11-17T14:00:00"}))
    assert no_end.n_frames == 5 and no_end.timestamps() is None     # no end time: no per-frame times


def test_fits_other_sizes_are_left_out(tmp_path):
    a = _fits(tmp_path / "a.fits", _scene(1), **{"DATE-OBS": "2026-11-17T14:00:00"})
    b = _fits(tmp_path / "b.fits", _scene(2, h=H + 4), **{"DATE-OBS": "2026-11-17T14:00:01"})
    c = _fits(tmp_path / "c.fits", _scene(3), **{"DATE-OBS": "2026-11-17T14:00:02"})
    src = S.open_source([a, b, c])
    assert src.n_frames == 2
    assert np.allclose(np.diff(src.timestamps()), 2.0)
    assert [i for i, _ in src.iter_frames()] == [0, 1]


def test_fits_float_data_and_8_bit(tmp_path):
    # a float32 FITS written by hand: values are ADU, rounded and clipped to 0..65535
    p = tmp_path / "f.fits"
    data = np.array([[0.4, 70000.0], [-5.0, 1234.6]], dtype=">f4")
    cards = {"SIMPLE": "T", "BITPIX": "-32", "NAXIS": "2", "NAXIS1": "2", "NAXIS2": "2"}
    text = "".join(f"{k:<8}= {v:>20}".ljust(80) for k, v in cards.items()) + "END".ljust(80)
    text += " " * (-len(text) % 2880)
    p.write_bytes(text.encode() + data.tobytes() + b"\0" * (2880 - data.nbytes))
    (_, fr), = list(S.open_source(p).iter_frames())
    assert fr.tolist() == [[0, 65535], [0, 1235]]
    # 8-bit stays 8-bit
    p8 = tmp_path / "e.fits"
    text8 = "".join(f"{k:<8}= {v:>20}".ljust(80) for k, v in {**cards, "BITPIX": "8"}.items()) + "END".ljust(80)
    text8 += " " * (-len(text8) % 2880)
    p8.write_bytes(text8.encode() + bytes([1, 2, 3, 255]) + b"\0" * 2876)
    s8 = S.open_source(p8)
    assert s8.max_value == 255 and dict(s8.iter_frames())[0].dtype == np.uint8


# --------------------------------------------------------------------------- the factory
def test_open_source_by_kind_and_refusals(tmp_path, fake_raw):
    ser, n = S.write_ser(tmp_path / "t.ser", (np.full((H, W), 100 * (i + 1), np.uint16) for i in range(3)),
                         bayer="RGGB", times=np.array([1.7e9, 1.7e9 + 1, 1.7e9 + 2]))
    s = S.open_source(ser)
    assert s.kind == "ser" and s.n_frames == 3 and s.bayer == "RGGB" and S.describe(s)["start_utc"] == pytest.approx(1.7e9)
    for i in range(3):
        cv2.imwrite(str(tmp_path / f"p{i}.png"), (np.random.default_rng(i).random((H, W, 3)) * 255).astype(np.uint8))
    imgs = S.open_source(sorted(tmp_path.glob("*.png")))
    assert imgs.kind == "images" and imgs.n_frames == 3 and imgs.channels == 3
    assert S.open_source([ser]).kind == "ser"                     # a list holding one video is that video
    fits = _fits(tmp_path / "x.fits", _scene())
    raw = fake_raw(tmp_path, "r.NEF", _scene() + BLACK)
    with pytest.raises(ValueError, match="cannot combine"):
        S.open_source([fits, raw])
    with pytest.raises(ValueError, match="cannot combine"):
        S.open_source([fits, tmp_path / "p0.png"])
    with pytest.raises(ValueError, match="one video"):
        S.open_source([ser, ser])
    with pytest.raises(ValueError, match="unsupported"):
        S.open_source(tmp_path / "notes.txt")
    with pytest.raises(ValueError, match="no files"):
        S.open_source([])


def test_fits_is_no_longer_sent_to_opencv():
    assert ".fits" in S.IMAGE_EXTS and ".fits" not in S.STILL_EXTS     # IMAGE_EXTS keeps its 0.9 meaning
    assert S.RAW_EXTS == frames.RAW_EXTS and S.FITS_EXTS == readers.FITS_EXTS


def test_local_time_conversion():
    a, b = S.local_time_to_unix("2026-11-17T02:08:15"), S.local_time_to_unix("2026-11-17T02:08:16.5")
    assert b - a == pytest.approx(1.5)
    assert S.local_time_to_unix("2026-11-17T02:08:15+00:00") == pytest.approx(1794881295.0)
    assert S.local_time_to_unix("nonsense") is None


def test_iso_times_with_any_number_of_fraction_digits():
    base = S.parse_iso_utc("2026-11-17T14:00:00")
    for frac, want in (("5", 0.5), ("25", 0.25), ("250", 0.25), ("2500", 0.25), ("25000", 0.25), ("250000Z", 0.25)):
        assert S.parse_iso_utc(f"2026-11-17T14:00:00.{frac}") == pytest.approx(base + want)
    assert S.parse_iso_utc("") is None and S.parse_iso_utc("not a time") is None


def test_capture_settings_read_the_same_on_every_system(tmp_path):
    """UTF-8 with a byte-order mark, and Windows-1252, both read as written, whatever the system's encoding (#97)."""
    u = tmp_path / "CameraSettings.txt"
    u.write_bytes("﻿[ZWO ASI224MC]\nExposure=4.000ms\nTemperature=21.5°C\n".encode("utf-8"))
    d = S.parse_ini_like(u)
    assert d["Camera"] == "ZWO ASI224MC"
    assert d["Temperature"] == "21.5°C"
    w = tmp_path / "capture.txt"
    w.write_bytes("Camera=QHY5III462C\nShutter=2.5µs\n".encode("cp1252"))
    assert S.parse_ini_like(w)["Shutter"] == "2.5µs"


def test_raw_avi_that_fails_to_parse_closes_its_file(tmp_path, monkeypatch):
    """open_source falls back to VideoSource on the same file: the failed RawAviSource mustn't keep it open (#96)."""
    p = tmp_path / "not_raw.avi"
    p.write_bytes(b"RIFF\x04\x00\x00\x00AVI " + bytes(64))
    opened = []

    def spy(*a, **k):
        f = open(*a, **k)
        opened.append(f)
        return f

    monkeypatch.setattr(S, "open", spy, raising=False)
    with pytest.raises(ValueError, match="no raw frames"):
        S.RawAviSource(p)
    assert opened and all(f.closed for f in opened)
