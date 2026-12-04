"""The setup check: _tools/doctor.py (the checks and their fixes) and AstroProc's Check setup window.

    python tests/doctor_check.py

Made-up tool folders and answers; no network. The window part needs PySide6 (real Qt, offscreen) and
is skipped without it.
"""
import io
import json
import os
import shutil
import sys
import tempfile
import time
from collections import namedtuple
from contextlib import redirect_stdout
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["ASTROGUI_HOME"] = tempfile.mkdtemp(prefix="astrogui_home_")
os.environ.pop("ASTROPROC_HOME", None)
os.environ["ASTROGUI_NO_OPEN"] = "1"
for var in ("ASTRO_GEAR", "ASTRO_SITE"):
    os.environ.pop(var, None)
GUI = Path(__file__).resolve().parent.parent
REAL_TOOLS = GUI.parent
sys.path.insert(0, str(GUI))
sys.path.insert(0, str(REAL_TOOLS))

import doctor  # noqa: E402
from astrogui.core import doctor as core  # noqa: E402

fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


def by_name(checks):
    return {c.name: c for c in checks}


tmp = Path(tempfile.mkdtemp(prefix="doctorcheck_"))
tools = tmp / "_tools"
(tools / "astrocore" / "astrocore").mkdir(parents=True)
for f in ("gear.py", "site.py"):
    shutil.copy(REAL_TOOLS / "astrocore" / "astrocore" / f, tools / "astrocore" / "astrocore" / f)


def fake_tool(name, requirements="", info_exit=0):
    folder = tools / name
    (folder / name).mkdir(parents=True)
    (folder / "requirements.txt").write_text(requirements)
    (folder / name / "__init__.py").write_text("")
    (folder / name / "__main__.py").write_text(
        f"import sys\nprint('{{}}')\nif {info_exit}: sys.exit('boom: broken tool')\n")


fake_tool("goodproc")
fake_tool("badproc", "no-such-package-xyz>=1  # a comment\n# another\n")
fake_tool("crashproc", info_exit=1)
fake_tool("bareproc")
overrides = {n: f'"{sys.executable}"' for n in ("goodproc", "badproc", "crashproc")}

twice = tools / "markproc"
twice.mkdir()
(twice / "requirements.txt").write_text('Some-Pkg<2; python_version < "3.12"\nSome-Pkg; python_version >= "3.12"\n')
check(doctor.requirements(twice) == ["Some-Pkg"], "a package listed once per Python version is checked once")
shutil.rmtree(twice)

# ---- tools
envs = doctor.tool_envs(tools, overrides)
check([e.name for e in envs] == ["badproc", "bareproc", "crashproc", "goodproc"],
      "tool folders are found (astrocore, with no requirements of its own to run, isn't one)")
got = by_name(doctor.check_tools(envs, tools))
check(got["goodproc"].status == "ok", "a tool whose Python has what it needs is ok")
check(got["badproc"].status == "fail" and "no-such-package-xyz" in got["badproc"].detail,
      "a missing package fails and is named")
check(got["crashproc"].status == "fail" and "broken tool" in got["crashproc"].detail,
      "a tool that doesn't start fails with its message")
check(got["bareproc"].status == "fail" and "setup" in got["bareproc"].fix, "no .venv fails; the fix is setup")
no = by_name(doctor.check_tools([doctor.ToolEnv("goodproc", tools / "goodproc", [str(tmp / "nopython")])], tools))
check(no["goodproc"].status == "fail" and "doesn't run" in no["goodproc"].detail, "a Python that doesn't run fails")
check(doctor.check_tools([], tools)[0].status == "fail", "no tools at all fails")
real = doctor.run
doctor.run = lambda *a, **k: (0, json.dumps({"python": [3, 12, 1], "missing": ["pytest"], "broken": {}}), "")
one = doctor.check_tool(doctor.ToolEnv("x", tools / "bareproc", ["py"]))
check([c.status for c in one] == ["ok", "ok"] and "pytest" in one[1].name and "Not needed to process" in one[1].detail,
      "missing pytest is not counted as a problem or a warning (processing doesn't need it)")
two = doctor._one_pytest_line([doctor.Check("Tools", n, "ok", "ready") for n in ("aproc", "bproc")]
                              + [doctor.Check("Tools", f"{n}: pytest", "ok", "not installed", "setup") for n in ("aproc", "bproc")])
check(len(two) == 3 and two[2].status == "ok" and "aproc, bproc" in two[2].detail and "process" in two[2].detail,
      f"tools missing pytest are one line, not one each ({[c.name for c in two]})")
doctor.run = lambda *a, **k: (0, json.dumps({"python": [3, 14, 0], "missing": [], "broken": {}}), "")
check(doctor.check_tool(doctor.ToolEnv("x", tools / "bareproc", ["py"]))[0].status == "warn",
      "a Python setup doesn't support is a warning")
doctor.run = lambda *a, **k: (0, json.dumps({"python": [3, 13, 0], "missing": [],
                                            "broken": {"numpy": "ImportError: DLL load failed"}}), "")
b = doctor.check_tool(doctor.ToolEnv("x", tools / "bareproc", ["py"]))[0]
check(b.status == "fail" and "DLL load failed" in b.detail, "a package that doesn't load fails")
doctor.run = real

# ---- disk and library
Usage = namedtuple("Usage", "total used free")
lib = tmp / "Photos"
lib.mkdir()
for free, want in ((500, "ok"), (10, "warn"), (1, "fail")):
    c = by_name(doctor.check_disk(str(lib), tools, usage=lambda p: Usage(1000 * doctor.GB, 0, free * doctor.GB)))  # noqa: B023 (used in this iteration)
    check(c["library disk"].status == want, f"{free} GB free is {want}")
c = by_name(doctor.check_disk(str(lib), tools))
check(c["photo library"].status == "ok" and not list(lib.iterdir()),
      "the library is tested for writing and left as it was (no _processed made)")
check(by_name(doctor.check_disk("", tools))["photo library"].status == "warn", "no library chosen: warning")
check(by_name(doctor.check_disk(str(tmp / "gone"), tools))["photo library"].status == "fail",
      "a library that isn't there fails")

# ---- gear and site
check(doctor.check_gear(tools).status == "warn", "no gear file: warning")
(tools / "astro_gear.json").write_text("{not json")
check(doctor.check_gear(tools).status == "fail", "a broken gear file fails")
shutil.copy(REAL_TOOLS / "sample_data" / "sample_gear.json", tools / "astro_gear.json")
g = doctor.check_gear(tools)
check(g.status == "ok", f"the sample library's gear file is ok ({g.detail})")
check(doctor.check_site(tools).status == "warn", "no site file: warning")
(tools / "astro_site.json").write_text("[1]")
check(doctor.check_site(tools).status == "fail", "a broken site file fails")
shutil.copy(REAL_TOOLS / "astro_site.example.json", tools / "astro_site.json")
s = doctor.check_site(tools)
check(s.status == "ok" and "51." not in s.detail, "a saved site is ok, and its coordinates are never reported")

# ---- ASTAP
check(doctor.check_astap([], tools, "")[0].status == "skip", "ASTAP isn't looked for without a tool's Python")
astap = tmp / "astap" / "astap_cli"
astap.parent.mkdir()
astap.write_text("")
fake_tool("deepskyproc")
(tools / "deepskyproc" / "deepskyproc_settings.json").write_text(
    json.dumps({"platesolve": {"astap_path": str(tmp / "nowhere")}}))
envs = [doctor.ToolEnv("deepskyproc", tools / "deepskyproc", [sys.executable])]
check(doctor.astap_settings(envs)[1][0] == "deepskyproc", "a tool's own astap_path is checked too")
doctor.run = lambda *a, **k: (0, json.dumps([["", str(astap)], ["deepskyproc", None]]), "")
a = doctor.check_astap(envs, tools, "")
check(a[0].status == "warn" and "star database" in a[0].detail, "ASTAP without a star database: warning")
check(a[1].status == "warn" and "deepskyproc_settings.json" in a[1].fix, "a wrong astap_path names the file to fix")
(astap.parent / "d50_0101.1476").write_text("")
check(doctor.check_astap(envs, tools, "")[0].status == "ok", "ASTAP with a database is ok")
doctor.run = real

# the real probes, with a stand-in astrocore laid out as the real one is (_tools/astrocore/astrocore)
os.environ.pop("ASTROCORE_PATH", None)
pkg = tools / "astrocore" / "astrocore"
(pkg / "__init__.py").write_text("")
(pkg / "platesolve.py").write_text(
    f"def find_astap(settings, library):\n    return settings['platesolve'].get('astap_path') or {str(astap)!r}\n")
(pkg / "skyimage.py").write_text("def _download(url, timeout):\n    return b'\\xff\\xd8\\xff stand-in'\n")
a = doctor.check_astap(envs, tools, "")
check(a[0].status == "ok" and str(astap) in a[0].detail, f"ASTAP is found with the tools' astrocore ({a[0].detail})")
sky = doctor.Service("s", "Sky", ("deepskyproc",), "a test", ("http://127.0.0.1:9/x",), "image", True)
check(doctor.probe_service(sky, envs, tools, 5).status == "ok",
      "sky pictures are asked for the way the tools do (astrocore's certificate fallbacks)")

# ---- online services: what each answer becomes
svc = {s.key: s for s in doctor.SERVICES}
c = doctor.service_check(svc["vizier-deepskyproc"], [["vizier.cds.unistra.fr", "http", "HTTP 404"],
                                                     ["vizier.cfa.harvard.edu", "ok", ""]], "deepskyproc",
                         ["py.exe"], True)
check(c.status == "ok" and "cfa.harvard" in c.detail and "404" in c.detail, "a mirror answering is enough")
for kind, word in (("certificate", "truststore"), ("blocked", "firewall"), ("timeout", "firewall"),
                   ("proxy", "HTTPS_PROXY"), ("dns", "DNS")):
    c = doctor.service_check(svc["horizons"], [["ssd.jpl.nasa.gov", kind, "why"]], "astroplan", ["py.exe"], True)
    check(c.status == "fail" and word in c.fix, f"{kind}: a problem whose fix mentions {word}")
c = doctor.service_check(svc["horizons"], [["h", "http", "HTTP 503"]], "astroplan", ["py"], True)
check(c.status == "warn", "the service's own error is a warning")
c = doctor.service_check(svc["hips2fits"], [["h", "blocked", "refused"]], "astroplan", ["py"], True)
check(c.status == "warn", "the backup sky service is never more than a warning")
c = doctor.service_check(svc["vizier-cometproc"], [["a", "http", "HTTP 404"], ["b", "certificate", "bad"]],
                         "cometproc", ["py"], True)
check(c.status == "fail" and "Certificate" in c.fix, "the reason you can fix wins over a server's error")

# the real probe, in a real Python, against a port nothing listens on
dead = doctor.Service("dead", "Dead", ("nobody",), "a test", ("http://127.0.0.1:9/x",), "text:x")
saved = {k: os.environ.pop(k) for k in list(os.environ) if k.lower().endswith("_proxy")}
c = doctor.probe_service(dead, [], tools, 5)
os.environ.update(saved)
check(c.status == "fail" and "firewall" in c.fix and "asked with this Python" in c.detail,
      f"a refused connection is read as blocked ({c.detail})")

# ---- the command line
for t in ("badproc", "crashproc", "bareproc", "deepskyproc"):
    shutil.rmtree(tools / t)
out = io.StringIO()
with redirect_stdout(out):
    code = doctor.main(["--tools", str(tools), "--root", str(lib), "--offline", "--json",
                        "--python", f"goodproc={sys.executable}"])
events = [json.loads(ln) for ln in out.getvalue().splitlines()]
check([e["group"] for e in events if e["event"] == "group"] == doctor.GROUPS, "--json: every group, in order")
check(events[-1]["event"] == "done" and code == (1 if events[-1]["fail"] else 0), "--json ends with the totals")
(tools / "astro_gear.json").write_text("{")
with redirect_stdout(io.StringIO()) as out:
    code = doctor.main(["--tools", str(tools), "--root", str(lib), "--offline"])
check(code == 1 and "[FAIL] gear file" in out.getvalue() and "fix:" in out.getvalue(),
      "a problem gives exit code 1 and its fix in the text")
(Path(os.environ["ASTROGUI_HOME"]) / "settings.json").write_text(json.dumps({"library": str(lib)}))
with redirect_stdout(io.StringIO()) as out:
    doctor.main(["--tools", str(tools), "--offline"])
check(str(lib) in out.getvalue(), "without --root, the library chosen in AstroProc is checked")

# ---- AstroProc's side
shutil.copy(REAL_TOOLS / "doctor.py", tools / "doctor.py")
argv = core.command(tools, "", {"goodproc": "py -3.13"}, online=False, python=[sys.executable])
check("--offline" in argv and "goodproc=py -3.13" in argv and argv[argv.index("--root") + 1] == "",
      "AstroProc passes its library, Pythons and the online choice")
try:
    core.command(tmp, "", python=["x"])
    check(False, "a tools folder without doctor.py says so")
except core.DoctorUnavailable as e:
    check("doctor.py" in str(e), "a tools folder without doctor.py says so")
text = core.report_text([{"group": "Tools", "name": "a", "status": "fail", "detail": "d", "fix": "f"}], "s", "1")
check("[Problem] a: d" in text and "Fix: f" in text, "the copied report holds the result and the fix")

events, done = [], []
r = core.DoctorRun(core.command(tools, str(lib), online=False, python=[sys.executable]), tools,
                   events.append, done.append)
r.start()
r.thread.join(60)
check(done == [""] and events and events[-1]["event"] == "done", "a run reads every answer")
done = []
r = core.DoctorRun([sys.executable, "-c", "raise SystemExit('nope')"], tools, events.append, done.append)
r.start()
r.thread.join(60)
check(len(done) == 1 and "nope" in done[0], "a check that stops early says why")

# ---- the window
try:
    from PySide6.QtWidgets import QApplication, QPushButton
except ImportError:
    print("SKIP: PySide6 is not installed (the window part)")
else:
    app = QApplication.instance() or QApplication([])
    from astrogui.ui.main_window import MainWindow
    (Path(os.environ["ASTROGUI_HOME"]) / "settings.json").write_text(
        json.dumps({"tools_dir": str(tools), "library": str(lib)}))

    def wait(cond, secs=60):
        end = time.time() + secs
        while not cond() and time.time() < end:
            app.processEvents()
            time.sleep(0.02)
        return cond()

    w = MainWindow()
    check(w.check_action.text() == "Check setup", "the toolbar has Check setup")
    w.check_action.trigger()
    d = w.doctor_dialog
    d.online.setChecked(False)
    d.stop()
    d.start()
    check(d.running and not d.again.isEnabled(), "while checking, Check again waits")
    check(wait(lambda: not d.running), "the check finishes")
    check(d.tree.topLevelItemCount() == len(doctor.GROUPS), "results are grouped")
    check(d.status.text() == d.summary_text and d.summary_text, "the totals are shown")
    first = next(c for c in d.checks if c["status"] == "fail")
    check(d.detail.toPlainText().startswith(first["name"] + ":") and "How to fix it" in d.detail.toPlainText(),
          "the first problem is picked, with its fix")
    d.copy.click()
    check("gear file" in QApplication.clipboard().text(), "Copy report puts the results on the clipboard")
    n = len(d.checks)
    d.again.click()
    check(wait(lambda: not d.running) and len(d.checks) == n, "Check again starts afresh")
    d.again.click()
    d.close()
    check(not d.running and d.run is None, "closing stops a running check")
    w.check_action.trigger()
    check(w.doctor_dialog is d and wait(lambda: not d.running), "opening it again reuses the window and checks")
    d.resize(420, 400)
    app.processEvents()
    check(d.minimumSizeHint().width() <= 420, f"the window can be narrow ({d.minimumSizeHint().width()} px)")
    check(any(b.text() == "Close" for b in d.findChildren(QPushButton)), "it has a Close button")
    d.close()
    w.close()

print(f"\n{len(fails)} failed" if fails else "\nall passed")
sys.exit(1 if fails else 0)
