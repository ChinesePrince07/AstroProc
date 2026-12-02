"""Choosing what to process: --only ids and the list command's items (astrocore.choose)."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from astrocore import choose, sessions as S  # noqa: E402


def test_parse_only():
    assert choose.parse_only(None) is None and choose.parse_only([]) is None
    got = choose.parse_only(["M42 - Orion/2022-01-03", "M42 - Orion/2022-02-10; M45 - Pleiades", "M78\\2022-01-03"])
    assert got == {"m42 - orion": {"2022-01-03", "2022-02-10"}, "m45 - pleiades": None, "m78": {"2022-01-03"}}
    # a whole target wins over some of its nights, in either order
    assert choose.parse_only(["M42/2022-01-03", "M42"]) == {"m42": None}
    assert choose.parse_only(["M42", "M42/2022-01-03"]) == {"m42": None}


def test_session_items():
    ss = [SimpleNamespace(object="M42", night=n, files=[1] * k, small=False) for n, k in (("2022-02-10", 3), ("2022-01-03", 5))]
    ss.append(SimpleNamespace(object="M45", night="2022-10-29", files=[1], small=True))
    items = choose.session_items(ss, lambda s: "x_processed" if s.night == "2022-01-03" else None)
    assert [i["id"] for i in items] == ["M42", "M42/2022-01-03", "M42/2022-02-10", "M45", "M45/2022-10-29"]
    assert items[0] == {"id": "M42", "parent": None, "label": "M42", "kind": "target",
                        "detail": "2 nights, 8 frames", "done": None}
    assert items[1]["parent"] == "M42" and items[1]["done"] == "x_processed" and items[1]["detail"] == "5 frames"
    assert items[4]["detail"] == "1 frames, small set"
    json.dumps(items)


def test_newest_integrated_by_nights(tmp_path):
    base = tmp_path / "M42" / "combined"
    for stamp, nights in (("20261101-1000", ["2022-01-03", "2022-02-10"]), ("20261102-1000", ["2022-02-10"])):
        f = base.parent / f"combined_processed-{stamp}_v0.12.0"
        f.mkdir(parents=True)
        (f / "integrate.json").write_text(json.dumps({"nights": nights}))
    newest = S.newest_integrated(base)
    assert newest.name == "combined_processed-20261102-1000_v0.12.0"
    assert S.newest_integrated(base, ["2022-02-10", "2022-01-03"]).name == "combined_processed-20261101-1000_v0.12.0"
    assert S.newest_integrated(base, ["2022-02-10"]) == newest
    assert S.newest_integrated(base, ["2023-01-01"]) is None
