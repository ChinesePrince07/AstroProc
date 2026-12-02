"""EXIF of many raw files, read once and remembered.

Finding nights and scanning the calibration library needs every file's EXIF
(date, ISO, exposure). Reading ~1000 files from a hard drive takes a while, so
results are kept in a small JSON cache keyed by path, size and modification
time (a changed file is read again).
"""
from __future__ import annotations

import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import frames as _frames


class ExifCache:
    def __init__(self, path: Path | None):
        self.path = Path(path) if path else None
        self.data: dict[str, dict] = {}
        self.dirty = False
        if self.path and self.path.exists():
            try:
                self.data = json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                self.data = {}

    @staticmethod
    def _key(p: Path) -> str:
        st = p.stat()
        return f"{p}|{st.st_size}|{int(st.st_mtime)}"

    def get_many(self, paths: list[Path], progress=None) -> dict[str, dict]:
        out: dict[str, dict] = {}
        todo = []
        for p in paths:
            try:
                k = self._key(p)
            except OSError:
                continue
            if k in self.data:
                out[str(p)] = self.data[k]
            else:
                todo.append((p, k))

        def read(item):
            p, k = item
            try:
                return p, k, _frames.read_exif(p)
            except Exception as e:  # noqa: BLE001 - unreadable file: remember that
                return p, k, {"error": str(e)}

        if todo:
            with ThreadPoolExecutor(max_workers=8) as pool:
                for i, (p, k, ex) in enumerate(pool.map(read, todo)):
                    self.data[k] = ex
                    out[str(p)] = ex
                    self.dirty = True
                    if progress:
                        progress(i + 1, len(todo))
        return out

    def save(self) -> None:
        if not (self.path and self.dirty):
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data), encoding="utf-8")
            os.replace(tmp, self.path)
            self.dirty = False
        except OSError:
            pass
