# Checklist: Security (Security agent)

Read the "Deployment context" in `formats.md` first and work out, from the repo, where
authentication and permissions are enforced. Judge everything against that evidence; never assume.

0. **Who can call it**: a new or renamed endpoint must be protected the same way its neighbours are:
   the same auth filter, middleware, decorator or guard in the service, or an entry in the permission
   config that the repo uses (route → role/scope). Endpoints that move money or create documents or
   accounts must not be open to ordinary end-user roles. If the permission setup is outside the repo
   or unclear, list it under not_checked.
1. **Data isolation**: if the system is multi-tenant or multi-account, every new read, write, update
   and delete is filtered by the caller's tenant/account — including bulk paths, message consumers
   (no request context: it must come from the message), caches (key includes it) and lookups by id
   alone. Lookups by id alone on user-owned data also need an ownership check.
2. **Injection**: SQL built by concatenation or `String.format`; dynamic `ORDER BY`/column names
   without an allow-list; `LIKE` patterns from input; shell commands or file paths from input;
   expressions (SpEL, JSONPath, templates) evaluated on user input.
3. **Input handling**: unbounded list sizes, string lengths, nesting, upload sizes; mass assignment
   (request fields that set id, owner, status or audit fields); URLs from input that the service then
   calls (SSRF); unsafe deserialisation.
4. **Personal data**: PII logged, put in error messages, events or URLs; PII stored without the
   encryption the module uses elsewhere; masking skipped on a new read path.
5. **Secrets and config**: hardcoded credentials, tokens, keys (also in tests and sample config);
   unsafe defaults if an environment variable is missing (wildcard CORS, debug endpoints, production
   hosts).
6. **Dependencies**: new or upgraded libraries in `pom.xml` / `package.json`; known-vulnerable or
   unmaintained versions; a scanner (`semgrep`, `npm audit`, `trivy`) may be run only if already
   installed, with a timeout.

**Severity boost**: an issue on code reachable from an HTTP route (per the context pack) is one level
higher than the same issue on internal-only code. State the route in the finding.
