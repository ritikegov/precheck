---
name: precheck
description: Pre-commit review of the current repo's uncommitted changes by four agents (Knowledge, Architect, Senior QA, Security), producing one advisory report with a verdict (Ready / Ready with comments / Not ready). Use when the user types /precheck or says "precheck", "run precheck", "precheck my changes", "is this ready to commit?", "check my changes before commit" or "review my uncommitted changes with precheck". Works in any git repo with no setup.
argument-hint: "[--regression] [--only architect|qa|security] [--keep-tests]"
---

# Precheck

Review the uncommitted changes of the git repo the user is working in, with four agents, and write
one advisory report. Arguments: `$ARGUMENTS`

The skill folder is `${CLAUDE_SKILL_DIR}`; call it SKILL_DIR below and pass its absolute path to
every agent.

## Rules for the whole run
- **Advisory only.** Never fix, edit, stage, stash, commit or reset the user's code, even if a
  finding is obvious. Offer fixes only after the report, and only if the user asks.
- Only the QA agent writes files in the repo (its own `Precheck_*` / `precheck.*` tests), and step 5
  always removes them unless `--keep-tests` was given.
- Keep the conversation small: agents return summaries; long output stays in the run folder.

## Arguments
- `--regression`: QA also runs the existing unit suite of each affected module.
- `--only <architect|qa|security>`: run just that agent (the Knowledge agent always runs first).
- `--keep-tests`: keep QA's generated test files in the repo after the run.

## Steps

### 1. Collect the change
Run from the user's current directory:
```bash
bash "${CLAUDE_SKILL_DIR}/scripts/collect_changes.sh"
```
- Exit 2 → tell the user this folder is not a git repo, and stop.
- Exit 3 → tell the user there are no uncommitted changes to check, and stop.
- Otherwise note `RUN_DIR` (last output line) and `ROOT` (from `RUN_DIR/meta.json`). Pass on any
  warning it printed (for example more than 20 files changed).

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

### 4. Save their outputs
For each agent, write its final ```json block to `RUN_DIR/<agent>.json` (architect, qa, security).
If the block is missing or invalid, write `{"agent":"<agent>","error":"<short reason>","findings":[]}`.
Do not add, remove or re-rate findings yourself.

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
It writes one HTML report to `~/Documents/precheck/<repo>/<service>/<time>-<branch>.html` (the
service is the module the changes are in, for example `orders`, or `orders+billing`), updates
`~/Documents/precheck/<repo>/index.html` (every run of the repo), compares each service with its own
previous run on the same branch, and prints a summary ending with `Saved:` and `All runs:` paths.

### 7. Tell the user
In a few lines: the verdict (advisory) and the service(s) checked, counts by severity, test results,
"since last run" if shown, the two or three findings that matter most in plain words, and the two
paths exactly as printed: the report (`Saved:`) and the list of all runs (`All runs:`). Then ask
whether they want help fixing anything. Do not start fixing on your own.
