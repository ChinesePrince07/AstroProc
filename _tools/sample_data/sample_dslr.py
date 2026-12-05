"""The sample library's DSLR: a small colour sensor (an RGGB Bayer mosaic) that "took" both the total
eclipse (on a small refractor) and the comet (with a 200 mm lens). Its frames are DNG raws
(dng.py), with the same hot pixels in every frame, as a real sensor has."""
from __future__ import annotations

import numpy as np

CAMERA = "Sample DSLR"
H, W = 320, 480                    # the sensor, pixels
PIXEL_UM = 4.3
BLACK, WHITE = 2048.0, 15000.0     # raw ADU


def mosaic(rgb: np.ndarray, rng, exposure: float) -> np.ndarray:
    """The raw mosaic from the light on the sensor (R, G, B planes, ADU, H x W): the same hot pixels
    in every frame (their signal grows with the exposure), shot and read noise, the black level,
    clipping."""
    raw = np.empty((H, W), np.float32)
    raw[0::2, 0::2] = rgb[0][0::2, 0::2]
    raw[0::2, 1::2] = rgb[1][0::2, 1::2]
    raw[1::2, 0::2] = rgb[1][1::2, 0::2]
    raw[1::2, 1::2] = rgb[2][1::2, 1::2]
    hot = np.random.default_rng(99)
    raw[hot.integers(0, H, 60), hot.integers(0, W, 60)] += 2e4 * exposure
    raw = np.minimum(raw, 1e6)
    raw = raw + rng.normal(0, 1, raw.shape) * np.sqrt(0.42 * raw + 16)         # read noise 4 ADU
    return np.minimum(BLACK + raw, WHITE)


def dark_or_bias(rng, exposure: float) -> np.ndarray:
    """A dark frame (a bias frame: exposure 0)."""
    return mosaic(np.zeros((3, H, W), np.float32), rng, exposure)


def gear_camera() -> dict:
    return {"name": CAMERA, "kind": "dslr", "exif": [CAMERA], "pixel_um": PIXEL_UM, "pixels": [W, H], "colour": True}
