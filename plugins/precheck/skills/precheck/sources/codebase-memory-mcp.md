# Adapter: codebase-memory-mcp (built in)

Type: MCP server. Tool names differ between versions, so discover them; never assume.

## Detect
1. Tool search for `codebase-memory list_projects`. No such tools → this source is not available.
2. Call the project listing. Pick the project whose root path equals the repo root; if none, the
   project whose root path is the closest parent folder of the repo root (some teams index a parent
   folder). No match → not available for this repo.
3. Freshness: if the listing or an index-status tool gives an index time or branch, compare with
   `git -C <root> log -1 --format=%cI` and the current branch. Older or different → `index_warning`.
   Never start indexing yourself; suggest it in the warning instead.

## Query (per changed symbol)
- Find the symbol: the graph search tool, by name and file.
- Callers and callees: the call-path / trace tool (inbound and outbound, depth 1–2), or a
  Cypher-style query tool if offered.
- Routes: the architecture or route listing for the changed module, or the symbol's route edges.
- Cross-service links: HTTP-call edges from or to the symbol, if the graph has them.
- Shared classes: modules that import the changed class.

## Related projects
If the diff calls another service and the project listing also has a project for that service's
code (match by service name or repo name), query that project for the called endpoint too.

## Never
Write to the graph: no indexing, ADRs or other write tools.
