"""Gaia download: VizieR's mirrors are tried in turn, and an offline run stops asking."""
import urllib.request

from astrocore import gaia

ANSWER = "#\nRA_ICRS\tDE_ICRS\tGmag\tBP-RP\n" + "\n".join(f"83.{i:02d}\t-5.4\t10.{i}\t0.8" for i in range(20))


class _Resp:
    def __init__(self, text): self.text = text
    def read(self): return self.text.encode()
    def __enter__(self): return self
    def __exit__(self, *a): return False


def test_next_mirror_when_one_fails(monkeypatch, tmp_path):
    monkeypatch.setattr(gaia, "_OFFLINE", "")
    asked = []

    def fake(url, timeout=0):
        asked.append(url.split("/viz-bin")[0])
        if "unistra" in url:
            raise OSError("timed out")
        return _Resp(ANSWER)
    monkeypatch.setattr(urllib.request, "urlopen", fake)
    r = gaia.fetch_catalog(83.8, -5.4, 0.5, 14, tmp_path)
    assert r["ok"] and "harvard" in r["source"] and len(asked) == 2
    assert gaia.fetch_catalog(83.8, -5.4, 0.5, 14, tmp_path)["source"].startswith("cache")


def test_offline_gives_up_once(monkeypatch, tmp_path):
    monkeypatch.setattr(gaia, "_OFFLINE", "")
    asked = []

    def fake(url, timeout=0):
        asked.append(url)
        raise OSError("no route")
    monkeypatch.setattr(urllib.request, "urlopen", fake)
    r = gaia.fetch_catalog(83.8, -5.4, 0.5, 14, tmp_path)
    assert not r["ok"] and "firewall" in r["error"] and len(asked) == len(gaia.MIRRORS)
    r2 = gaia.fetch_catalog(10.0, 41.0, 0.5, 14, tmp_path)
    assert not r2["ok"] and len(asked) == len(gaia.MIRRORS)          # no new attempts


def test_wide_field_asked_in_small_cones(monkeypatch, tmp_path):
    """A 200 mm field (radius ~3.5 degrees) is asked for in ~1-degree cones; duplicates merged."""
    monkeypatch.setattr(gaia, "_OFFLINE", "")
    asked = []

    def fake(url, timeout=0):
        asked.append(url)
        return _Resp(ANSWER)                 # every cone answers the same 20 stars
    monkeypatch.setattr(urllib.request, "urlopen", fake)
    r = gaia.fetch_catalog(83.8, -5.4, 3.5, 12, tmp_path)
    assert r["ok"] and len(asked) > 5 and "cones" in r["source"]
    assert len(r["stars"]) == 20                                     # each star once
    assert all("c.rd=1.25" in u for u in asked)
