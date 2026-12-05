"""Per-capture preview/plots and the HTML gallery of all results."""
from __future__ import annotations

import html
import os
from pathlib import Path

import cv2
import numpy as np

from . import _lucky  # noqa: F401 - astrocore found and new enough, or a clear error
from astrocore.lucky.imgutil import to_lum, to_uint8
from astrocore.lucky.sources import imwrite


def _display(img):
    """Quick auto-stretch of a linear image for preview."""
    a = img.astype(np.float32)
    lum = to_lum(a)
    lo = float(np.percentile(lum, 5))
    hi = float(np.percentile(lum, 99.8))
    a = np.clip((a - lo) / max(hi - lo, 1e-6), 0, 1)
    if a.ndim == 2:
        a = cv2.cvtColor(a, cv2.COLOR_GRAY2BGR)
    return to_uint8(a)


def _label(img, text):
    out = img.copy()
    cv2.putText(out, text, (8, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 0, 0), 3, cv2.LINE_AA)
    cv2.putText(out, text, (8, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (235, 235, 235), 1, cv2.LINE_AA)
    return out


def preview(best, stacked, final, path, height=360):
    tiles = []
    for im, name in ((best, "best single frame"), (stacked, "stack (unsharpened)"), (final, "final")):
        if im is None:
            continue
        d = _display(im) if im is not final else to_uint8(np.atleast_3d(im) if im.ndim == 3 else cv2.cvtColor(im, cv2.COLOR_GRAY2BGR))
        s = height / d.shape[0]
        d = cv2.resize(d, (int(round(d.shape[1] * s)), height), interpolation=cv2.INTER_CUBIC if s > 1 else cv2.INTER_AREA)
        tiles.append(_label(d, name))
    imwrite(path, np.hstack(tiles))


def quality_plot(quality, valid, used, path, times=None, w=760, h=220):
    img = np.full((h, w, 3), 24, np.uint8)
    n = len(quality)
    if n == 0:
        imwrite(path, img)
        return
    q = np.asarray(quality, np.float64)
    lo = float(np.percentile(q[valid], 0.5)) if len(valid) else 0.0
    top = float(np.percentile(q[valid], 99.5)) if len(valid) else float(q.max() or 1)
    lo = max(0.0, lo - 0.1 * (top - lo))
    span = (top - lo) or 1.0
    usedset = np.zeros(n, bool)
    usedset[np.asarray(used, int)] = True
    validset = np.zeros(n, bool)
    validset[np.asarray(valid, int)] = True
    m, pw, ph = 40, w - 50, h - 40
    for i in range(n):
        x = m + int(i / max(n - 1, 1) * pw)
        y = h - 25 - int(np.clip((q[i] - lo) / span, 0, 1) * ph)
        col = (90, 200, 255) if usedset[i] else ((140, 140, 140) if validset[i] else (60, 60, 200))
        cv2.circle(img, (x, y), 1, col, -1)
    cv2.putText(img, "frame quality (orange = stacked, grey = rejected, red = no planet)", (m, 16),
                cv2.FONT_HERSHEY_SIMPLEX, 0.45, (220, 220, 220), 1, cv2.LINE_AA)
    cv2.putText(img, f"frame 0 .. {n - 1}", (m, h - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (180, 180, 180), 1)
    imwrite(path, img)


def write_json(path, obj):
    """Strict JSON (NaN -> null), numpy values converted."""
    from .events import write_json as _w
    _w(path, obj)


def gallery(out_root, results):
    """Static HTML index of every processed capture (newest session first)."""
    out_root = Path(out_root)
    rows = []
    for r in sorted(results, key=lambda r: (r.get("planet") or "", r.get("start_utc") or ""), reverse=False):
        out = Path(r.get("output", ""))
        fin = out / "final.png"
        prev = out / "preview.jpg"
        rel = lambda p: os.path.relpath(p, out_root).replace(os.sep, "/")
        warn = "; ".join(r.get("warnings", []))
        img = f'<a href="{html.escape(rel(prev))}"><img src="{html.escape(rel(fin))}" loading="lazy"></a>' \
            if fin.exists() else '<div class="na">no result</div>'
        st = r.get("stack") or {}
        vers = r.get("versions") or [r.get("output", "")]
        older = vers[:-1]
        vtxt = ""
        if older:
            links = " ".join(
                f'<a href="{html.escape(rel(Path(v) / "final.png"))}" title="{html.escape(Path(v).name)}">'
                f'v{k}</a>' for k, v in enumerate(older, 1))
            vtxt = f"<br>result {len(vers)} of {len(vers)} &middot; earlier: {links}"
        gif = out / "timelapse.gif"
        tl = f'<br><a href="{html.escape(rel(gif))}">rotation timelapse</a>' if gif.exists() else ""
        rows.append(f"""<figure class="card {html.escape(str(r.get('status','')))}">{img}
<figcaption><b>{html.escape(str(r.get('planet')))}</b> {html.escape(str(r.get('start_utc') or ''))}<br>
{html.escape(str(r.get('camera') or ''))} &middot; {html.escape(str(r.get('kind') or ''))}<br>
{st.get('frames_contributing', '–')} of {st.get('frames_total', '–')} frames &middot; {html.escape(str(r.get('status','')))}
{('<br><span class=w>' + html.escape(warn) + '</span>') if warn else ''}
{tl}{vtxt}<br><small>{html.escape(r.get('id',''))}</small></figcaption></figure>""")
    page = f"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Planetary results</title><style>
:root{{color-scheme:dark}}body{{background:#0d0f12;color:#ddd;font:14px system-ui,sans-serif;margin:16px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:14px}}
.card{{margin:0;background:#171a1f;border-radius:8px;padding:8px}}.card img{{width:100%;border-radius:4px;background:#000}}
.card.failed,.card.no_target{{opacity:.55}}.w{{color:#f0b35a}}small{{color:#888;word-break:break-all}}.na{{height:120px;display:grid;place-items:center;color:#666}}
</style></head><body><h1>Planetary results</h1><p style="color:#999">Newest result of each capture; earlier runs are kept in <code>_processed-…</code> folders next to it.</p><div class="grid">{''.join(rows)}</div></body></html>"""
    p = out_root / "index.html"
    p.write_text(page, encoding="utf-8")
    return p
