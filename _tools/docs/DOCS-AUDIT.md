# The documentation audit

The documentation audit is area 6 of the [release audit](RELEASE-AUDIT.md). It runs before every minor or
major release. It checks that the docs are true to the program, and that a new user can follow them.

It exists because the docs drifted. The first full audit, in December 2026, found that the facts were
mostly right but hard to use. No invented command or setting turned up, but these did:

- The README's first run needed Python and a terminal, two screens after telling the reader they didn't.
- A command printed by a pause message didn't exist.
- Folder rules were stated more narrowly, or more broadly, than the code applies them.
- The tool guides had grown into research notebooks. They mixed instructions with methods, measured
  results and developer notes, and used terms they never defined.
- Version history ("since 0.9", "was 90") ran through the instructions.
- Results from one person's own nights and gear were quoted as facts, against the privacy rule.
- Test results were quoted more precisely than the tests check them.
- The writing was dense: many parentheses, colon-joined clauses, lowercase sentence starts, and Windows-only
  commands.

Readers said the same things in their own words:

- the docs assume a terminal;
- the folder rules are too strict;
- loading a single file is hard to find;
- version history gets in the way;
- some settings have tooltips and others don't;
- there are too many unexplained terms and numbers;
- the writing is hard to read.

The rules below keep the docs from drifting back.

## Rules for any doc change

These apply to every pull request that touches a doc, not only during the audit. CONTRIBUTING has them
under *Writing docs*.

1. **The code is the source of truth.** Before writing what a command, setting or default does, read the
   code or run it. A guide that disagrees with the code is wrong, even if the code looks odd.
2. **No version history in guides.** Describe the program as it is now. What changed, and when, belongs in
   the CHANGELOG (through a changelog fragment).
3. **No capture history.** Describe behaviour, not anyone's nights, targets, gear or results
   ([AGENTS.md](../../AGENTS.md#privacy-nothing-personal-in-the-repository)). A measured result in a doc comes from
   synthetic data in the repository, and says how to reproduce it.
4. **Quote what a test checks, not what one run gave.** If the test asserts under 0.15 px, the doc says
   "under 0.15 px in the synthetic test".
5. **Define a term where it first appears,** or link to where it is defined. Use one name for one thing, in
   the docs and in the window alike.
6. **Give commands for every system.** Where a command differs on Windows, macOS and Linux, show each form,
   or say once how they differ. A reader who doesn't use a terminal gets the window's way first.
7. **Say what success looks like** after each step a reader runs, and put prerequisites before the step
   that needs them.
8. **Plain sentences.** One idea per sentence, subject and verb first. Capitalise sentences in tables and
   lists. Use a parenthesis only for an aside the reader can skip. Write out claims plainly: say what the
   tool does and doesn't do.
9. **Numbers that help a decision.** Keep defaults and limits the reader can change. Methods and
   measurements go on a methods page, not in the instructions.
10. **Every setting has help text,** in the tool's `info`. The window's Settings tab shows it.
11. **Cite each claim of science or number,** as a research paper does. A method, a published value, a
    measured result, a number or a stated limit carries a numbered marker, `[1]`, and the page ends with a
    `## References` section that lists the sources in the order they are first cited. Plain how-to steps
    need none.
    - **An outside source** gets a full reference: authors, year, title, journal with volume and pages, or
      publisher, and a DOI, arXiv number or address. Check it against the source itself.
    - **A claim about AstroProc's own behaviour or results** cites the test that checks it and the code
      that does it, as GitHub links pinned to a commit (`…/blob/<commit>/<path>#L10-L20`), so that the
      lines stay the ones you read. A claim with code but no test says so, and gets an issue for the test.
12. **Give the reason for each method,** on a tool's methods page, `<tool>/HOW-IT-WORKS.md`. For each step,
    say what problem it solves and why this method was chosen. Name the one or two common alternatives,
    each with a reference, and say why they weren't used. Cite a reason as rule 11 does.
    - **A reason from AstroProc's own results** cites a test or a synthetic run in the repository that
      shows it. A result from someone's own captures isn't a reason here: nobody else can check it, and it
      is capture history. When no test shows it, cite the literature, or say plainly that the choice is a
      judgement, and file an issue for a test where one could show it.

## How it runs

The audit follows seven steps, in order. Each finding gets an ID, a kind, the doc and line, and the evidence:
the code, a command and its output, or a test. Findings are sorted like any other
[release-audit finding](RELEASE-AUDIT.md#sorting-findings):

| Finding | Sorted as |
|---|---|
| A documented step that fails: setup, a download, the first run, a command the docs or a message give | **Blocker** |
| Capture history, personal paths or places | **Blocker** (privacy) |
| A wrong line: a default, a flag, a folder rule, a file name, a test claim | **Quick fix** |
| A citation that is wrong: a reference that doesn't say what the doc claims, a wrong author, year, volume or DOI, a dead link, or a pinned line that no longer backs the claim | **Quick fix** |
| A claim of science or number with no citation | **Quick fix** for a few; **Later** for a page with many |
| A method on a methods page without its problem, its reason or its main alternatives (rule 12) | **Quick fix** for a few; **Later** for a page with many |
| A reason that rests on someone's captures, or that no test shows | **Quick fix**: cite a test or the literature, or call it a judgement |
| A claim about AstroProc with code but no test behind it | **Later**, as an issue for the test |
| A setting without help text | **Quick fix** for a few; **Later** for a tool with many |
| Structure, a rewrite of a section, a new page, a glossary entry | **Later** |

File one issue per finding, labelled `audit` and `documentation` plus the tool's label, as for any
finding. Several lines of the same kind in one guide can share one issue. Write the issues in neutral
terms: describe what the doc says and what the code does. Don't quote readers or name them.

### 1. Run the automated part

From `_tools`, after setup:

```
python dev/docs_audit.py
python dev/settings_tables.py --check
```

The second command checks that each README's generated settings and options tables match the code.

`dev/docs_audit.py` runs each tool's `info` from the tool's own `.venv`. With `--no-info` it skips the
settings checks; with `--json` it prints everything for the measurements. It reports two kinds of output.

**Problems** (exit code 1). Each one is a finding:

| Problem | What it means |
|---|---|
| Unknown flag | A `--flag` in a tool's README that the tool doesn't define |
| Unknown key | A `section.key` in a tool's README that isn't one of its settings. Often a `report.json` field written like a setting |
| No help | A setting whose `info` entry has no help text |
| `info` didn't run | The tool's settings couldn't be checked |
| Capture history | A line that reads like someone's own nights or gear. Check each by hand: the pattern can be wrong |
| Missing file | A backticked file name that is neither in the repository nor named in its code |
| Citation | A page with a `## References` section where a marker such as `[3]` has no entry, or an entry is never cited |

**Measurements.** These are not problems on their own. They are compared with the last audit's figures,
and a guide whose numbers went up is read again:

| Measure | What it counts | Aim |
|---|---|---|
| Version history | Lines like "since 0.9", "(0.4; was 90)", "before 1.2" | None in guides |
| Parentheses | Per 1,000 words of prose, code left out | Under about 15; plain technical writing has under 10 |
| Long sentences | Sentences of 40 words or more | As few as possible |

### 2. Follow the docs literally

In a fresh clone, with a fresh setup and a copy of the sample library, do what the README, the user guide
and each tool's quick start say, exactly as written. Don't use anything you know that they don't say.

- Record each step in a table: the doc and line, the instruction, what you ran, what the doc says should
  happen, and what happened.
- Run the commands a pause message or an error message prints, as printed.
- Start the release downloads (area 8 of the release audit builds them) on each system you can reach.
  Note the systems you couldn't try, and what you reasoned from the code instead.
- If a step needs an account or an online service the docs don't mention, that is a finding.

### 3. Check the structure

- Every page says who it is for and what the reader needs before starting.
- A new user can get from the README to a first result without reading developer material.
- Instructions, methods, measured results and developer notes are on separate pages, or clearly separate
  sections.
- Every page is reachable from the README and the site's `nav`, and links back to the user guide.
- Nothing is explained twice in different words. Nothing is documented that the code no longer has, and
  nothing a user needs is missing: a command, an output file, a setting group.

### 4. Check clarity

Read each guide as a new user would:

- every term is defined where it first appears, or linked to its definition;
- every number has a reason to be there (rule 9);
- each step says what success looks like;
- the commands work on Windows, macOS and Linux, or say which system they are for.

### 5. Check every term and claim

This is the line-by-line part. For every guide, list each technical term and each claim, and look each one
up:

- a setting, in the tool's `info`;
- a default, threshold or limit, in the constant or setting behind it;
- a test claim, in what the test asserts;
- a file, function or module, in the code;
- an outside term, against its standard meaning.

Classify each one:

| Class | Meaning |
|---|---|
| Verified | The code, a test or a standard source supports it |
| Wrong | The code or a test contradicts it |
| Invented | A term or feature that doesn't exist in the code |
| Made-up jargon | A coined term used as if it were standard |
| Misused | A real term used with the wrong meaning |
| Unsupported | A claim with nothing in the repository behind it |
| Unverifiable | Depends on data or systems the repository doesn't have |

Every class but Verified is a finding. The terms that pass go into the glossary.

### 6. Check the writing

Read for the patterns that make the docs hard to use:

- sentences that say nothing checkable;
- clauses joined with colons, and stacks of nouns, where sentences would do;
- personified claims, such as a method that "won't guess" or a picture that "is honest";
- filler that announces what comes next;
- the same idea said twice.

The measurements from step 1 point to the worst pages. Read those first.

### 7. Check every citation

Every Markdown document in the repository is in scope: the READMEs, the guides in `_tools/docs`, the
tool guides, CONTRIBUTING, AGENTS.md, DATA-CREDITS and the interface spec. This step repeats, in full, the
citation work that rules 11 and 12 ask of every change, so that nothing has slipped since the last release.

**Every claim has its citation.** Go through each document line by line, as in step 5, and list every
claim of science or number: a method, a published value, a measured result, a number, a stated limit.
Each one needs a marker, `[n]`, and an entry under `## References`. A claim without one is a finding.
`dev/docs_audit.py` (step 1) already reports markers and entries that don't match; this step finds the
claims that have no marker at all.

**Every citation is accurate.** For each entry under `## References`:

- **An outside source:** open it. Check the authors, year, title, journal, volume, pages and DOI or arXiv
  number against the publisher's page, ADS or arXiv, and check that the source says what the doc claims
  it says. A dead link, a wrong detail or a source that doesn't support the claim is a finding.
- **AstroProc's own code and tests:** open each pinned link (`…/blob/<commit>/<path>#Lx-Ly`). Check that
  the lines still back the claim at that commit, and that the claim still holds on the commit being
  audited: the code may have changed since. When it still holds, re-pin the link to the audited commit
  so that the next audit starts from it. When it no longer holds, the doc is wrong: a finding.
- **A claim with code but no test** says so in its entry. Check that its issue is still open; when the
  test has been written since, cite it.

**Every method has its reason.** On each tool's methods page, `<tool>/HOW-IT-WORKS.md`, check that every step says what
problem it solves, why this method was chosen, and which common alternatives weren't used and why (rule
12). Check that each reason is cited, and that a reason from AstroProc's own results cites a test or a
synthetic run in the repository, not anyone's captures. A step without its reason, or a reason that
nothing in the repository or the literature backs, is a finding.

Record the counts for the [measurements](RELEASE-AUDIT.md#measurements): claims checked, citations
checked, claims without a citation, citations that were wrong, and methods without a reason.

## What the audit leaves behind

- The issues, one per finding, labelled `audit`.
- A comment on the release audit's tracking issue with the step-2 table, the measurements, and the
  findings sorted as blockers, quick fixes and later.
- No report file in the repository. A full report quotes readers and describes real libraries, so it is
  kept out of this public repository. The issues carry everything a contributor needs.

For a patch release, the [short audit](RELEASE-AUDIT.md#the-short-audit-for-a-patch-release) runs only
`dev/docs_audit.py`, and checks that no doc changed since the last release added problems.
