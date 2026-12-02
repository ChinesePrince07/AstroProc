"""A placeholder focal length with no lens is not a lens.

A camera with a telescope on a T-ring (the 2024 eclipse frames, Canon EOS 4000D through the
Maksutov) still writes FocalLength 50, with an empty LensModel and an all-zero LensSpecification.
Read as a 50 mm lens it matched no gear setup and the gear check paused. These tests build real
EXIF blocks with those tags and read them with both readers (exifread, and astrocore's own).
"""
import struct

import pytest

from astrocore import frames


def _tiff(focal=50, lens_model=None, lens_spec=None, big_endian=False) -> bytes:
    """A TIFF with IFD0 (Model) and an Exif IFD (ExposureTime, FocalLength and, when given,
    LensSpecification [four rationals] and LensModel [text])."""
    e = ">" if big_endian else "<"
    exif = [(0x829A, 5, 1, ("r", [(1, 500)])), (0x920A, 5, 1, ("r", [(focal, 1)]))]
    if lens_spec is not None:
        exif.append((0xA432, 5, 4, ("r", [(int(a), 1) if a == int(a) else (int(a * 10), 10) for a in lens_spec])))
    if lens_model is not None:
        exif.append((0xA434, 2, len(lens_model) + 1, ("s", lens_model.encode() + b"\0")))
    ifd0 = [(0x0110, 2, 17, ("s", b"Canon EOS 4000D\0\0")), (0x8769, 4, 1, ("l", None))]

    def build(entries, base, exif_off=0):
        n = len(entries)
        head = struct.pack(e + "H", n)
        data_off = base + 2 + 12 * n + 4
        body, blob = b"", b""
        for tag, typ, cnt, (kind, v) in entries:
            if kind == "l":
                body += struct.pack(e + "HHII", tag, typ, cnt, exif_off)
                continue
            raw = b"".join(struct.pack(e + "II", a, b) for a, b in v) if kind == "r" else v
            if len(raw) <= 4:
                body += struct.pack(e + "HHI", tag, typ, cnt) + raw.ljust(4, b"\0")
            else:
                body += struct.pack(e + "HHII", tag, typ, cnt, data_off + len(blob))
                blob += raw
        return head + body + struct.pack(e + "I", 0) + blob

    size0 = len(build(ifd0, 8))
    out = (b"MM" if big_endian else b"II") + struct.pack(e + "HI", 42, 8) + build(ifd0, 8, 8 + size0)
    return out + build(exif, 8 + size0)


CASES = {
    # a DSLR on a telescope through a T-ring: the tags as the issue lists them
    "t-ring, empty tags": dict(focal=50, lens_model="", lens_spec=[0, 0, 0, 0]),
    "t-ring, only the empty model": dict(focal=50, lens_model=""),
    "t-ring, only the zero specification": dict(focal=50, lens_spec=[0, 0, 0, 0]),
}
REAL = {
    "a lens, named": dict(focal=50, lens_model="EF50mm f/1.8 STM", lens_spec=[50, 50, 1.8, 1.8]),
    "a lens, only its model": dict(focal=200, lens_model="EF70-200mm f/4L USM"),
    "a lens, only its specification": dict(focal=200, lens_spec=[70, 200, 4, 4]),
    # older bodies and phones write no lens tags at all: nothing says there is no lens
    "no lens tags": dict(focal=50),
}


@pytest.mark.parametrize("name", CASES)
@pytest.mark.parametrize("big", [False, True])
def test_no_lens_means_no_focal_length_fallback_reader(name, big):
    t = frames.tiff_tags(_tiff(big_endian=big, **CASES[name]))
    assert frames._metadata_from_tags(t).get("focal_mm") is None
    assert frames._metadata_from_tags(t)["exposure_s"] == pytest.approx(0.002)


@pytest.mark.parametrize("name", REAL)
@pytest.mark.parametrize("big", [False, True])
def test_a_real_lens_keeps_its_focal_length_fallback_reader(name, big):
    kw = REAL[name]
    t = frames.tiff_tags(_tiff(big_endian=big, **kw))
    assert frames._metadata_from_tags(t)["focal_mm"] == kw["focal"]


@pytest.mark.parametrize("name", CASES)
def test_no_lens_means_no_focal_length_exifread(name, tmp_path):
    pytest.importorskip("exifread")
    p = tmp_path / "IMG_1234.tif"
    p.write_bytes(_tiff(**CASES[name]))
    ex = frames._read_exif_exifread(p)
    assert "focal_mm" not in ex and ex["camera"] == "Canon EOS 4000D"
    assert "focal_mm" not in frames.read_raw_exif(p)       # nor does the fallback add it back


@pytest.mark.parametrize("name", REAL)
def test_a_real_lens_keeps_its_focal_length_exifread(name, tmp_path):
    pytest.importorskip("exifread")
    p = tmp_path / "IMG_0001.tif"
    p.write_bytes(_tiff(**REAL[name]))
    assert frames._read_exif_exifread(p)["focal_mm"] == REAL[name]["focal"]


def test_lens_reported():
    assert frames.lens_reported(None, None) is None
    assert frames.lens_reported("", None) is False
    assert frames.lens_reported("  ", [0, 0, 0, 0]) is False
    assert frames.lens_reported(None, [0.0, float("nan"), 0, 0]) is False
    assert frames.lens_reported("EF50mm f/1.8 STM", None) is True
    assert frames.lens_reported("", [18, 55, 3.5, 5.6]) is True
