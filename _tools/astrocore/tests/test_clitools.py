"""astrocore.clitools: the command-line pieces the frame tools share."""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from astrocore import clitools  # noqa: E402


class Rep:
    json_mode = True

    def __init__(self):
        self.events = []

    def error(self, msg):
        self.events.append(("error", msg))

    def warning(self, msg, items=None):
        self.events.append(("warning", msg, items))

    def review_needed(self, msg, outputs):
        self.events.append(("review", msg, outputs))

    def run_done(self, status, outputs):
        self.events.append(("done", status, outputs))


def test_parser_pieces():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="command")
    run = sub.add_parser("run")
    clitools.add_output_args(run, "results folder", metavars=True)
    clitools.add_set_arg(run)
    clitools.add_gear_args(run, "the one matched", "carry on")
    clitools.add_site_name_arg(run)
    clitools.add_list_parser(sub, "list them", "the library")
    a = p.parse_args(["run", "--out", "o", "--workers", "3", "--json", "--set", "a.b=1", "--set", "c.d=2",
                      "--gear-confirmed", "--site-name", "Home"])
    assert (a.out, a.workers, a.json, a.overwrite, a.sets) == (Path("o"), 3, True, False, ["a.b=1", "c.d=2"])
    assert (a.gear_setup, a.gear_confirmed, a.site_name) == ("auto", True, "Home")
    a = p.parse_args(["list", "--root", "lib"])
    assert (a.root, a.config, a.sets, a.json) == (Path("lib"), None, [], False)
    assert "DIR" in run.format_help() and "--out DIR" in run.format_help()


def test_info_or_init(tmp_path, capsys):
    written = []
    ns = argparse.Namespace
    assert clitools.info_or_init(ns(command="info"), lambda: {"tool": "x"}, written.append) == 0
    assert '"tool": "x"' in capsys.readouterr().out
    f = tmp_path / "s.json"
    assert clitools.info_or_init(ns(command="init-config", file=f), dict, written.append) == 0
    assert written == [f] and f"Wrote default settings to {f}" in capsys.readouterr().out
    assert clitools.info_or_init(ns(command="run"), dict, written.append) is None


def test_settings_root_warn_pause_fail(tmp_path):
    rep = Rep()
    assert clitools.settings_or_error(rep, lambda a: {"a": a}, 1) == {"a": 1}

    def bad(_):
        raise ValueError("no such key")
    assert clitools.settings_or_error(rep, bad, None) is None
    assert rep.events[-1] == ("error", "bad config: no such key")
    assert clitools.root_or_error(rep, tmp_path) and not clitools.root_or_error(rep, tmp_path / "nope")
    warned = set()
    assert clitools.warn_ignored(rep, ["x", "y"], warned, "old") == ["x", "y"]
    assert clitools.warn_ignored(rep, ["x", "y", "z"], warned, "old") == ["z"]
    assert clitools.warn_ignored(rep, ["x"], warned, "old") == []
    rep.events.clear()
    assert clitools.paused(rep, "look", {"a": 1}, {"b": 2}) == clitools.EXIT_PAUSED
    assert rep.events == [("review", "look", {"b": 2}), ("done", "paused", {"a": 1})]
    rep.events.clear()
    assert clitools.failed(rep, KeyError("k"), {}) == clitools.EXIT_FAILED
    assert rep.events == [("error", "KeyError: 'k'"), ("done", "error", {})]
