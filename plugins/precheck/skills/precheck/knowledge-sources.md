# Knowledge sources: pluggable, never required

The Knowledge Agent needs answers to four questions about the changed code:
1. **Callers**: who calls or uses each changed symbol (method, class, route handler)?
2. **Callees**: what does it call?
3. **Routes**: which HTTP routes reach it?
4. **Cross-service links**: which other services call it, or does it call?

A *knowledge source* is anything that can answer them: an MCP server, a command-line tool, an API.
Each source is described by one **adapter file** (markdown) that says how to tell whether the source
covers this repo and how to ask the four questions. Precheck never depends on a specific source; if
none is available it reads the code itself.

## Where adapters live
- Built in: `SKILL_DIR/sources/*.md` — ships `codebase-memory-mcp.md` (`TEMPLATE.md` is a guide, not an adapter).
- Added by the user, no plugin change needed: `~/.precheck/sources/*.md`. A user file with the same
  name as a built-in one replaces it. `SKILL_DIR/sources/TEMPLATE.md` shows how to write one.

## Which source is used
Read `~/.precheck/config.json` if it exists (it is optional):
```json
{
  "knowledge_source": "auto",
  "auto_order": ["my-graph", "codebase-memory-mcp"]
}
```
- `"knowledge_source"`: `"auto"` (default), `"none"` (always read the code), or an adapter name
  (the file name without `.md`) to always use that source.
- `"auto_order"`: the adapters to try in `auto` mode, in order. Default: every user adapter in
  `~/.precheck/sources/` (alphabetical), then `codebase-memory-mcp`.

In `auto` mode, follow each adapter's **Detect** section in order; use the first that says it covers
this repo. If none does, use code reading (below). Write the chosen source in `source` (adapter name +
the project or graph it used) and any staleness problem in `index_warning`.

If an adapter is named but fails (tools missing, command errors, no project for this repo), say so in
`index_warning` and fall back to code reading — never stop the run.

## Using an adapter
Follow its **Query** section for each changed symbol. Keep calls small (one symbol at a time, with
limits). The uncommitted change is never in any index: treat the diff as the change on top of what
the source knows, and mark new symbols as "new in this change".

## Code reading (fallback, always available)
From the repo root, with Grep/Glob:
- callers: the changed method and class names (`\bmethodName\(`, `\bClassName\b`), excluding tests;
- importers of a changed class: `import .*\.ClassName;` / `from '.*ClassName'`;
- routes: `@RequestMapping|@PostMapping|@GetMapping|@PutMapping|router\.(get|post|put)` near the handler;
- cross-service calls: config keys with `host`/`url`/`endpoint` used next to the changed code.
Mark these items "from code, not in graph".

## Always, whatever the source
- **Messaging** (Kafka, RabbitMQ, SQS, pub/sub …): resolve every topic or queue config key in the
  diff to its name in the repo's configuration, then search code and config for producers and
  consumers of it. Graphs rarely link messaging.
- **Migrations**: list new or changed files under `db/migration`.
- **Shared libraries**: if the change is in a library module used by others, list the modules that
  depend on it (search `pom.xml` / `package.json` for the artifact) and note that they pick the change
  up only when they upgrade the library version.
- **Other services**: cross-service URLs usually come from configuration, so trace them by hand
  (config key → host → endpoint) even when a source gives cross-service links.
