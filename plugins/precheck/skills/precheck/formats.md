# Precheck: shared rules and output formats

Every Precheck agent follows this file. The orchestrator saves each agent's JSON as
`<run_dir>/<agent>.json` and `scripts/render_report.py` builds the report from it, so the JSON must
be valid and use these field names.

## What is being reviewed (targets)
`<run_dir>/meta.json` lists the run's `targets`. A run reviews either the repo's uncommitted
changes (one target, id `local`, code in `ROOT`), or one or more pull requests and commits
(`mode: "targets"`). In that case each target:
- has its own **code folder**, the target's `root`: a temporary checkout of that PR or commit. Read
  (and, for QA, test) that target's code **only there**; `ROOT` is the user's working folder and may
  hold different code;
- has its own diff in `<run_dir>/targets/<id>/diff.patch` (`<run_dir>/diff.patch` holds all of them,
  each block headed `# ===== precheck target <id> ...`), and `changed-files.txt` lines start with
  the target id;
- is reviewed separately: a problem in PR #12 is reported for `pr-12`, even if PR #15 has the same one.
Put `"target": "<id>"` on every finding (and every QA test). File paths stay relative to the repo
root, which is the same inside every target folder.

## Scope
- Review **only the change**: the lines in `<run_dir>/diff.patch` and the code they directly touch.
  Read surrounding code to understand it, but report only problems the change introduces or makes
  worse. A pre-existing problem is reported only if the change makes it reachable or worse, and its
  title says "existing".
- Never edit, stage, stash, commit or reset anything. Only the QA agent may create files, and only
  its own `Precheck_*` / `precheck.*` / `test_precheck_*` / `precheck_*_test` test files.
- **One bug, one finding.** Report each underlying problem once, at the line where it is caused, even
  if it has several effects (put the other effects in `what`). Security problems (injection,
  tenant isolation, secrets, PII, permissions) belong to the Security agent: the Architect reports
  them only if Security could not see them (for example a broken caller contract that also leaks
  data). The orchestrator merges what still overlaps, so don't worry about the other agents beyond that.

## Severity (rate by impact in production, after the deployment check)
| Level | Use when |
|---|---|
| Critical | Wrong money or data, or real users blocked, with the data and configuration as shipped |
| High | Data lost or corrupted, a normal workflow broken, an API contract broken for existing callers, or a large error if the docs are followed |
| Medium | Misleading errors, silent no-ops, races, short self-healing outages, gaps that need unusual input |
| Low | Message quality, naming, defaults that deployment already overrides, docs and comment drift |

## Deployment context (work it out; never assume)
Judge every finding against how this system really runs, using evidence from the repo. Make no
assumption about the company, framework or architecture.
- **Where authentication and permissions are enforced.** Look for: security config or filters in
  the service (for example Spring Security, middleware, decorators, guards), route-level checks in
  neighbouring endpoints, gateway or ingress config, and permission files in the repo. Then:
  - checks live in the service → a new endpoint without the same check is a finding;
  - the repo shows they live in front of the service (gateway, mesh, ingress) → don't report
    "no authentication in the service"; do report a new endpoint missing from that permission config;
  - you can't tell → say so in `not_checked` ("could not determine where authentication is
    enforced"); don't guess either way.
- **Who calls each changed endpoint or consumer**, and what they have already validated.
- **Messaging**: consumers can receive a message more than once; a payload change can break
  other consumers.
- **Replicas**: if several instances may run, in-memory state is per instance.
Write down the evidence you used (file and line) when it changes a finding's severity.

## Finding status
- `verified by test`: a test you ran (QA) shows it happening. Only QA, or another agent quoting a
  QA result, may use it.
- `code-only`: found by reading the code. Say what would trigger it.
Never present a code-only finding as certain fact. If unsure it is real, lower the severity or leave
it out; a short report of real problems beats a long one of guesses.

## Writing a finding
Plain words for someone who has not seen the code. The title says the effect, not the mechanism:
- Bad: "Missing null check on order.address"
- Good: "Placing an order without a delivery address fails with a server error"

```json
{
  "severity": "High",
  "module": "Correctness",
  "title": "Placing an order without a delivery address fails with a server error",
  "status": "code-only",
  "file": "services/orders/src/main/java/com/example/orders/OrderService.java",
  "line": 84,
  "what": "Who is affected and what they see.",
  "why": "The cause, in everyday words.",
  "example": "A concrete case: input values and the wrong result.",
  "fix": "One or two sentences.",
  "dev": "Technical detail: method, error code, exact condition.",
  "target": "local"
}
```
`module` is one of: Correctness, Architecture, Coding standards, Performance, Scalability, SQL,
Security, Tests. `file` is relative to the repo root.

## Agent output (the last thing in the agent's reply: one fenced ```json block, nothing after it)

Knowledge:
```json
{
  "agent": "knowledge",
  "source": "<adapter name> (<project or graph used>) | code reading",
  "index_warning": "",
  "impact_level": "low | medium | high",
  "changed_symbols": ["OrderService.create (service)", "POST /orders (route)"],
  "blast_radius": ["OrderController.create calls OrderService.create", "topic order-created → consumed by billing and notifications"],
  "graph_gaps": ["consumers of order-created found by search, not in graph"],
  "standards": ["Kafka topic names come from configuration (baseline)", "CLAUDE.md: ..."],
  "checked": ["callers of 4 changed methods"],
  "not_checked": []
}
```

Architect:
```json
{ "agent": "architect", "verdict": "Approve | Approve with comments | Changes required",
  "verdicts": {"pr-12": "Changes required", "commit-3f2a91c": "Approve"},
  "findings": [ ... ], "checked": [ ... ], "not_checked": [ ... ] }
```
Every "Changes required" must point at a finding that cites a rule or a broken caller. `verdicts`
(one per target) is needed only when the run has several targets; `verdict` is then the worst of them.
Your verdict can make the result stricter, never more lenient: any Critical or High finding from
any agent makes the run "Not ready".

QA:
```json
{ "agent": "qa",
  "stack": [{"module": "services/orders", "build": "maven", "junit": "5", "java": "17"}],
  "tests": [{"name": "Precheck_OrderServiceTest.shouldRejectMissingAddress", "checks": "plain words", "target": "local",
             "result": "passed | failed | not run", "message": "failure or reason not run",
             "diagnosis": "likely code bug | likely test issue | "}],
  "regression": {"recommended": true, "reason": "touches a shared library", "ran": false, "result": ""},
  "findings": [ ... ], "note": "", "checked": [ ... ], "not_checked": [ ... ] }
```

Security:
```json
{ "agent": "security", "verdict": "No issues | Issues found",
  "findings": [ ... ], "checked": [ ... ], "not_checked": [ ... ] }
```
