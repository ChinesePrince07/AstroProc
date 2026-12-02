"""Input formats: FITS (colour, mono, header facts), JPEG, SER video -> averaged FITS frames."""
import datetime as dt
import struct
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from astrocore import readers as R  # noqa: E402
from astrocore import frames as F  # noqa: E402

R.install()


def test_fits_roundtrip_and_header(tmp_path):
    rng = np.random.default_rng(1)
    img = rng.integers(100, 4000, (40, 60)).astype(np.float32)
    p = tmp_path / "Light_001.fits"
    R.write_fits(p, img, {"EXPTIME": 30.0, "DATE-OBS": "2024-10-15T01:02:03.500", "GAIN": 120,
                          "INSTRUME": "ZWO ASI2600MC Pro", "FOCALLEN": 400.0, "BAYERPAT": "GBRG",
                          "IMAGETYP": "Light Frame", "XPIXSZ": 3.76, "SITELAT": "+51 28 48",
                          "SITELONG": "+00 00 00"})
    m, meta = F.read_mosaic(p)                      # deepskyproc's reader now knows FITS
    assert np.allclose(m, img)
    assert meta["cfa"] == [[1, 2], [0, 3]]
    ex = F.read_exif(p)
    assert ex["exposure_s"] == 30.0 and ex["iso"] == 120 and ex["focal_mm"] == 400.0
    assert ex["timestamp"].startswith("2024-10-15T01:02:03.5") and ex["camera"].startswith("ZWO")
    assert R.fits_clock_is_utc(p) and R.fits_frame_type(p) == "light"
    site = R.fits_site(str(p))
    assert abs(site["latitude"] - 51.48) < 1e-9 and abs(site["longitude"] - 0.0) < 1e-9
    assert ".fits" in F.FRAME_EXTS and ".fits" not in F.RAW_EXTS


def test_fits_frame_types(tmp_path):
    for t, want in [("Dark Frame", "dark"), ("FLAT", "flat"), ("Bias", "bias"), ("DarkFlat", "darkflat")]:
        p = tmp_path / f"{want}.fit"
        R.write_fits(p, np.zeros((8, 8)), {"IMAGETYP": t})
        assert R.fits_frame_type(p) == want
        assert F.declared_frame_type(p) == want              # through the reader registry
    raw = tmp_path / "x.cr2"
    raw.write_bytes(b"raw")
    assert F.declared_frame_type(raw) == ""                  # camera raw files declare nothing


def test_library_folder_kind_from_fits_header(tmp_path):
    """A calibration folder whose name says nothing ("2024-10-15 session 3") holding FITS darks
    is taken as darks from their IMAGETYP."""
    from astrocore import calib_library as CL

    class Cache:
        def get_many(self, files, progress=None):
            return {str(f): R._fits_exif(Path(f)) for f in files}
    lib = tmp_path / "Astrophotography"
    d = lib / "Cameras" / "ZWO ASI533MC" / "2024-10-15 session 3"
    d.mkdir(parents=True)
    for i in range(3):
        R.write_fits(d / f"f{i}.fits", np.zeros((8, 8)), {"IMAGETYP": "Dark Frame", "EXPTIME": 120.0,
                                                          "DATE-OBS": f"2024-10-15T03:0{i}:00", "INSTRUME": "ZWO ASI533MC"})
    sets, warns = CL.scan_library(lib, {"calibration_dirs": ["Cameras"], "calibration_auto_dirs": False,
                                        "telescope_label": "telescope"}, Cache())
    assert [s.kind for s in sets] == ["dark"]


def test_jpeg_linearised(tmp_path):
    import cv2
    rgb = np.zeros((20, 30, 3), np.uint8)
    rgb[..., 0], rgb[..., 1], rgb[..., 2] = 188, 128, 64      # sRGB
    p = tmp_path / "phone.jpg"
    cv2.imwrite(str(p), rgb[..., ::-1], [cv2.IMWRITE_JPEG_QUALITY, 100])
    m, meta = F.read_mosaic(p)
    sp = F.superpixel(m, meta["cfa"])
    lin = R.srgb_to_linear(np.array([188, 128, 64]) / 255.0) * 65535
    assert np.allclose(sp[5, 5], lin, rtol=0.05)          # JPEG rounds by a level or two


def _write_ser(path: Path, frames: np.ndarray, t0: dt.datetime, step_s: float, color=8):
    n, h, w = frames.shape
    ticks = lambda t: int((t - dt.datetime(1, 1, 1)).total_seconds() * 1e7)  # noqa: E731
    hdr = b"LUCAM-RECORDER" + struct.pack("<7i", 0, color, 0, w, h, 16, n) + b"\0" * 120 + \
        struct.pack("<qq", ticks(t0), ticks(t0))
    assert len(hdr) == 178
    with open(path, "wb") as fh:
        fh.write(hdr)
        fh.write(frames.astype("<u2").tobytes())
        fh.write(struct.pack(f"<{n}q", *[ticks(t0 + dt.timedelta(seconds=i * step_s)) for i in range(n)]))


def test_ser_video_to_frames(tmp_path):
    rng = np.random.default_rng(2)
    frames = np.round(rng.normal(1000, 30, (50, 16, 24)).clip(0, 65535))
    t0 = dt.datetime(2024, 10, 15, 1, 0, 0)
    src = tmp_path / "C2023 A3 Test"
    src.mkdir()
    _write_ser(src / "cap.ser", frames, t0, 0.2)
    hd = R.read_ser_header(src / "cap.ser")
    assert hd["frames"] == 50 and hd["width"] == 24 and hd["date_utc"] == t0
    out = R.extract_video(src / "cap.ser", tmp_path / "out", 2.0)
    assert len(out) == 5                            # 10 frames (2 s) each
    m, meta = F.read_mosaic(out[0])
    assert np.allclose(m, frames[:11].mean(axis=0), atol=1.0) or np.allclose(m, frames[:10].mean(axis=0), atol=1.0)
    ex = F.read_exif(out[1])
    assert ex["exposure_s"] >= 1.8 and ex["timestamp"].startswith("2024-10-15T01:00:0")
    assert meta["cfa"] == [[0, 1], [3, 2]]          # SER colour id 8 = RGGB
    # unchanged video: frames are reused
    assert R.extract_video(src / "cap.ser", tmp_path / "out", 2.0) == out


def test_folder_search_adds_video_frames_and_pictures(tmp_path):
    lib = tmp_path / "lib"
    c = lib / "C2023 A3 Test"
    c.mkdir(parents=True)
    _write_ser(c / "cap.ser", np.full((20, 8, 8), 500.0), dt.datetime(2024, 10, 15, 1), 0.5)
    out_base = lib / "_processed"
    R.extract_videos(c, out_base, {"video": {"seconds_per_frame": 2.0}})
    from astrocore import sessions as S
    found = S.raw_files(c, exclude=out_base)
    assert found and all(p.suffix == ".fits" for p in found)
    phone = lib / "C2020 F3 Phone"
    phone.mkdir()
    import cv2
    cv2.imwrite(str(phone / "a.jpg"), np.full((8, 8, 3), 50, np.uint8))
    assert [p.name for p in S.raw_files(phone)] == ["a.jpg"]


def test_registry_dispatch(tmp_path):
    from astrocore import sessions as S
    seen = []
    F.register_reader([".zzz"], mosaic=lambda p: (seen.append(p) or np.zeros((2, 2), np.float32), {}),
                      exif=lambda p: {"camera": "zzz"})
    f = tmp_path / "a.zzz"
    f.write_bytes(b"x")
    assert F.read_exif(f) == {"camera": "zzz"}
    F.read_mosaic(f)
    assert seen == [f]
    assert ".zzz" in F.FRAME_EXTS
    assert S.raw_files(tmp_path) == [f]
    F._READERS.pop(".zzz")
    F.FRAME_EXTS.discard(".zzz")
