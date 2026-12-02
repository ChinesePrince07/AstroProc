"""Builds a minimal Canon CR3-like file (ISO media boxes with CMT1/CMT2 TIFF blocks) for tests."""
from __future__ import annotations

import struct


def _tiff(entries: list[tuple[int, int, object]]) -> bytes:
    """Little-endian TIFF with one IFD. entries: (tag, type, value); types 2 ASCII, 3 SHORT, 5 RATIONAL."""
    n = len(entries)
    ifd_size = 2 + 12 * n + 4
    data_off = 8 + ifd_size
    ifd = struct.pack("<H", n)
    extra = b""
    for tag, typ, val in sorted(entries):
        if typ == 2:
            b = str(val).encode() + b"\0"
            cnt = len(b)
            if cnt <= 4:
                ifd += struct.pack("<HHI", tag, typ, cnt) + b.ljust(4, b"\0")
            else:
                ifd += struct.pack("<HHII", tag, typ, cnt, data_off + len(extra))
                extra += b
        elif typ == 3:
            ifd += struct.pack("<HHIHH", tag, typ, 1, int(val), 0)
        elif typ == 5:
            num, den = val
            ifd += struct.pack("<HHII", tag, typ, 1, data_off + len(extra))
            extra += struct.pack("<II", num, den)
    ifd += struct.pack("<I", 0)
    return b"II*\0" + struct.pack("<I", 8) + ifd + extra


def _box(kind: bytes, payload: bytes) -> bytes:
    return struct.pack(">I", 8 + len(payload)) + kind + payload


def fake_cr3(model: str, exposure: tuple[int, int], iso: int, when: str, focal: tuple[int, int]) -> bytes:
    cmt1 = _tiff([(0x0110, 2, model)])
    cmt2 = _tiff([(0x829A, 5, exposure), (0x8827, 3, iso), (0x9003, 2, when), (0x920A, 5, focal)])
    uuid = b"\x85\xc0\xb6\x87\x82\x0f\x11\xe0\x81\x11\xf4\xce\x46\x2b\x6a\x48"
    moov = _box(b"moov", _box(b"uuid", uuid + _box(b"CNCV", b"CanonCR3_001/01.09.00/00.00.00")
                                  + _box(b"CMT1", cmt1) + _box(b"CMT2", cmt2)))
    return _box(b"ftyp", b"crx \x00\x00\x00\x01crx isom") + moov + _box(b"mdat", b"\0" * 64)


def fake_raf(model: str, exposure: tuple[int, int], iso: int, when: str, focal: tuple[int, int]) -> bytes:
    """A minimal Fuji RAF-like file: 'FUJIFILMCCD-RAW' header pointing at a JPEG with an EXIF block."""
    tiff = _tiff([(0x0110, 2, model), (0x829A, 5, exposure), (0x8827, 3, iso), (0x9003, 2, when),
                  (0x920A, 5, focal)])
    app1 = b"Exif\0\0" + tiff
    jpg = b"\xff\xd8\xff\xe1" + struct.pack(">H", len(app1) + 2) + app1 + b"\xff\xd9"
    head = b"FUJIFILMCCD-RAW 0201FF383501" + model.encode().ljust(32, b"\0")
    head = head.ljust(84, b"\0")
    off = 160
    head += struct.pack(">II", off, len(jpg))
    return head.ljust(off, b"\0") + jpg
