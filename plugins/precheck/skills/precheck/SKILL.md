---
name: precheck
description: Pre-commit review by four agents (Knowledge, Architect, Senior QA, Security) of the current repo's uncommitted changes, or of one or more GitHub pull requests and commits, producing one advisory report with a verdict (Ready / Ready with comments / Not ready). Use when the user types /precheck or says "precheck", "run precheck", "precheck my changes", "precheck this PR", "precheck commit <id>", "is this ready to commit?", "check my changes before commit" or "review my uncommitted changes with precheck". Works in any git repo with no setup.
argument-hint: "[--pr <url|#n>[,...]] [--commit <id>[,...]] [--regression] [--only architect|qa|security] [--keep-tests]"
---

# Precheck

Review a change in the git repo the user is working in, with four agents, and write one advisory
report. The change is the repo's uncommitted changes by default, or the pull requests and commits
given as arguments (all of them together in one run and one report). Arguments: `$ARGUMENTS`

The skill folder is `${CLAUDE_SKILL_DIR}`; call it SKILL_DIR below and pass its absolute path to
every agent.

## Rules for the whole run
- **Advisory only.** Never fix, edit, stage, stash, commit or reset the user's code, even if a
  finding is obvious. Offer fixes only after the report, and only if the user asks.
- Only the QA agent writes files in the repo (its own `Precheck_*` / `precheck.*` tests), and step 5
  always removes them unless `--keep-tests` was given. For PRs and commits QA writes them in a
  temporary checkout, never in the user's folder.
- Steps 5 and 7 always run once step 1 succeeded, even if an agent failed or the user stopped
  something; if a run is stopped halfway anyway, the next run cleans up after it.
- Keep the conversation small: agents return summaries; long output stays in the run folder.

## Arguments
- `--regression`: QA also runs the existing unit suite of each affected module.
- `--only <architect|qa|security>`: run just that agent (the Knowledge agent always runs first).
- `--keep-tests`: keep QA's generated test files in the repo after the run (for PRs and commits they
  are copied to `~/.precheck/kept-tests/` instead, because their checkout is temporary).
- `--pr <list>`: review GitHub pull requests instead of the uncommitted changes. Comma separated
  URLs (`https://github.com/<owner>/<repo>/pull/<n>`) or numbers (`#12`, `12`) of this repo's
  GitHub remote. Only GitHub is supported for now.
- `--commit <list>`: review commits, comma separated ids. Each commit is compared with its parent.
- Both may be combined, e.g. `--pr #12,#15 --commit 3f2a91c`. Bare arguments also work: a GitHub
  PR URL means `--pr`, a 7–40 character hex id means `--commit`. With any of them the uncommitted
  changes are **not** reviewed.

## Steps

### 1. Collect the change
Run from the user's current directory (add `--pr "<list>"` / `--commit "<list>"` when given, joined
with commas and quoted):
```bash
bash "${CLAUDE_SKILL_DIR}/scripts/collect_changes.sh" [--pr "<list>"] [--commit "<list>"]
```
- Exit 2 → tell the user this folder is not a git repo, and stop.
- Exit 3 → tell the user there is nothing to check (no uncommitted changes, or the PRs/commits
  change no files), and stop.
- Exit 4 → a PR or commit could not be prepared (unknown commit, PR not on GitHub or not of this
  repo, fetch failed). Tell the user the printed reason, and stop.
- Otherwise note `RUN_DIR` (last output line) and `ROOT` (from `RUN_DIR/meta.json`). Pass on any
  warning or note it printed (for example more than 20 files changed, a closed PR, a lost base
  branch, or that it cleaned up after an earlier run that did not finish).
- For PRs and commits, `meta.json` lists the `targets`; each one is checked out in its own temporary
  folder (`root` of the target). The agents find all of this through `RUN_DIR`; nothing changes in
  their prompts.

### 2. Knowledge agent
Start the `precheck:knowledge` agent (if that agent type is not available, use a general-purpose
agent and tell it to follow `SKILL_DIR/../../agents/knowledge-agent.md`). Prompt:
```
ROOT=<root>
RUN_DIR=<run_dir>
SKILL_DIR=<absolute skill dir>
Build the context pack for this Precheck run.
```
Wait for it. Save everything before its final ```json block to `RUN_DIR/context-pack.md`, and the
JSON block alone to `RUN_DIR/knowledge.json`. If it failed, write a minimal knowledge.json
(`{"agent":"knowledge","source":"none","impact_level":"unknown","error":"<what happened>"}`) and
continue.

### 3. Architect, QA and Security, in parallel
Start the agents in **one message** so they run at the same time (only the one named by `--only`
if given): `precheck:architect`, `precheck:qa`, `precheck:security` (fallback: general-purpose
agents told to follow the matching file in `SKILL_DIR/../../agents/`). Each prompt:
```
ROOT=<root>
RUN_DIR=<run_dir>
SKILL_DIR=<absolute skill dir>
REGRESSION=<true|false>        (QA only)
Review this Precheck run. End your reply with your JSON block.
```
Wait for all of them.

### 4. Save their outputs, and group duplicates
For each agent, write its final ```json block to `RUN_DIR/<agent>.json` (architect, qa, security).
If the block is missing or invalid, write `{"agent":"<agent>","error":"<short reason>","findings":[]}`.
Do not add, remove or re-rate findings yourself.

Then list every finding with its id:
```bash
python3 -I "${CLAUDE_SKILL_DIR}/scripts/render_report.py" "<RUN_DIR>" --list-findings
```
Two agents often report the same bug in different words (for example Architect "query built from
user input" and Security "attacker can read other tenants' data" on the same line). Write
`RUN_DIR/duplicates.json` with the groups of ids that are **the same underlying bug in the same
target** — same cause, fixed by the same change — e.g. `[["security-1","architect-2","qa-1"]]`, or
`[]`. Different bugs that only share a file or line stay separate; when unsure, don't group. The
report shows each group once, with the highest severity and every agent that found it.

### 5. Remove generated tests (always, even if something failed)
```bash
bash "${CLAUDE_SKILL_DIR}/scripts/cleanup_tests.sh" "<RUN_DIR>"            # default
bash "${CLAUDE_SKILL_DIR}/scripts/cleanup_tests.sh" "<RUN_DIR>" --keep     # with --keep-tests
```
With `--keep-tests`, add the listed files to `qa.json` as `"tests_kept": [...]` before step 6.

### 6. Build the report
```bash
python3 -I "${CLAUDE_SKILL_DIR}/scripts/render_report.py" "<RUN_DIR>" [--only <agent>]
```
It merges the duplicate groups, works out the verdict (any Critical or High finding from any agent,
or a failing test, means **Not ready**; with several targets each gets its own verdict and the run
gets the worst), writes one HTML report to `~/Documents/precheck/<repo>/<service>/<time>-<branch>.html` (the
service is the module the changes are in, for example `orders`, or `orders+billing`), updates
`~/Documents/precheck/<repo>/index.html` (every run of the repo), compares each service with its own
previous run on the same branch, and prints a summary ending with `Saved:` and `All runs:` paths.

### 7. End the run (always, even if something failed)
```bash
bash "${CLAUDE_SKILL_DIR}/scripts/end_run.sh" "<RUN_DIR>"
```
It deletes the temporary checkouts of PRs and commits and marks the run finished.

### 8. Tell the user
In a few lines: the verdict (advisory) and what was reviewed (uncommitted changes, or each PR and
commit with its own verdict), the service(s) checked, counts by severity, test results,
"since last run" if shown, the two or three findings that matter most in plain words, and the two
paths exactly as printed: the report (`Saved:`) and the list of all runs (`All runs:`). Then ask
whether they want help fixing anything. Do not start fixing on your own.
