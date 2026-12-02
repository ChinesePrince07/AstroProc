"""How many frames to work on at once, from the memory that is free.

Each worker process holds full-resolution sums and one frame in flight. Measured on a test
frame, a stacking worker needs about 145 bytes per sensor pixel with double-precision sums and
120 with single precision, plus ~150 MB for Python itself; the main process holds the
combined sums too. For an 18-megapixel camera that is ~2.8 GB per stacking worker.
"""
from __future__ import annotations

import ctypes
import os
import sys

OVERHEAD = 150e6                 # a Python worker with numpy/OpenCV loaded
BYTES_PER_PX = {                 # per worker, per sensor pixel
    "inventory": 30, "locate": 45, "pattern": 40,
    "stack_double": 145, "stack_single": 120,
}
PARENT_PER_PX = {"stack_double": 150, "stack_single": 100, "pattern_frame": 3}


def available_ram() -> float | None:
    """Memory the system can give without swapping, bytes (None if unknown)."""
    try:
        if sys.platform.startswith("linux"):
            with open("/proc/meminfo") as fh:
                for line in fh:
                    if line.startswith("MemAvailable:"):
                        return float(line.split()[1]) * 1024
        elif os.name == "nt":
            class MS(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            m = MS()
            m.dwLength = ctypes.sizeof(MS)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
                return float(m.ullAvailPhys)
        elif sys.platform == "darwin":
            import subprocess
            out = subprocess.run(["vm_stat"], capture_output=True, text=True, timeout=5).stdout
            page = 4096
            free = 0
            for line in out.splitlines():
                if "page size of" in line:
                    page = int(line.split("page size of")[1].split()[0])
                for key in ("Pages free", "Pages inactive", "Pages speculative"):
                    if line.startswith(key):
                        free += int(line.split(":")[1].strip().rstrip("."))
            return float(free * page) if free else None
    except (OSError, ValueError, AttributeError):
        return None
    return None


def gb(x: float) -> str:
    return f"{x / 1e9:.1f} GB"


def plan(kind: str, pixels: int, requested: int = 0, cap: int = 3, parent_bytes: float = 0.0,
         reporter=None, what: str = "", avail: float | None = None) -> int:
    """Workers for a step: the setting if given (with a warning when it won't fit), otherwise as
    many as the CPU allows (up to cap) and free memory holds."""
    cpu = max(1, (os.cpu_count() or 2) - 1)
    per = OVERHEAD + BYTES_PER_PX[kind] * pixels
    avail = available_ram() if avail is None else avail
    if requested:
        n = int(requested)
        if avail and parent_bytes + n * per > 0.9 * avail and reporter:
            reporter.warning(f"{what or kind}: {n} workers need about {gb(parent_bytes + n * per)} but "
                             f"{gb(avail)} is free; expect swapping (fewer workers: --workers 1)")
        return n
    n = min(cap, cpu)
    if avail:
        fit = int((0.85 * avail - parent_bytes) // per)
        if fit < n:
            n = max(1, fit)
            if reporter:
                if fit < 1:
                    reporter.warning(f"{what or kind}: needs about {gb(parent_bytes + per)} and only "
                                     f"{gb(avail)} is free; close other programs if this is slow or fails")
                else:
                    reporter.info(f"{what or kind}: {n} worker{'s' if n > 1 else ''} "
                                  f"({gb(per)} each, {gb(avail)} free)")
    return n


def sum_precision(setting: str, pixels: int, workers_wanted: int, avail: float | None = None) -> str:
    """"double" or "single" sums for the stack: double unless memory is short ("auto")."""
    s = str(setting or "auto").lower()
    if s in ("double", "single"):
        return s
    avail = available_ram() if avail is None else avail
    if not avail:
        return "double"
    need = PARENT_PER_PX["stack_double"] * pixels + max(1, workers_wanted) * (
        OVERHEAD + BYTES_PER_PX["stack_double"] * pixels)
    return "double" if need <= 0.85 * avail else "single"


# --------------------------------------------------------------------------- stacking in bands of rows
# A tool's stack in bands (astrocore.stack.two_pass) has its own measured memory model, bytes per
# sensor pixel: {"worker_fixed", "worker_band", "parent_loop_fixed", "parent_loop_band",
# "parent_pictures"}. A worker holds the whole frame being warped (fixed) and its band's sums and
# warped rows (shrinks with the bands); the main process peaks either while stacking (the full-size
# results and a band's sums) or while writing the pictures, whichever is larger.
MAX_BANDS = 64


def band_memory(px: int, bands: int, model: dict) -> tuple[float, float]:
    """(bytes per worker, bytes in the main process) for stacking px sensor pixels in `bands` bands."""
    per = OVERHEAD + (model["worker_fixed"] + model["worker_band"] / bands) * px
    parent = max(model["parent_pictures"], model["parent_loop_fixed"] + model["parent_loop_band"] / bands) * px
    return per, parent


def plan_bands(setting, px: int, model: dict, avail: float | None = None) -> int:
    """How many bands of rows to stack in: the setting if it is a number, otherwise ("auto") 1 when
    one worker and the main process fit in free memory, else the fewest bands with which they do
    (each band reads every frame again, so bands cost time); when nothing fits, the fewest within
    5 % of the least memory."""
    try:
        return max(1, int(setting))
    except (TypeError, ValueError):
        pass
    if not avail:
        return 1
    for b in range(1, MAX_BANDS + 1):
        if sum(band_memory(px, b, model)) <= 0.85 * avail:
            return b
    least = sum(band_memory(px, MAX_BANDS, model))
    return next(b for b in range(1, MAX_BANDS + 1) if sum(band_memory(px, b, model)) <= 1.05 * least)


def band_workers(requested: int, px: int, bands: int, model: dict, cap: int, avail: float | None = None) -> int:
    """Workers for a stack in bands: the setting if given, else as many as the CPU allows (up to cap)
    and free memory holds at that band size."""
    if requested:
        return int(requested)
    n = min(cap, max(1, (os.cpu_count() or 2) - 1))
    if avail:
        per, parent = band_memory(px, bands, model)
        n = max(1, min(n, int((0.85 * avail - parent) // per)))
    return n


def stack_plan(setting, requested_workers: int, px: int, model: dict, kind: str, cap: int, reporter=None,
               what: str = "stacking", avail: float | None = None) -> tuple[int, int]:
    """(bands, workers) for a stack: whole frames with plan()'s workers when one worker fits, else the
    fewest bands that fit and the workers at that size, with a note in the log."""
    avail = available_ram() if avail is None else avail
    bands = plan_bands(setting, px, model, avail)
    if bands == 1:
        return 1, plan(kind, px, requested_workers, cap=cap, parent_bytes=PARENT_PER_PX[kind] * px,
                       reporter=reporter, what=what, avail=avail)
    workers = band_workers(requested_workers, px, bands, model, cap, avail)
    if reporter:
        per, parent = band_memory(px, bands, model)
        msg = (f"{what} in {bands} bands of rows, {workers} worker{'s' if workers > 1 else ''} "
               f"(about {gb(parent + workers * per)}" + (f", {gb(avail)} free)" if avail else ")"))
        if avail and parent + per > 0.85 * avail:
            reporter.warning(msg + ": still more than is free; close other programs if this is slow or fails")
        else:
            reporter.info(msg + ": each band reads every frame again")
    return bands, workers



# --------------------------------------------------------------------------- a rough rule

def workers_for(per_worker_gb: float, cap: int, reserve_gb: float = 1.5, frame_mpix: float | None = None) -> int:
    """How many worker processes fit: CPUs - 1, at most `cap`, and only as many as free memory
    allows (each needs about per_worker_gb, scaled for frames other than ~8 megapixels).
    A rough rule for steps that have not been measured; `plan` is the measured one."""
    n = max(1, min(cap, (os.cpu_count() or 2) - 1))
    avail = available_ram()
    if avail is not None:
        need = per_worker_gb * ((frame_mpix or 8.3) / 8.3)
        n = max(1, min(n, int((avail / 1e9 - reserve_gb) // max(need, 0.1))))
    return n
