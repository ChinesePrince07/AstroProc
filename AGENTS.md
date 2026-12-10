# AGENTS.md: notes for AI coding assistants

This file is for any AI assistant (or person) working in this repository. It sums up the rules a change
has to follow and the traps that are easy to fall into. The full rules are in
[`CONTRIBUTING.md`](CONTRIBUTING.md). Where the two differ, CONTRIBUTING wins, and this file should be fixed.

## What this is

AstroProc is a suite of hands-off processing tools for astrophotography, plus one window (AstroProc)
that drives them. Each tool finds its own frames in a photo library, grades, calibrates, stacks and
finishes them, and writes the results into a `_processed` folder inside that library. MIT licence;
Python 3.10 and newer; Windows, macOS and Linux.

Everything is under `_tools/`, one folder per tool, each a Python package with its own `.venv`,
`requirements.txt`, `pyproject.toml`, `README.md`, `CHANGELOG.md` and `tests/`:

| Folder | What it is |
|---|---|
| `astrocore` | Code the tools share (calibration, stacking, gear and site files, events, plate solving, ephemerides). No command of its own. |
| `astrogui` | The AstroProc window (PySide6). It runs the tools as separate processes and knows them only through the interface. |
| `deepskyproc`, `cometproc`, `planetproc`, `eclipseproc`, `solarproc`, `lunarproc` | The processing tools |
| `astroplan` | The planner (what to shoot, when, with which gear) |
| `dev` | Maintainer scripts: `compare_runs.py` (byte-for-byte comparisons), `release_notes.py`, `bump.py` (versions from changelog fragments), `synthetic_night.py` (deep-sky test nights for any gear, with known answers), `docs_audit.py` (the docs checks) and `settings_tables.py` (each README's settings and options tables, from the code) |
| `docs` | `INSTALL.md`, `USER-GUIDE.md`, `LIBRARY.md`, `TROUBLESHOOTING.md`, `GLOSSARY.md`, `UI-STYLE-GUIDE.md`, `SYNTHETIC-NIGHT.md` and `RELEASE-AUDIT.md`; `build_site.py`, which builds the docs site |
| `sample_data` | A small synthetic photo library and the scripts that rebuild it |

Other key files:
- `_tools/astro-pipeline-interface.md`: the contract every tool follows (commands, `info`, `--json` events, exit codes, review points, output layout, the shared gear and site files).
- `_tools/ROADMAP.md`: what is planned and why. GitHub issues hold the state.
- `setup.bat`, `setup.command` and `setup.sh` (top level): the one-click setup, which builds every tool's `.venv`.
- `zensical.toml` (top level): the docs site, built from the repository's Markdown files by `_tools/docs/build_site.py` (CONTRIBUTING, *The docs site*).

## Rules for any change

1. **Read the interface before changing a tool's commands, events or outputs.** AstroProc and scripts depend on them. Exit codes: 0 ok, 1 nothing to process, 2 bad arguments or config, 3 paused for review, 4 stage failed.
2. **Input files are never modified.** A run writes only under `_processed` (or `--out`). Earlier results are never overwritten: every run writes a new folder stamped with its time and version.
3. **Code that more than one tool needs goes in `astrocore`.** A tool keeps only what is its own. When a tool starts to need a newer astrocore, raise its minimum in four places: its `astrocore.require(...)` call (in its `__init__.py`; eclipseproc's is in `gearcheck.py`), the comment in its `requirements.txt`, its `pyproject.toml`, and the `requires` text in its `info` (`tool_info()`).
4. **Add a changelog fragment for every tool whose code you change; don't edit its version or `CHANGELOG.md`.**
   - The fragment is `_tools/<tool>/changes/<issue>.<level>.md`, with `<level>` `patch`, `minor` or `major` (CONTRIBUTING, *Version numbers*), and the changelog entry as its text: what a user will notice.
   - The maintainer runs `_tools/dev/bump.py` just before merging, which sets the versions and writes the CHANGELOGs; CI (`bump.py --verify`) fails a code change without a fragment.
   - Update the tool's README too, and `_tools/ROADMAP.md` if a planned item is done or changed.
   - The Markdown files are also the docs site: keep links relative, as on GitHub, and give a new page a line in the `nav` of `zensical.toml` (`dev/tests/test_docs_site.py` checks).
   - Docs follow CONTRIBUTING, *Writing docs*: no version history or capture history in guides, test claims as the test checks them, terms defined, commands for every system, plain sentences, and a numbered citation `[1]` for each claim of science or number, listed under `## References` (AstroProc's own claims cite the test and the code, pinned to a commit). A tool's methods page, `<tool>/HOW-IT-WORKS.md`, also gives each method's reason: the problem it solves, why this method, and the main alternatives, cited; a reason from AstroProc's results cites a test or synthetic run, never anyone's captures. `python _tools/dev/docs_audit.py` checks what a script can; don't add problems to its output.
5. **Say when results change.** A refactor must leave every output identical, and `_tools/dev/compare_runs.py` proves it (see below). A change that alters results is noted in the changelog, with the reason.
6. **New behaviour needs a test, on synthetic data with a known answer.**
   - For a deep-sky night from gear nobody on the project owns, `_tools/dev/synthetic_night.py` writes one with its answers (`_tools/docs/SYNTHETIC-NIGHT.md`).
   - Register a new test file in `SUITES` in `_tools/run_all_tests.py`, unless its tool runs pytest on its whole `tests/` folder. The runner fails when a test file is in no step.
   - A check that can't run part of itself here prints a line starting `SKIP:` with the reason.
7. **Changes to the AstroProc window follow `_tools/docs/UI-STYLE-GUIDE.md`:** its colours (from `ui/common.py` only), helpers, icons, wording and checklist.
8. **One change per pull request,** linked to its issue ("Closes #n"). Bugs found along the way get an issue of their own, and are fixed in the same pull request only when it's about them.
9. **Credit outside data or methods in `DATA-CREDITS.md`,** after checking their licence.

## Privacy: nothing personal in the repository

This is a public repository, and astrophotography data carries locations.

- **No real observing sites, coordinates or place names** of any contributor, in code, tests, comments, docs, sample files or commit messages.
  - Examples and tests use public places: the Royal Observatory, Greenwich; New York City; Dallas; well-known observatories.
- **No personal paths or user names.**
  - Example paths use a neutral `D:\Astrophotography` (or `/data/astro`).
  - The test example of a home folder is an invented user (`C:\Users\Jane Doe`).
- **Never commit `_tools/astro_gear.json`, `_tools/astro_site.json`, photos, raw files, `_processed` results, logs or `.venv` folders.** The `.gitignore` covers them; don't force them in. Tests use `sample_data/sample_gear.json` and `sample_data/sample_site.json`.
- **No capture history,** for example "this was found on my M 42 night". Describe behaviour, not anyone's sessions.
- **Strip metadata from sample or test files:** GPS in EXIF or FITS headers, observer and telescope fields, and PNG text chunks. Generated sample files must carry only invented or public values.
- **No email addresses, tokens or keys,** apart from the GitHub noreply address in a `Co-authored-by:` line. Security reports go through GitHub's private reporting (`SECURITY.md`).

## Setting up and running the checks

```
./setup.sh --no-launch --no-shortcut      # or setup.bat / setup.command: builds every tool's .venv
cd _tools
python run_all_tests.py --quick           # a few minutes; --only astrocore,planetproc for some tools
python run_all_tests.py                   # everything, including the slow end-to-end runs
ruff check .                              # lint (rules in ruff.toml)
```

- **Each tool runs from its own `.venv`.** `pytest` from `_tools/` also works in one Python that has every tool's requirements installed (that is how CI runs).
- **CI on every push, and on pull requests from forks:** `lint`, and the quick suite on Python 3.13 and 3.10. Windows runs weekly and by hand. A pull request merges only when these pass.
- **The docs site:** `python _tools/docs/build_site.py` (after `pip install -r _tools/docs/requirements-docs.txt`) runs the strict build that the *Docs* workflow runs when Markdown changes; it fails on a link to a missing file or heading.
- **The AstroProc window's checks** use real Qt. Without a display, set `QT_QPA_PLATFORM=offscreen`.
- **The tools run with no network,** but some steps use online services and degrade gracefully:
  - JPL Horizons for comet and asteroid positions;
  - VizieR/Gaia for photometric colour;
  - SkyView and hips2fits for the planner's sky images.

  Don't make a test depend on them, unless it skips cleanly offline.

## Proving that a refactor changes nothing

```
cd _tools
python dev/compare_runs.py samples --a main          # main against your working tree, on the sample library
python dev/compare_runs.py cli --a main              # every tool's --help and info
python dev/compare_runs.py check --a main <tool>/tests/<check>.py   # a check script that takes --keep DIR
```

- **How it works:** it runs both versions with one worker in temporary git worktrees and compares pictures pixel for pixel, plus JSON, CSV, text and events, after taking out run times, run stamps, paths and versions.
- **Put the command and its summary lines in the pull request.**
- **Don't switch branches in the working tree while it runs.**
- **Stacking with several workers can differ from one worker.** Compare with one worker.

## Traps

- **Python 3.10 compatibility:**
  - an f-string can't contain quotes of the same kind as its own;
  - `datetime.fromisoformat` reads only 3 or 6 fractional-second digits.

  CI's 3.10 job catches both. Check locally with a 3.10 interpreter if you have one.
- **Rebuilding the sample library:** `sample_data/make_sample_data.py` rebuilds it with fixed seeds.
  - Don't byte-compare a rebuilt library in a test.
  - The sample DSLR frames are lossless-JPEG DNGs written by `dng.py`.
- **A missing requirement can pass CI.** CI installs every tool's requirements into one environment, so a requirement missing from one tool's `requirements.txt` only fails in that tool's own `.venv`. Add new imports to the right tool's requirements.
- **New top-level files are ignored by default.** The top of a clone is also where users keep their photo folders, so `.gitignore` ignores everything there except what it lists. A new top-level file needs its own `!/name` line in `.gitignore`.
- **Start worker processes with `astrocore.workers.pool()`,** never a plain `ProcessPoolExecutor`: on Windows workers are spawned and don't see the readers the main process set up, so a plain pool reads frames differently there than on Linux, where workers are forked and CI runs. `dev/tests/test_sources.py` checks. To try a run as Windows starts workers, force `spawn` (as `astrocore/tests/test_spawned_workers.py` does).
- **Keep the `--json` event schema stable.** Every tool can emit events with `--json`, and AstroProc parses them. Extra keys are fine; renamed or removed keys break the window.
- **Memory:** the end-to-end checks of eclipseproc are memory-hungry, so run them one at a time on small machines.

## Release audits

Before every minor or major release, the repository is audited from end to end, and the release is tagged
only after the audit's blockers and quick fixes have merged (`_tools/docs/RELEASE-AUDIT.md`). If you are asked
to run one:

- **Follow that page's areas in order** and tick them off in the `Release audit: v<version>` tracking issue.
- **Area 6 is the documentation audit** (`_tools/docs/DOCS-AUDIT.md`): `dev/docs_audit.py`, then following the docs literally in a fresh clone, the line-by-line term and claim check, and the citation audit (every claim cited, every citation checked, in every document). Write its issues in neutral terms: no reader quotes, names or libraries.
- **File one issue per finding,** labelled `audit` plus the tool and `bug` or `enhancement`, and sorted as a
  blocker, a quick fix or later. Fix blockers and quick fixes in pull requests of their own; leave the rest
  as issues.
- **During the audit, merge nothing else** into `main` but the audit's own fixes and already-approved
  outside pull requests.
- **Record the measurements** in the tracking issue, so the next audit can compare.

## Commits and pull requests

- **Commit messages:** clear and in the imperative. For a tool change, start with the tool (e.g. `planetproc: ...`); the squash commit at merge carries the versions `dev/bump.py` set (e.g. `planetproc 1.2.1: ...`). No links to private chats or sessions.
- **Pull request descriptions:** what changed, why, how it was checked (the commands and their results), and whether any output changes.
- **Credit contributors in the squash message:** a squash merge keeps only the maintainer as author, so add one `Co-authored-by: Name <email>` line for each person whose commits it carries, always with their GitHub noreply address, `<id>+<login>@users.noreply.github.com`, never a private one. "Thanks to ..." in prose does not count. When you replace a contributor's pull request, cherry-pick their commits to keep them as author, and still add the trailer. See CONTRIBUTING, *Crediting contributors*.
- **AI attribution:** if an AI assistant wrote or co-wrote a change, it's fine to say so with a `Co-Authored-By:` line. The human who opens the pull request is responsible for it.
