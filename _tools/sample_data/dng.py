"""A tiny DNG writer for the sample library: an uncompressed 16-bit Bayer mosaic with the EXIF the
tools read (camera, time, exposure, ISO, focal length, GPS). Standard library and numpy only.

Enough for LibRaw (rawpy) and exifread to read it as a camera raw, so the sample frames go through
the same raw path as a DSLR's CR2 or NEF. Not a general DNG writer: one IFD, one tile, lossless-JPEG
compressed (as cameras and Adobe's converter write them) or not, no thumbnail, sRGB primaries.
"""
from __future__ import annotations

import datetime as dt
import struct
from fractions import Fraction
from pathlib import Path

import numpy as np

BYTE, ASCII, SHORT, LONG, RATIONAL, SRATIONAL = 1, 2, 3, 4, 5, 10
_SIZE = {BYTE: 1, ASCII: 1, SHORT: 2, LONG: 4, RATIONAL: 8, SRATIONAL: 8}
CFA_CODES = {"R": 0, "G": 1, "B": 2}
# XYZ -> camera (D65): the sample sensor's R, G and B are sRGB's primaries, equally sensitive (the
# frames are drawn in linear sRGB), so this is sRGB's own matrix and the white balance is neutral
COLOR_MATRIX = [(32406, 10000), (-15372, 10000), (-4986, 10000), (-9689, 10000), (18758, 10000), (415, 10000),
                (557, 10000), (-2040, 10000), (10570, 10000)]


def _rat(x: float, limit: int = 1_000_000) -> tuple[int, int]:
    f = Fraction(x).limit_denominator(limit)
    return f.numerator, f.denominator


def _dms(deg: float) -> list[tuple[int, int]]:
    deg = abs(deg)
    d = int(deg)
    m = int((deg - d) * 60)
    s = (deg - d - m / 60) * 3600
    return [(d, 1), (m, 1), (int(round(s * 10000)), 10000)]


class _IFD:
    def __init__(self):
        self.entries: dict[int, tuple[int, list]] = {}

    def add(self, tag: int, typ: int, values):
        if typ == ASCII:
            values = list(values.encode("ascii") + b"\0")
        elif not isinstance(values, (list, tuple)):
            values = [values]
        self.entries[tag] = (typ, list(values))

    def size(self) -> int:
        n = 2 + 12 * len(self.entries) + 4
        return n + sum(self._data_len(t, v) for t, v in self.entries.values())

    @staticmethod
    def _data_len(typ, values) -> int:
        n = _SIZE[typ] * len(values)
        return 0 if n <= 4 else n + (n & 1)

    @staticmethod
    def _pack(typ, values) -> bytes:
        if typ in (BYTE, ASCII):
            return bytes(values)
        if typ == SHORT:
            return struct.pack(f"<{len(values)}H", *values)
        if typ == LONG:
            return struct.pack(f"<{len(values)}I", *values)
        flat = [x for pair in values for x in pair]
        return struct.pack(f"<{len(flat)}{'I' if typ == RATIONAL else 'i'}", *flat)

    def build(self, offset: int) -> bytes:
        """The IFD (entries sorted, as TIFF requires) followed by its out-of-line values."""
        head, data = bytearray(), bytearray()
        data_at = offset + 2 + 12 * len(self.entries) + 4
        head += struct.pack("<H", len(self.entries))
        for tag in sorted(self.entries):
            typ, values = self.entries[tag]
            raw = self._pack(typ, values)
            if len(raw) <= 4:
                head += struct.pack("<HHI", tag, typ, len(values)) + raw.ljust(4, b"\0")
            else:
                head += struct.pack("<HHII", tag, typ, len(values), data_at + len(data))
                data += raw + (b"\0" if len(raw) & 1 else b"")
        head += struct.pack("<I", 0)
        return bytes(head + data)


# ------------------------------------------------------------------------------ lossless JPEG
def _huffman_lengths(freq: np.ndarray) -> np.ndarray:
    """Code lengths (at most 16 bits, no all-ones code) for symbols with these counts: ITU T.81
    Annex K.2, as libjpeg does it."""
    freq = [int(f) for f in freq] + [1]                   # a reserved symbol: no code is all ones
    n = len(freq)
    size, others = [0] * n, [-1] * n
    freq = [f if f > 0 else 0 for f in freq]
    while True:
        live = [i for i in range(n) if freq[i] > 0]
        if len(live) < 2:
            break
        c1 = min(live, key=lambda i: (freq[i], -i))
        c2 = min((i for i in live if i != c1), key=lambda i: (freq[i], -i))
        freq[c1] += freq[c2]
        freq[c2] = 0
        size[c1] += 1
        while others[c1] >= 0:
            c1 = others[c1]
            size[c1] += 1
        others[c1] = c2
        size[c2] += 1
        while others[c2] >= 0:
            c2 = others[c2]
            size[c2] += 1
    bits = [0] * 33
    for s in size:
        if s:
            bits[s] += 1
    for i in range(32, 16, -1):                            # limit to 16 bits (K.3)
        while bits[i] > 0:
            j = i - 2
            while bits[j] == 0:
                j -= 1
            bits[i] -= 2
            bits[i - 1] += 1
            bits[j + 1] += 2
            bits[j] -= 1
    i = 16
    while bits[i] == 0:
        i -= 1
    bits[i] -= 1                                           # drop the reserved symbol's code
    # hand lengths out again, shortest to the most frequent symbols
    order = sorted(range(n - 1), key=lambda k: (size[k] == 0, size[k], k))
    lengths = np.zeros(n - 1, int)
    k = 0
    for length in range(1, 17):
        for _ in range(bits[length]):
            lengths[order[k]] = length
            k += 1
    return lengths


def ljpeg(img: np.ndarray) -> bytes:
    """`img` (uint16, H x W) as a lossless JPEG (SOF3, one component, predictor 1: the pixel to the
    left; the first column from the pixel above)."""
    a = img.astype(np.int64)
    pred = np.empty_like(a)
    pred[:, 1:] = a[:, :-1]
    pred[1:, 0] = a[:-1, 0]
    pred[0, 0] = 1 << 15
    d = ((a - pred + 32768) % 65536 - 32768).ravel()       # differences modulo 2^16
    mag = np.abs(d)
    cat = np.where(mag == 0, 0, np.floor(np.log2(np.maximum(mag, 1))).astype(np.int64) + 1)
    cat[d == -32768] = 16                                   # category 16: no extra bits
    lengths = _huffman_lengths(np.bincount(cat, minlength=17))
    # canonical codes
    codes, code = np.zeros(17, np.int64), 0
    symbols = [s for length in range(1, 17) for s in range(17) if lengths[s] == length]
    prev = 0
    for s in symbols:
        code <<= lengths[s] - prev
        prev = lengths[s]
        codes[s] = code
        code += 1
    extra = np.where(d >= 0, d, d + (1 << cat) - 1) & ((1 << cat) - 1)
    extra[cat == 16] = 0
    nbits = lengths[cat] + np.where(cat == 16, 0, cat)
    word = (codes[cat] << np.where(cat == 16, 0, cat)) | extra
    # the bit stream: every word's bits, most significant first
    width = int(nbits.max())
    pos = np.arange(width)[None, :]
    take = pos >= (width - nbits)[:, None]
    bits = ((word[:, None] >> (width - 1 - pos)) & 1)[take].astype(np.uint8)
    bits = np.concatenate([bits, np.ones((-bits.size) % 8, np.uint8)])    # pad with ones
    data = np.packbits(bits)
    ff = np.flatnonzero(data == 0xFF)
    data = np.insert(data, ff + 1, 0).tobytes()                           # byte stuffing
    h, w = img.shape
    bits_per_len = [int((lengths == length).sum()) for length in range(1, 17)]
    dht = bytes([0x00] + bits_per_len + symbols)
    out = bytearray(b"\xff\xd8")
    out += b"\xff\xc4" + struct.pack(">H", 2 + len(dht)) + dht
    out += b"\xff\xc3" + struct.pack(">HBHHB", 11, 16, h, w, 1) + bytes([1, 0x11, 0])
    out += b"\xff\xda" + struct.pack(">HB", 8, 1) + bytes([1, 0x00, 1, 0, 0])
    out += data + b"\xff\xd9"
    return bytes(out)


def write_dng(path: Path, mosaic: np.ndarray, *, cfa: str = "RGGB", black: int = 2048, white: int = 15000,
              make: str = "Canon", model: str = "Canon EOS Sample", when: dt.datetime, exposure_s: float,
              iso: int = 100, focal_mm: float | None = None, f_number: float | None = None,
              gps: tuple[float, float, float] | None = None, compress: bool = True) -> None:
    """Write `mosaic` (H x W, 0-65535) as an uncompressed DNG. `when` is the camera clock (naive,
    as a camera writes it). `focal_mm` None: no lens data, as with a camera on a telescope."""
    img = np.ascontiguousarray(np.clip(np.rint(mosaic), 0, 65535).astype("<u2"))
    h, w = img.shape
    pix = ljpeg(img) if compress else img.tobytes()
    ifd0, exif, gpsd = _IFD(), _IFD(), _IFD()
    stamp = when.strftime("%Y:%m:%d %H:%M:%S")

    ifd0.add(254, LONG, 0)                                   # NewSubFileType: the main image
    ifd0.add(256, LONG, w)
    ifd0.add(257, LONG, h)
    ifd0.add(258, SHORT, 16)
    ifd0.add(259, SHORT, 7 if compress else 1)               # lossless JPEG, or none
    ifd0.add(262, SHORT, 32803)                              # CFA
    ifd0.add(271, ASCII, make)
    ifd0.add(272, ASCII, model)
    ifd0.add(274, SHORT, 1)
    ifd0.add(277, SHORT, 1)
    ifd0.add(322, LONG, w)                                   # one tile: the whole image
    ifd0.add(323, LONG, h)
    ifd0.add(324, LONG, 0)                                   # TileOffsets, set below
    ifd0.add(325, LONG, len(pix))
    ifd0.add(284, SHORT, 1)
    ifd0.add(305, ASCII, "AstroProc sample data")
    ifd0.add(306, ASCII, stamp)
    ifd0.add(33421, SHORT, [2, 2])                           # CFARepeatPatternDim
    ifd0.add(33422, BYTE, [CFA_CODES[c] for c in cfa.upper()])
    ifd0.add(34665, LONG, 0)                                 # Exif IFD, set below
    if gps:
        ifd0.add(34853, LONG, 0)                             # GPS IFD, set below
    ifd0.add(50706, BYTE, [1, 4, 0, 0])                      # DNGVersion
    ifd0.add(50707, BYTE, [1, 1, 0, 0])
    ifd0.add(50708, ASCII, f"{make} {model}")
    ifd0.add(50713, SHORT, [2, 2])                           # BlackLevelRepeatDim
    ifd0.add(50714, LONG, [black] * 4)
    ifd0.add(50717, LONG, white)
    ifd0.add(50721, SRATIONAL, COLOR_MATRIX)
    ifd0.add(50728, RATIONAL, [(1, 1), (1, 1), (1, 1)])    # AsShotNeutral: neutral
    ifd0.add(50778, SHORT, 21)                               # CalibrationIlluminant1: D65

    exif.add(33434, RATIONAL, [_rat(exposure_s)])
    if f_number:
        exif.add(33437, RATIONAL, [_rat(f_number, 100)])
    exif.add(34855, SHORT, int(iso))
    exif.add(36864, BYTE, list(b"0230"))
    exif.add(36867, ASCII, stamp)
    exif.add(36868, ASCII, stamp)
    exif.add(37521, ASCII, f"{when.microsecond // 10000:02d}")   # SubSecTimeOriginal (centiseconds)
    if focal_mm:
        exif.add(37386, RATIONAL, [_rat(focal_mm, 100)])
        exif.add(42036, ASCII, f"Sample {focal_mm:.0f}mm lens")
    if gps:
        lat, lon, alt = gps
        gpsd.add(0, BYTE, [2, 3, 0, 0])
        gpsd.add(1, ASCII, "N" if lat >= 0 else "S")
        gpsd.add(2, RATIONAL, _dms(lat))
        gpsd.add(3, ASCII, "E" if lon >= 0 else "W")
        gpsd.add(4, RATIONAL, _dms(lon))
        gpsd.add(5, BYTE, [0 if alt >= 0 else 1])
        gpsd.add(6, RATIONAL, [_rat(abs(alt), 100)])

    # layout: header | IFD0 | Exif IFD | GPS IFD | pixels
    off0 = 8
    off_exif = off0 + ifd0.size()
    off_gps = off_exif + exif.size()
    off_pix = off_gps + (gpsd.size() if gps else 0)
    off_pix += off_pix & 1
    ifd0.add(34665, LONG, off_exif)
    if gps:
        ifd0.add(34853, LONG, off_gps)
    ifd0.add(324, LONG, off_pix)

    out = bytearray(b"II*\0" + struct.pack("<I", off0))
    out += ifd0.build(off0)
    out += exif.build(off_exif)
    if gps:
        out += gpsd.build(off_gps)
    out += b"\0" * (off_pix - len(out))
    out += pix
    path.parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_bytes(bytes(out))
