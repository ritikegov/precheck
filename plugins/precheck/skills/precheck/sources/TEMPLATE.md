# Adapter template: plug in your own knowledge graph

Copy this file to `~/.precheck/sources/<name>.md` (for example `~/.precheck/sources/my-graph.md`),
fill in the three sections, and Precheck will use it — no change to the plugin, no per-repo setup.
Optionally force it in `~/.precheck/config.json`: `{"knowledge_source": "my-graph"}`.

Your source only has to answer four questions about the changed code: callers, callees, routes, and
cross-service links. Describe how, in plain steps; the Knowledge Agent follows them.

---

# Adapter: <name>

Type: MCP server | command-line tool | HTTP API

## Detect
How to tell, for the repo at `<root>`, whether this source is available and covers it.
- MCP example: "Tool search for `mygraph`. If tools named `mcp__mygraph__*` exist, call
  `mcp__mygraph__projects` and pick the project whose path is `<root>`."
- Command example: "Run `command -v mygraph`. If found, run `mygraph status --root <root>`;
  exit code 0 means the repo is indexed."
- Say how to check freshness (index time or commit vs `git -C <root> rev-parse HEAD`).

## Query
For each changed symbol or file, how to get:
- callers (who calls/uses it),
- callees (what it calls),
- routes that reach it,
- cross-service links.

Command example (placeholders the agent fills in: `<root>`, `<run_dir>`, `<symbol>`, `<file>`):
```bash
mygraph impact --root "<root>" --files "<run_dir>/changed-files.txt" --format text --limit 40
```
`<run_dir>/changed-files.txt` lists the changed files, one per line, as `<status><TAB><path>`.

## Never
List anything the agent must not do with this source (for example: never trigger a re-index,
never call write endpoints).
