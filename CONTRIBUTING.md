# Contributing to AstroProc

Thank you for wanting to help. AstroProc is a personal project that is growing into a shared one,
so the notes below are short and practical. If something here is unclear, ask in
[Discussions](https://github.com/mayersjd/AstroProc/discussions).

Using an AI coding assistant? [`AGENTS.md`](AGENTS.md) sums up these rules for it (`CLAUDE.md` points there too).

By taking part you agree to the [Code of Conduct](CODE_OF_CONDUCT.md). Your contributions are
released under the project's [MIT licence](LICENSE).

## The most useful thing: real data

Most of the tools are checked on synthetic data with known answers, because that is what the
maintainer had. Real frames from other cameras and telescopes are the best contribution there is,
and the [roadmap](_tools/ROADMAP.md) says where they are missing: a smart telescope's nights (Seestar,
DWARF and the like), comet frames, Moon and Sun captures, mono cameras with filters, CR3, NEF and
ARW raws. If you can share a few frames, or just run a tool on yours and tell us what broke, comment
on [the real-data issue](https://github.com/mayersjd/AstroProc/issues/31) or open one. Please:

- say what camera, telescope and software made the files;
- only share what you are happy to have public, and strip location data first (GPS tags in EXIF
  or FITS headers, a site in your settings, your home folder in a log);
- send a small excerpt, not a whole night. The [sample library](_tools/sample_data) in the repository is synthetic
  and about 22 MB; real frames go in an issue or a discussion, not into the repository, unless we agree
  otherwise.

## Reporting a bug or asking for a feature

Use the issue forms. For a bug the most helpful things are the tool and its version
(`<tool> info`, or the title bar of AstroProc), your system, what you ran, and the run's
`report.json` or log (each run keeps them in its own folder). The easiest way to give all of that is
AstroProc's **Bug report** button (beside the run's log, and in the Queue tab): it zips them with the
versions and takes out paths, your user name and your observing site. Look through the zip, then
attach it. For a setup or connection problem, add the
report from AstroProc's **Check setup** button (**Copy report**). Search the open issues and the
[roadmap](_tools/ROADMAP.md) first: your idea may already be planned.

Security problems do not go in public issues: see [SECURITY.md](SECURITY.md).

## Changing code

Looking for something to work on? See the issues labelled
[good first issue](https://github.com/mayersjd/AstroProc/labels/good%20first%20issue) and
[help wanted](https://github.com/mayersjd/AstroProc/labels/help%20wanted).

Open an issue first for anything bigger than a typo, so we agree on the aim before you spend time.
Then, in a branch of your fork:

1. **One change per pull request**, with the issue number in it ("Closes #n").
2. **Share what more than one tool needs.** Code that two or more tools use belongs in
   [`astrocore`](_tools/astrocore/README.md); a tool keeps only what is its own.
3. **Follow the interface.** Every tool obeys [`astro-pipeline-interface.md`](_tools/astro-pipeline-interface.md)
   (commands, JSON events, exit codes, review points, output layout). That is how AstroProc drives
   them without containing their code.
4. **Never overwrite results.** Originals are only read. Every run writes a new folder stamped with
   its time and version.
5. **Say when results change.** A refactor must leave outputs identical (compare before and after,
   one worker, byte for byte, where you can). A change that alters results belongs in the
   changelog and says why.
6. **Test with synthetic data that has a known answer** where you can; real frames only when they
   are small and yours to share. New behaviour needs a test. For a deep-sky night from gear you don't
   own, `_tools/dev/synthetic_night.py` writes one with its answers ([how](_tools/docs/SYNTHETIC-NIGHT.md)).
7. **Add a changelog fragment** for each tool whose code you changed, and leave its version and `CHANGELOG.md`
   alone: the maintainer sets the numbers just before merging, so pull requests never clash over them. See
   [Changelog fragments](#changelog-fragments).
8. **Changing the AstroProc window?** Follow the [UI style guide](_tools/docs/UI-STYLE-GUIDE.md): its
   colours, layout helpers, icons and wording, and its checklist (screenshots before and after).
9. **Update the docs**: the tool's README, and [`ROADMAP.md`](_tools/ROADMAP.md) if you change a planned
   item. Take a finished item out of `ROADMAP.md` (the changelog says it is done), leaving anything still
   open there under *Later*.
   They are also the [docs site](#the-docs-site): a new Markdown page needs its line in the site's nav.

### Changelog fragments

A fragment is a small file, `_tools/<tool>/changes/<issue>.<level>.md` (for example
`_tools/eclipseproc/changes/15.patch.md`), one per tool your pull request changes:

- `<issue>` is the issue number (any short name works when there is none);
- `<level>` is `patch`, `minor` or `major`, from [Version numbers](#version-numbers) below;
- the text is the `CHANGELOG.md` entry: what a user will notice, and whether results change and why. It
  usually starts `**Fix** ([#15](https://github.com/mayersjd/AstroProc/issues/15)):` or names the feature.

```
_tools/eclipseproc/changes/15.patch.md:
**Fix** ([#15](https://github.com/mayersjd/AstroProc/issues/15)): a later stage run with `--overwrite` no longer
crashes with `SameFileError`. Results are unchanged.
```

Changes to tests, docs or `dev` scripts alone need no fragment. A change to astrocore gets an astrocore
fragment; a tool that needs the new astrocore gets its own fragment too, and its minimum raised in all four
places: its `astrocore.require(...)` call (in its `__init__.py`; eclipseproc's is in `gearcheck.py`), its
`pyproject.toml`, the comment in its `requirements.txt`, and the `requires` text in its `info`.

Just before merging, the maintainer brings the branch up to date with `main` and runs, in `_tools`:

```
python dev/bump.py --check    # what it would do
python dev/bump.py            # each tool's version raised by its largest fragment level, the fragments
                              # moved into its CHANGELOG.md under the new version, and deleted
```

and commits the result to the pull request, whose squash title then starts with the versions it printed
(`eclipseproc 1.0.2, astrocore 1.1.3: ...`). CI's `lint` job runs `dev/bump.py --verify`: a tool whose code
changed needs a fragment (or, once bumped, a raised version with its CHANGELOG section).

### Version numbers

Versions are `MAJOR.MINOR.PATCH`. When a change fits more than one level, the highest applies.

| Level | When |
|---|---|
| **Major** | Something users or scripts rely on breaks: commands, settings files, JSON events or the output layout |
| **Minor** | New features that stay backward compatible, or an intentional change in results |
| **Patch** | Bug fixes (even if they change pixels), refactors, documentation and packaging |

Every change in results is noted in the changelog, whatever the level.

- **astrocore** follows the same levels, judged by what the tools rely on. A major astrocore
  release does not make every tool major: a tool goes major only if its own behaviour breaks, and
  otherwise takes the level that matches what changes for its users. Raise the oldest astrocore a
  tool accepts only when the tool needs the newer one.
- **The suite's version is AstroProc's version.** At each suite release, AstroProc's version has
  risen since the last release by at least the largest step of any tool in it: if a tool had a
  minor change, the release is at least a minor one, and if a tool had a major change, it is a
  major one. The release workflow checks this (see [Releases](#releases)).
- **Tools still at 0.x** raise the minor number for breaking changes, features and intentional
  changes in results, and the patch number for everything else. A tool goes to 1.0 once it has been
  tested on real user data.

### Releases

A tool's version goes up when the pull request that changes it merges (`dev/bump.py`); that marks a change, not a release. A
**release** is the whole suite at one commit: a `v<version>` tag, where the version is AstroProc's, with
ready-made downloads for each system. Each release bundles everything merged since the one before.

**When to release.** Not for every merged pull request:

- **minor or major** (1.3.0, 2.0.0): when new features have built up and are worth announcing;
- **patch** (1.3.1): when a fix matters to people using the downloads (a crash, wrong results, a broken
  setup). They get fixes only through a release, while a clone gets them with `git pull`;
- **no release** for documentation, refactors and small fixes alone: they go out with the next one.

**Audit first.** Before every minor or major release, the whole repository is audited and the audit's
blockers and quick fixes are merged before the tag is pushed. A patch release gets a short audit. What is
checked, and how findings are sorted and filed, is in [The release audit](_tools/docs/RELEASE-AUDIT.md).

**How** (the maintainer):

1. Merge what goes in. For a minor or major release, run the [release audit](_tools/docs/RELEASE-AUDIT.md)
   and merge its fixes; for a patch release, its short audit.
   If AstroProc's version hasn't risen by at least the largest step of any tool since the last release ([Version numbers](#version-numbers)), raise it in a pull request of its own, with a
   fragment in `_tools/astrogui/changes/` of that level that says what the release brings (then `dev/bump.py`). A new tool, or one going from 0.x to 1.0, counts as a
   minor step. `python _tools/dev/release_notes.py --check` says whether the version is high enough, and
   `python _tools/dev/release_notes.py` shows the notes the release will get.
2. Tag `main` and push the tag: `git tag v1.3.0` and `git push origin v1.3.0`.
3. The *Release downloads* workflow (`.github/workflows/release.yml`) checks the version rule (a tag that
   breaks it makes no release), builds the program on Windows, macOS and Linux, packs each with the tagged
   source, checks that it starts, and makes a **draft** release. Its notes are how to install, the changelogs
   since the last release (AstroProc's and every tool's whose version moved, from `release_notes.py`), and
   GitHub's list of the pull requests merged since then.
4. Read the draft on the Releases page, edit the notes if needed, and **Publish** it.

To try it first, run the workflow by hand (Actions → *Release downloads* → Run workflow): it builds the
downloads as the run's artifacts, and shows the version check and the notes in the run's summary, without
making a release. If a tag was wrong, delete it (`git push --delete origin v1.3.0`, `git tag -d v1.3.0`),
fix it in a pull request and tag again. Running again on a tag whose draft still exists replaces the
draft's files but **keeps its old notes**.

**To put a release off** until more is merged, delete the draft on the Releases page (the tag stays), then
delete the tag as above. When ready, check the version again and tag `main`: a fresh draft is built, with
new notes. A version that was never published can be used again; once a release is published, leave its tag
where it is and release a new version.

A tool can also be tagged `<tool>-v<version>` (for example `planetproc-v1.1.0`) to mark its own version.
These tags are bookmarks only: they make no release.

### Running the checks

The tools, and the commands below, are in `_tools`:

```
cd _tools
python run_all_tests.py --quick      # a few minutes; --only astrocore,cometproc for some tools
python run_all_tests.py              # everything, including the slow end-to-end runs
ruff check .                         # lint: unused names, undefined names, likely bugs (ruff.toml)
```

`pytest` from `_tools` also works in one Python with every tool's requirements
installed. The one-click setup (`setup.bat`, `setup.command`, `setup.sh`, at the top of the repository) builds each tool's own
environment. GitHub runs the quick suite and the lint on every push, and on pull requests from forks (a push to your
fork doesn't run them here), so you will see the result on your pull request. The tools support Python 3.10 and newer; CI runs 3.13 and 3.10.

A new test file (`test_*.py`, `*_check.py`) has to be listed in `SUITES` in `_tools/run_all_tests.py`
unless its tool runs pytest on the whole `tests` folder (the `test_*.py` files there are then
picked up). `run_all_tests.py` fails with a "runner" line when a test file is in no step, so a test
cannot sit unrun by mistake. A check that can't do part of its work here (no PySide6, no astroplan
environment) prints a line starting `SKIP:` with the reason and exits 0; the runner shows that step as
INCOMPLETE and doesn't end with ALL PASSED (`--allow-skips` makes it exit 0 anyway).

### The docs site

The Markdown files are also a website, [mayersjd.github.io/AstroProc](https://mayersjd.github.io/AstroProc/),
built by [Zensical](https://zensical.org) and published on GitHub Pages. The site keeps no text of its own:
`_tools/docs/build_site.py` copies the READMEs, the tools' HOW-IT-WORKS pages, the user guide, the changelogs, this file and the rest into
`_site_src/` (ignored by git), with their links pointed at the pages' new places, and Zensical builds `_site/`
from there with [`zensical.toml`](zensical.toml). So:

- **Write links as usual,** relative, the way they work on GitHub. A link to a file that isn't a page (a `.py`
  file, `LICENSE`, a folder) goes to GitHub on the site.
- **A new Markdown page** (a tool's README, a doc in `_tools/docs`) needs a line in the `nav` of
  `zensical.toml`; `dev/tests/test_docs_site.py` fails until it has one. A page that isn't one of the
  globs in `PAGES` in `build_site.py` needs a line there too.
- **Look at it before you push,** if you changed a page's layout:

  ```
  python -m pip install -r _tools/docs/requirements-docs.txt
  python _tools/docs/build_site.py serve      # http://localhost:8000, staged again as you edit
  python _tools/docs/build_site.py            # the strict build CI runs
  ```

The *Docs* workflow (`.github/workflows/docs.yml`) runs the strict build on every push that changes a
Markdown file or the site's own files, and on pull requests from forks: it fails on a link to a missing file
(with the file and line) or to a missing heading. A push to `main` publishes the site. Links to other
websites aren't checked.

### Writing docs

Every doc change follows the rules in the
[documentation audit](_tools/docs/DOCS-AUDIT.md#rules-for-any-doc-change), which checks them before each
release. In short:

- **The code is the source of truth.** Read it or run it before you describe it.
- **No version history in guides.** The CHANGELOGs hold it, through changelog fragments.
- **No capture history.** Describe behaviour, not anyone's nights, targets, gear or results. A measured
  result comes from synthetic data in the repository and says how to reproduce it.
- **Quote what a test checks,** not what one run gave.
- **Define each term** where it first appears, and use one name for one thing.
- **Give commands for every system,** with the window's way first for readers who don't use a terminal.
- **Say what success looks like,** and put prerequisites before the step that needs them.
- **Plain sentences:** one idea each, capitalised, with a parenthesis only for an aside the reader can skip.
- **Numbers that help a decision** stay in the guide; methods and measurements go on a methods page.
- **Every setting has help text** in its tool's `info`.
- **Cite each claim of science or number** with a numbered marker, `[1]`, and a `## References` section at
  the end of the page. Outside sources get a full, checked reference. A claim about AstroProc itself cites
  the test that checks it and the code that does it, as GitHub links pinned to a commit.
- **Give the reason for each method** on a tool's methods page, `<tool>/HOW-IT-WORKS.md`: the problem it solves, why this
  method, and the main alternatives with why they weren't used, all cited. A reason from AstroProc's own
  results cites a test or synthetic run in the repository, never someone's captures.

A tool README's settings and options tables are written from the code by
`python _tools/dev/settings_tables.py`, between markers such as `<!-- settings: start -->` and
`<!-- settings: end -->` (or `<!-- options run: start -->` for a command's options). Don't edit between the
markers by hand: run the script, and the dev tests fail when a table is out of date.

`python _tools/dev/docs_audit.py` checks what a script can: flags and settings keys against the code,
settings without help, capture history, missing files and citation markers without a reference. It also measures version history, parentheses
and long sentences. Run it on a doc change, and don't add problems.

### Changes that must not change any result

A clean-up, a function moved into astrocore, a long function split: these must leave every output
exactly as it was. `dev/compare_runs.py` proves it. It runs a tool at two versions of the code (a
temporary git worktree for each, the tools' own `.venv`s, one worker, the sample gear and site files)
and compares what each wrote: pictures pixel for pixel, JSON, CSV and text after taking out what
changes from run to run anyway (run times, run stamps, the run's own paths and, unless `--versions`,
version numbers), the `--json` events (all but `progress`) and the `--help` / `info` text.

```
cd _tools
python dev/compare_runs.py samples --a main          # main against your working tree, on the sample library
python dev/compare_runs.py cli --a main              # --help, run --help and info of every tool
python dev/compare_runs.py check --a main cometproc/tests/synthetic_check.py
python dev/compare_runs.py run --a main --tool deepskyproc --library D:\Astrophotography -- --only "M 42"
```

`run` works on your own library in place: its `_processed` folder is set aside for the two runs and
put back afterwards. `check` runs a test script that takes `--keep DIR` and compares what it kept; it
runs the old version twice and leaves out (as UNSTABLE) anything that differs between those two runs.
Put the command and its last lines in the pull request. The rules for what counts as the same are
`normalise()` and `VOLATILE_KEYS` in the script: change them only on purpose, and say so.

An import that is there on purpose (it sets up a path, installs a test stand-in, or re-exports a
name) keeps a `# noqa: F401` with a short reason.

### What stays out of the repository

Photos and raw files, `_processed` results, test logs, virtual environments, executables, and your
own `astro_site.json` (where you observe from) and `astro_gear.json` (your gear). The `.gitignore` covers these; please do not force
them in. No personal paths, coordinates or place names in code, comments, tests or docs: the
examples use the Royal Observatory, Greenwich, and a neutral `D:\Astrophotography`.

## Testing on other systems

The maintainer tests on Windows, and the Tests workflow runs on Linux (and on Windows weekly). On macOS
only the setup and the program build are checked (the *Build AstroProc* workflow): if you use macOS or
another Linux distribution, running the quick suite and the tools on your own photos, and reporting
what breaks, is a real contribution.

## Crediting contributors

GitHub lists someone as a contributor only if one of their commits, or a `Co-authored-by:` line, ends up on
`main` with an email address linked to their account. A squash merge makes one new commit under the
maintainer's name, so it drops everyone else's authorship unless the message carries trailers.

- **Squash merges:** the squash message gets one `Co-authored-by: Name <email>` line per person whose
  commits the pull request carries, on its own lines after a blank line. Always use the person's GitHub
  noreply address, `<id>+<login>@users.noreply.github.com` (the id is in `gh api users/<login>`), never
  a private address from their commit. GitHub links it to their account. Prose such as "thanks to ..." is
  kind, but GitHub ignores it.
- **Replacing a pull request** (for example to put it on a branch of this repository): cherry-pick the
  contributor's commits so they stay the author, and add the trailer anyway, since the merge is a squash.
- **Where it fits,** a rebase merge keeps each commit and its author on `main` as they are.
- **AI assistants** are credited the same way (AGENTS.md, *Commits and pull requests*).

The GitHub noreply address in a `Co-authored-by:` line is the one kind of email address that may appear in
the repository.

## Credits for data

If you add data or a method from someone else, credit it in [`DATA-CREDITS.md`](DATA-CREDITS.md)
and check that its licence allows it.
