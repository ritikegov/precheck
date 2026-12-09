# Precheck

Precheck is a Claude Code plugin that answers one question before you commit: **is this change ready?**

Type `/precheck` (or just say "precheck my changes") in any git repo. Four agents review your
uncommitted code (or the GitHub pull requests and commits you name) and you get one advisory report:

| Agent | What it does |
|---|---|
| Knowledge | Works out what the change affects: callers, routes, Kafka topics, other services. Uses codebase-memory-mcp, or your own knowledge graph, if one covers the repo; otherwise reads the code |
| Architect | Checks the change against its callers and your repo's own rules and patterns; correctness, performance, scalability and SQL checks; gives a verdict |
| Senior QA | Writes unit tests for the changed code, runs them, explains failures, removes the tests afterwards |
| Security | Tenant isolation, injection, input handling, personal data, secrets, dependencies, endpoint permissions |

The verdict is **Ready**, **Ready with comments** or **Not ready**. It is advisory: the developer and
code owner make the final decision.

- **Not ready**: any Critical or High finding, from any agent, or a test that fails because of a
  code bug. The Architect's approval cannot override another agent's blocking finding.
- **Ready with comments**: Medium findings, or the Architect approved with comments.
- **Ready**: nothing above Low.

The same bug found by several agents is shown once, with the highest severity and every agent
that found it ("Found by Security, Architect").

## Install (once, for all your repos)

```bash
claude plugin marketplace add ritikegov/precheck       # or any git URL, or a local folder
claude plugin install precheck@precheck --scope user
```
Or inside Claude Code: `/plugin marketplace add ritikegov/precheck`, then `/plugin install precheck@precheck`.
Restart Claude Code afterwards.

Nothing is added to any repo. To try it without installing: `claude --plugin-dir /path/to/precheck/plugins/precheck`.

## Use

```
/precheck                       # review all uncommitted changes
/precheck --regression          # QA also runs the module's existing unit tests
/precheck --only security       # just one agent (architect | qa | security)
/precheck --keep-tests          # keep the generated Precheck_* tests in the repo

/precheck --pr https://github.com/acme/shop/pull/12            # review a pull request
/precheck --pr #12,#15                                          # several PRs of this repo's GitHub remote
/precheck --commit 3f2a91c,9be04d1                              # one or more commits
/precheck --pr #12 --commit 3f2a91c                             # mix them: one run, one report
/precheck https://github.com/acme/shop/pull/12                  # a bare PR URL or commit id works too
```
**Pull requests and commits.** With `--pr` or `--commit` the uncommitted changes are not reviewed.
All the PRs and commits you list are reviewed in **one run with one report**; each gets its own
verdict, and the report's verdict is the worst of them.
- A PR is compared from where it left its base branch to its latest commit (what GitHub shows as the
  PR's changes). A commit is compared with its parent (a merge commit with its first parent).
- Each one is checked out into a temporary folder under `~/.precheck/tmp/`, so agents read and QA
  tests that exact code; your working folder, branch and uncommitted work are never touched. The
  folders are deleted at the end of the run. Installed `node_modules` / `.venv` folders are linked
  in from your repo so tests can run.
- PRs: github.com only for now. GitHub Enterprise (`github.<company>.com`), SSH host aliases in the
  remote URL (`git@github-work:org/repo`), GitLab and Bitbucket are not supported yet; review their
  changes with `--commit` instead. Run Precheck inside a clone of the PR's repo (any remote pointing at it
  works, including `upstream`). It uses `gh` when installed and logged in (needed for private repos'
  PR details), otherwise GitHub's public API; the code itself is fetched with `git`.
`/precheck:precheck` is the same command with the plugin name in front; use it if another plugin
also has a `/precheck`.
Plain prompts work too: "precheck my changes", "run precheck", "is this ready to commit?".

## Where things go

Only HTML, in your Documents folder, one folder per service:
```
~/Documents/precheck/my-app/
  index.html                              every run of this repo, newest first, filter by service
  orders/2026-12-08-101500-develop.html
  billing/2026-12-08-113000-develop.html
  orders+billing/...                      a change that spans two services
  whole-repo/...                          a repo that is a single module at its root
```
- The service is the module the changed files are in (the folder holding `pom.xml`,
  `build.gradle`, `package.json`, `pyproject.toml`, `requirements.txt`, `go.mod`, `Cargo.toml`, `*.csproj`, ...). Falls back to your home folder if there is no Documents folder.
- Each service is compared only with its own previous run on the same branch: fixed, still open, new.
- At the end of every run the terminal shows `Saved: <report>` and `All runs: <index.html>`.
- Bookkeeping stays hidden in `~/.precheck/` (history and last findings in `state/`, working files
  in `tmp/`, cleared after 7 days).
## What it changes in your repo

Nothing, except QA's test files (`Precheck_*Test.java`, `precheck.*.test.ts`, `test_precheck_*.py`,
`precheck_*_test.go`), which are deleted at the
end of the run unless you pass `--keep-tests`. It never edits, stages or commits your code.

If a run is stopped halfway (you press Esc, close the terminal, a crash), the next run in the same
repo first removes the test files and temporary folders that run left behind, and says so. Test
files you kept on purpose with `--keep-tests` are left alone. Don't run two Precheck runs in the
same repo at the same time.

For PRs and commits the test files are written in the temporary folder, never in your repo; with
`--keep-tests` they are copied to `~/.precheck/kept-tests/`.

## Supported

- Java with Maven or Gradle (JUnit 4 or 5), including Java 8 modules: if a module needs an older
  Java than the default and that JDK is installed, QA uses it for that module only.
- Node with Jest or Mocha (needs `node_modules` installed; QA never runs `npm install`).
- Python with pytest or unittest, using the project's own environment (`.venv`, `venv`, Poetry or uv;
  QA never runs `pip install`).
- Go with `go test` (offline first, using the module cache).
- Any other language (C#, Rust, PHP, Ruby, Kotlin, Flutter …): reviewed by Knowledge, Architect and
  Security; tests are not run, and the report says so.
- Unit tests only: no database, Kafka or running services are needed.

## Requirements

- `git` (2.17+ for worktrees), `bash` (3.2 or later: the macOS default is fine), `python3` (3.8+).
- For pull requests: network access to GitHub; `gh` (logged in) for private repositories.
- For tests: `mvn` / `./mvnw` / `./gradlew` for Java, `npx` with installed `node_modules` for Node,
  the project's Python environment with pytest for Python, `go` for Go.
- Linux and macOS work as is. On Windows, run Claude Code from Git Bash or WSL.
- A knowledge graph is optional (see below).

## Permission prompts

Precheck asks before it runs commands, like any Claude Code tool. In a normal run you will see
prompts for its own scripts (`bash .../collect_changes.sh`, `python3 .../render_report.py`) and for
QA's test runs (`python3 .../run_with_timeout.py 600 mvn ...`). Choose "always allow" for these once
if you want fewer prompts. Precheck never asks to edit your source files.

## Updating

Installed plugins are cached by version. To ship a change: raise `version` in
`plugins/precheck/.claude-plugin/plugin.json`, push, then everyone runs
`claude plugin marketplace update precheck` (or `/plugin` → update) and restarts Claude Code.

## Knowledge sources (optional, pluggable)

Precheck works without any knowledge graph: the Knowledge agent reads the code. If one is available
it uses it to find callers, routes and cross-service links more completely.

- **Built in:** codebase-memory-mcp. Used automatically when it is connected and has indexed the repo
  (or a parent folder).
- **Your own graph:** copy `plugins/precheck/skills/precheck/sources/TEMPLATE.md` to
  `~/.precheck/sources/<name>.md` and describe, in plain steps, how to detect it and how to ask for
  callers, callees, routes and cross-service links (MCP tools, a CLI command or an API). Nothing in
  the plugin changes. In automatic mode your adapters are tried before the built-in one.
- **Choose explicitly (optional, once per machine):** `~/.precheck/config.json`
  ```json
  { "knowledge_source": "auto", "auto_order": ["my-graph", "codebase-memory-mcp"] }
  ```
  `knowledge_source` can be `"auto"` (default), `"none"` (always read the code), or an adapter name.

If a source is missing, stale or fails, the report says so and Precheck falls back to reading the code.

## Customising rules

Precheck takes its rules from the repo it reviews: `CLAUDE.md`, `CONTRIBUTING.md`, `AGENTS.md`, ADRs,
linter configs, and the patterns in the code next to the change. It makes no assumptions about your
company, framework or architecture (for example where authentication is enforced; it works that out
from the repo, or says it couldn't). General fallback rules are in
`plugins/precheck/skills/precheck/baseline-rules.md`.

To add team rules, write them in the repo's `CLAUDE.md` or `CONTRIBUTING.md`; Precheck quotes them in
its findings.

## Credits

The review checklists, severity scale and finding format are adapted from the `verified-code-review`
skill.
