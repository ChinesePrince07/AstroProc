# The release audit

Before every **minor or major** release (1.4.0, 2.0.0), the whole repository is audited: code, tests,
docs, privacy, security and the release itself. Tests and lint catch mechanical mistakes on every push.
The audit is for what they can't catch and what builds up over many pull requests. That means code
that drifts out of place, duplicated helpers, functions that keep growing, docs that no longer match the
program, and bugs that only show on another system.

A **patch** release (1.4.1) gets only the short audit at the end of this page.

The audit runs on `main` after everything going into the release has merged, and **before the tag is
pushed**. The release is tagged only when the audit's blockers and quick fixes have merged.

## How it runs

1. **Open the tracking issue.** Title it `Release audit: v<version>`, label it `audit`, and paste the
   [checklist](#the-tracking-issue) into it. Note the commit being audited and the last published
   release it is compared with (`v<previous>`).
2. **Freeze `main` for features.** Until the tag, merge only the audit's own fixes, and outside pull
   requests that are already approved. A new feature waits for the next release.
3. **Work through the [areas](#what-is-checked)** in order. Tick each line in the tracking issue as it is
   done, with a short note of what was found ("clean", or the issue numbers).
4. **Sort every finding** ([below](#sorting-findings)) and file it as an issue labelled `audit`, plus the
   tool's label and `bug` or `enhancement`. One issue per finding, as for any bug.
5. **Fix the blockers and quick fixes** in pull requests, one per issue, following the usual rules
   (fragments, `compare_runs.py` for refactors). After they merge, repeat the checks they touched.
6. **Record the numbers** ([Measurements](#measurements)) in a comment on the tracking issue, so the next
   audit can compare.
7. **Close the tracking issue**, then follow [Releases](../../CONTRIBUTING.md#releases) to tag. Issues
   left for later stay open with the `audit` label.

## Sorting findings

| Kind | What | When it's fixed |
|---|---|---|
| **Blocker** | Wrong results, a crash or a hang on ordinary input, lost or overwritten data, an input file changed, a privacy leak, a security problem, broken setup or downloads, a broken `--json` event or exit code | Before the tag |
| **Quick fix** | Small and safe: a wrong doc line, dead code, a missing test for existing behaviour, a stale roadmap line, a small bug with an obvious fix. As a rule of thumb, under an hour of work and under about 100 changed lines | Before the tag, in its own pull request |
| **Later** | Refactors (moving code into astrocore, splitting long functions), new tests that need new fixtures, design changes, anything that needs a decision | An issue for a later release |

When in doubt between quick fix and later, choose later: the audit should not hold a release back for
long. A refactor is never a quick fix, because it needs a full `compare_runs.py` proof.

## What is checked

The commands run from `_tools` unless they say otherwise. `v<previous>` is the last **published** release.

### 1. What changed since the last release

- `git log --oneline v<previous>..main` and the merged pull requests: every one is linked to an issue,
  and every tool whose code changed has a version raise and a CHANGELOG section.
- `python dev/release_notes.py --check`: AstroProc's version has risen enough. `python dev/release_notes.py`:
  the notes read well.
- `python dev/compare_runs.py samples --a v<previous>` and `python dev/compare_runs.py cli --a v<previous>`:
  every result or command that changed is explained in a CHANGELOG. A change nobody wrote down is a finding.
  (`samples` doesn't cover every tool yet, #25: run the others' check scripts with `compare_runs.py check`.)

### 2. Privacy and repository hygiene

The rules are in [AGENTS.md](../../AGENTS.md#privacy-nothing-personal-in-the-repository).

- Search the whole tree for real places, coordinates, personal paths, user names, email addresses, tokens
  and capture history. Expected matches (public observatories, `D:\Astrophotography`, `Jane Doe`,
  noreply addresses) are listed as such in the tracking issue.
- Metadata in every binary added since the last release: EXIF and GPS in images, FITS headers, SER
  observer fields, PNG text chunks.
- No gear or site files, logs, `_processed` results, photos or `.venv` folders are tracked; `.gitignore`
  still covers them. Only scripts are executable (`dev/tests/test_sources.py` checks).
- The largest files in the tree, and anything new over 1 MB.

### 3. Structure and code quality

- `ruff check .` is clean. Then run wider rule sets once, to read rather than enforce:
  `ruff check . --select B,C4,SIM,PERF,RUF,PL,ARG --statistics`.
- **Dead code:** `vulture` over each tool (`pip install vulture`), checked by hand, because entry points
  and Qt slots look unused to it.
- **Size and complexity:** functions over 100 lines and over 150 lines, modules over 1,000 lines, and
  cyclomatic complexity of grade D or worse (`pip install radon`, then `radon cc -s -n D .`). Compare
  with the last audit's numbers: anything that grew a lot since then is looked at.
- **Duplication:** helpers repeated across tools, which belong in astrocore (rule 3 in AGENTS.md).
  Search for functions with the same name or body in more than one tool. The known, intended copies are
  `_find_astrocore` in each tool and `history._f`.
- **The astrocore boundary:** no tool imports another tool; astrogui knows the tools only through the
  interface; astrocore imports nothing from a tool.
- **Interface conformance** ([astro-pipeline-interface.md](../astro-pipeline-interface.md)): each tool's
  `info`, commands, `--json` events, exit codes and output layout match the document.
- **Minimum astrocore versions** agree across `require()`, `pyproject.toml`, `requirements.txt` and the
  `info` text for every tool.
- **Error handling:** bare `except:` and `except Exception: pass` that hide failures, files opened without
  `with`, subprocesses without a timeout, and `shell=True`.

### 4. Windows and other systems

Most development and CI happens on Linux; most users are on Windows. Check what Linux can't show:

- **Worker processes:** every pool comes from `astrocore.workers.pool()`, never a plain
  `ProcessPoolExecutor` or `multiprocessing.Pool`. Run the sample library once with `spawn` forced
  (as `astrocore/tests/test_spawned_workers.py` does), which is what Windows always uses.
- **Paths:** no hard-coded `/`, no case-sensitive comparisons of paths, non-ASCII and space-containing
  paths, long paths, drive letters, and files still open when they are moved or deleted (Windows locks them).
- **Text:** every `open()` of text names its encoding; line endings are handled; console output
  survives a non-UTF-8 console.
- **Time zones:** the quick suite with `TZ=Asia/Shanghai` and with `TZ=America/Los_Angeles`.
- **Python 3.10:** the quick suite on 3.10.
- **Windows itself:** run the tests workflow by hand (Actions → *Tests* → Run workflow, suite *full*,
  system *both*) and read the Windows job, and run the release workflow by hand (area 8) so the Windows
  download is built and started. If the maintainer has a Windows PC, a run of the sample library in the
  window there is the best check of all.

### 5. Tests

- The **full** suite, not only the quick one: `python run_all_tests.py`. Every step passes, and any
  `SKIP:` or INCOMPLETE line has a reason that still holds.
- **Coverage per tool** (`pip install pytest-cov`, then `pytest --cov=<tool> <tool>/tests`), compared
  with the last audit. Each feature added since the last release has a test on synthetic data with a
  known answer.
- Tests that pass by accident: assertions that check nothing, tests that depend on the network without
  skipping offline, tests that depend on the order they run in or on the clock.

### 6. Docs

Run the [documentation audit](DOCS-AUDIT.md): its automated part (`python dev/docs_audit.py` and
`python dev/settings_tables.py --check`), then its six steps by hand, from following the docs literally in
a fresh clone to the line-by-line term and claim check. Its findings are sorted and filed like any other.

**The citation audit** is part of it (DOCS-AUDIT.md, step 7), and is run in full before every release,
across every document in the repository:

- every claim of science or number in every document has a numbered citation and a reference;
- every citation is accurate: each outside reference is checked against the source, and each pinned
  link to AstroProc's code or tests still backs its claim on the audited commit (and is re-pinned to it);
- every claim about AstroProc that has code but no test has an open issue for the test;
- every method on a tool's methods page, `<tool>/HOW-IT-WORKS.md` gives its reason: the problem it solves, why this method,
  and the main alternatives, cited, with AstroProc's own results backed by a test or synthetic run.

Also check:

- `python docs/build_site.py` (strict) passes; every page is in the site's `nav`.
- **READMEs against the program:** each tool's options and commands in its README match `--help`
  (`compare_runs.py cli` prints them).
- **The user guide against the window:** every tab, button and setting it names still exists, and new
  ones are described. Screenshots are current.
- **The interface document** matches the code (see area 3).
- **CHANGELOGs** describe what a user will notice, and link their issues.
- **`ROADMAP.md`:** no done items left in it, every line with an open issue has its number, and *Where to
  start* is current.
- **CONTRIBUTING.md and AGENTS.md agree**, and the PR and issue templates match them.

### 7. The AstroProc window

- Each window changed since the last release follows the
  [UI style guide](UI-STYLE-GUIDE.md)'s checklist: colours, wording, icons and helpers.
- Screenshots of every tab at the minimum window size (offscreen Qt is enough): nothing cut off, nothing
  overlapping.
- Keyboard: every action reachable, tab order sensible, focus visible.

### 8. Security, dependencies and the release

- **Dependencies:** `pip-audit -r <tool>/requirements.txt` for each tool; any new dependency since the
  last release has a compatible licence, is in the right tool's `requirements.txt` and `pyproject.toml`,
  and is credited in [DATA-CREDITS.md](../../DATA-CREDITS.md) if it brings data.
- **Untrusted input:** files from the photo library and from online services are read defensively
  (truncated and corrupt files fail with a clear message, not a crash or a hang).
- **Workflows:** `.github/workflows/*.yml` give no more `permissions` than they need, and their actions
  are at current major versions.
- **Repository settings** (the maintainer): secret scanning and Dependabot alerts read and dealt with.
- **A dry run of the release:** run *Release downloads* by hand; the version check passes, all three
  downloads build and start, and the notes in the run's summary read well.
- **Setup from scratch:** a fresh clone, `setup.sh --no-launch --no-shortcut` (or `setup.bat`), and
  `doctor.py` reports nothing wrong.

### 9. Open issues

- Every open issue is still valid and still labelled correctly; issues fixed along the way are closed.
- Findings from earlier audits still labelled `audit` and still open: is any of them now a blocker?

## Measurements

The tracking issue gets one comment with these numbers, so the next audit compares against them:

| Measure | How |
|---|---|
| Lines of Python per tool | `find <tool> -name "*.py" -not -path "*/.venv/*" \| xargs wc -l` |
| Modules over 1,000 lines | the same, sorted |
| Functions over 100 / over 150 lines | ruff `PLR0915` statistics, or a short `ast` script |
| Functions at complexity grade D or worse | `radon cc -s -n D .` |
| Coverage per tool | `pytest --cov` |
| vulture findings left on purpose | count |
| Wider ruff rules | `--statistics` totals |
| Full suite | steps, passed, time |
| Docs: problems | `python dev/docs_audit.py`: the count of `PROBLEM` lines, by kind |
| Docs: version history, parentheses, long sentences per guide | the table `dev/docs_audit.py` prints (`--json` for the figures) |
| Docs: steps that failed when followed literally | the documentation audit's step 2 |
| Docs: citations | the documentation audit's step 7: claims checked, citations checked, claims without a citation, citations that were wrong, methods without a reason |

## The tracking issue

Paste this into the tracking issue and tick it off as you go:

```
Audited commit: <sha>   Compared with: v<previous>

- [ ] 1. What changed since the last release (log, release_notes, compare_runs samples and cli)
- [ ] 2. Privacy and repository hygiene
- [ ] 3. Structure and code quality (ruff wide, vulture, size, complexity, duplication, boundary, interface, minimums, errors)
- [ ] 4. Windows and other systems (spawn, paths, encodings, time zones, 3.10, Windows CI)
- [ ] 5. Tests (full suite, coverage, new features tested)
- [ ] 6. Docs: DOCS-AUDIT.md (docs_audit.py, settings_tables.py --check, followed literally, structure, clarity, term and claim check, writing, citation audit); site build, READMEs vs --help, user guide, changelogs, roadmap, CONTRIBUTING vs AGENTS
- [ ] 7. The AstroProc window (style guide, screenshots, keyboard)
- [ ] 8. Security, dependencies and the release (pip-audit, licences, workflows, release dry run, fresh setup)
- [ ] 9. Open issues
- [ ] Measurements recorded in a comment
- [ ] All blockers and quick fixes merged; checks they touched run again

Blockers: 
Quick fixes: 
Later: 
```

## The short audit for a patch release

A patch release carries fixes only, so it gets areas **1** (what changed, and `compare_runs.py` against
the last release), **2** (privacy, for the files that changed), **5** (the full suite), the automated part
of **6** (`python dev/docs_audit.py`: no doc changed since the last release adds a problem; and every
claim a changed doc adds carries an accurate citation, and every method a changed methods page adds gives its reason) and the dry run
from **8**, with no tracking issue needed: note what was run in the pull request or on the release.
