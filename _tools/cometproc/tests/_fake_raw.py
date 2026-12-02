"""Fake raw files for synthetic_check.py.

Each fake IMG_xxxx.CR2 is a placeholder: its pixels are in IMG_xxxx.npy and its metadata in
IMG_xxxx.CR2.json. astrocore loads these readers in every worker process through
ASTROCORE_TEST_READERS, because Windows starts each worker fresh, so readers swapped in the
test's own process alone would not reach them. Standard library and numpy only, so it loads
quickly while astrocore.frames is still being imported. Also used for the FITS run (see install).
"""
import json
import os
from pathlib import Path

import numpy as np

_frames = None          # astrocore.frames, set by install()


def meta_path(path) -> Path:
    return Path(str(path) + ".json")


def _meta(path) -> dict:
    return json.loads(meta_path(path).read_text(encoding="utf-8"))


def read_mosaic(path):
    m = _meta(path)
    img = np.load(Path(path).with_suffix(".npy")).astype(np.float32)
    return img, {"black": [m["black"]] * 4, "white": m["white"], "cfa": m["cfa"], "shape": img.shape,
                 "clip": _frames._clip_level(img, m["black"], m["white"])}


def read_exif(path):
    return dict(_meta(path)["exif"])


def install(frames_module) -> None:
    """Called by astrocore.frames in every process. Registers the real extra readers (FITS,
    JPEG/TIFF/PNG, video), as `python -m cometproc` does in its workers, and swaps in the fake raw
    readers when COMETPROC_TEST_FAKE_RAW is set (the raw run; the FITS run reads real files)."""
    global _frames
    _frames = frames_module
    from astrocore import readers
    readers.install()
    if os.environ.get("COMETPROC_TEST_FAKE_RAW"):
        frames_module.read_mosaic = read_mosaic
        frames_module.read_exif = read_exif
