#!/usr/bin/env python3
"""Build the Precheck HTML report from one run's agent outputs.

Usage: render_report.py <run_dir> [--only architect|qa|security]
       render_report.py <run_dir> --list-findings      list every agent finding with its id, for duplicates.json

Reads from <run_dir>:
  meta.json, changed-files.txt   written by collect_changes.sh (meta.json lists the run's targets:
                                 uncommitted changes, or one or more PRs and commits)
  knowledge.json                 Knowledge Agent summary            (required)
  architect.json, qa.json, security.json                            (optional with --only)
  duplicates.json                optional: [["security-1", "architect-2"], ...] groups of finding ids that
                                 are the same bug (written by the orchestrator); merged into one finding

The same bug reported by several agents is shown once: groups from duplicates.json, plus findings in
the same target and file, a few lines apart, with similar titles. The merged finding keeps the highest
severity, "verified by test" if any report had it, and lists every agent that found it.

Verdict: any Critical or High finding (from any agent) or a failing test (code bug) → Not ready.
Otherwise the Architect's verdict, but any Medium finding makes "Ready" at most "Ready with comments".
With several targets each gets its own verdict and the overall verdict is the worst of them.

Writes (the only files meant for people):
  <Documents>/precheck/<repo>/<service>/<timestamp>-<branch>.html    the report
  <Documents>/precheck/<repo>/index.html                             every run of the repo, newest first

Keeps its own bookkeeping out of sight, in ~/.precheck/state/<repo>/:
  runs.json                                  history behind index.html
  <service>/last-findings-<branch>.json      last findings per service, for "since last run"

<service> is the module (folder holding pom.xml / build.gradle / package.json / pubspec.yaml / go.mod)
of the changed files (pom.xml, build.gradle, package.json, pyproject.toml, setup.py, requirements.txt, go.mod,
Cargo.toml, *.csproj …), for example "orders"; a change across modules is "orders+billing".
Each service is compared only with that service's previous run on the same branch.
"""
import html
import json
import re
import subprocess
import sys
from pathlib import Path

SEVERITIES = ["Critical", "High", "Medium", "Low"]
AGENTS = ["architect", "qa", "security"]
AGENT_TITLE = {"architect": "Architect", "qa": "QA", "security": "Security", "knowledge": "Knowledge"}
ROOT_SERVICE = "whole-repo"  # changes in a module that sits at the repo root, or outside any module
BUILD_FILES = ("pom.xml", "build.gradle", "build.gradle.kts", "package.json", "pubspec.yaml", "go.mod",
               "pyproject.toml", "setup.py", "setup.cfg", "requirements.txt", "Cargo.toml")
BUILD_GLOBS = ("*.csproj",)
e = html.escape


# ---------------------------------------------------------------- helpers
def documents_dir() -> Path:
    try:
        out = subprocess.run(["xdg-user-dir", "DOCUMENTS"], capture_output=True, text=True, timeout=5)
        p = Path(out.stdout.strip())
        if out.returncode == 0 and p.is_dir() and p != Path.home():
            return p
    except (OSError, subprocess.SubprocessError):
        pass
    p = Path.home() / "Documents"
    return p if p.is_dir() else Path.home()


def slug(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9._+-]+", "-", s).strip("-") or "x"


def load(run_dir: Path, name: str):
    f = run_dir / name
    if not f.exists():
        return None
    try:
        return json.loads(f.read_text())
    except json.JSONDecodeError as err:
        return {"agent": name.split(".")[0], "error": f"could not parse {name}: {err}", "findings": []}


def module_of(root: Path, rel_path: str, repo: str) -> str:
    """Name of the nearest folder (up to the repo root) that holds a build file."""
    p = (root / rel_path).parent
    while True:
        if any((p / b).exists() for b in BUILD_FILES) or any(next(p.glob(g), None) for g in BUILD_GLOBS):
            return ROOT_SERVICE if p == root else p.name
        if p == root or root not in p.parents:
            return ROOT_SERVICE
        p = p.parent


def norm_sev(s) -> str:
    s = str(s or "").strip().capitalize()
    return s if s in SEVERITIES else "Low"


def words(t) -> set:
    return {w for w in re.findall(r"[a-z0-9]+", str(t or "").lower()) if len(w) > 2}


def similarity(a, b) -> float:
    wa, wb = words(a), words(b)
    return len(wa & wb) / len(wa | wb) if wa and wb else 0.0


def agents_of(f: dict) -> list:
    return f.get("agents") or [f.get("agent")]


def titles_of(f: dict) -> list:
    return [f.get("title")] + list(f.get("also") or [])


def same_finding(a: dict, b: dict) -> bool:
    """Same finding in two runs (for "since last run")."""
    if not set(agents_of(a)) & set(agents_of(b)) or (a.get("file") or "") != (b.get("file") or ""):
        return False
    return any(similarity(x, y) >= 0.4 for x in titles_of(a) for y in titles_of(b))


def as_line(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def same_bug(a: dict, b: dict) -> bool:
    """Two findings of one run that are, with high confidence, the same bug."""
    if a["target"] != b["target"] or not a.get("file") or a.get("file") != b.get("file"):
        return False
    sim = similarity(a.get("title"), b.get("title"))
    la, lb = as_line(a.get("line")), as_line(b.get("line"))
    near = la is not None and lb is not None and abs(la - lb) <= 3
    return (near and sim >= 0.3) or sim >= 0.6


AGENT_RANK = {"qa": 0, "security": 1, "architect": 2}


def merge_duplicates(findings: list, groups: list) -> list:
    """One finding per bug: union the given id groups and the same_bug pairs, then merge each cluster."""
    by_id = {f["id"]: f for f in findings}
    parent = {i: i for i in by_id}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(x, y):
        if by_id[x]["target"] == by_id[y]["target"]:  # the same bug in two PRs must be fixed twice
            parent[find(x)] = find(y)

    for g in groups or []:
        ids = [i for i in g if i in by_id] if isinstance(g, list) else []
        for x, y in zip(ids, ids[1:]):
            union(x, y)
    for i, a in enumerate(findings):
        for b in findings[i + 1:]:
            if same_bug(a, b):
                union(a["id"], b["id"])

    clusters = {}
    for f in findings:
        clusters.setdefault(find(f["id"]), []).append(f)
    merged = []
    for members in clusters.values():
        members.sort(key=lambda f: (f["status"] != "verified by test", SEVERITIES.index(f["severity"]),
                                    AGENT_RANK.get(f["agent"], 9)))
        m = dict(members[0])  # text and status from the best-proven report...
        m["severity"] = min((f["severity"] for f in members), key=SEVERITIES.index)  # ...rating from the most severe
        m["agents"] = sorted({f["agent"] for f in members}, key=lambda a: AGENT_RANK.get(a, 9))
        m["ids"] = [f["id"] for f in members]
        m["also"] = list(dict.fromkeys(f.get("title") for f in members[1:]
                                       if f.get("title") and f.get("title") != m.get("title")))
        merged.append(m)
    return merged


def failing_tests(qa: dict) -> list:
    return [t for t in (qa or {}).get("tests", []) if str(t.get("result", "")).lower() == "failed"
            and "test issue" not in str(t.get("diagnosis", "")).lower()]


ARCH_VERDICT = {"approve": "Ready", "approve with comments": "Ready with comments", "changes required": "Not ready"}
VERDICT_ORDER = ["Ready", "Ready with comments", "Not ready"]


def overall_verdict(findings: list, failing: list, architect_verdict) -> str:
    """A blocking finding from any agent blocks: the Architect's verdict can only make it stricter."""
    sev = {f["severity"] for f in findings}
    if "Critical" in sev or "High" in sev or failing:
        return "Not ready"
    base = ARCH_VERDICT.get(str(architect_verdict or "Approve").strip().lower(), "Ready")
    return "Ready with comments" if ("Medium" in sev and base == "Ready") else base


def worst(verdicts) -> str:
    return max(verdicts, key=VERDICT_ORDER.index) if verdicts else "Ready"


# ---------------------------------------------------------------- main
def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    run_dir = Path(sys.argv[1]).expanduser()
    only = sys.argv[sys.argv.index("--only") + 1] if "--only" in sys.argv else None
    expected = [only] if only else AGENTS

    meta = json.loads((run_dir / "meta.json").read_text())
    root, repo, branch = Path(meta["root"]), meta["repo"], meta["branch"]
    targets = meta.get("targets") or [{"id": "local", "kind": "local", "label": "uncommitted changes",
                                       "root": str(root)}]
    tids = [t["id"] for t in targets]
    troot = {t["id"]: Path(t.get("root") or root) for t in targets}
    tlabel = {t["id"]: t.get("label") or t["id"] for t in targets}
    multi = len(targets) > 1
    knowledge = load(run_dir, "knowledge.json") or {}
    outputs = {a: load(run_dir, f"{a}.json") for a in AGENTS}
    qa = outputs.get("qa") or {}

    # Changed files per target ("<target>\t<status>\t<path>"; older runs wrote "<status>\t<path>").
    changed = []
    for line in (run_dir / "changed-files.txt").read_text().splitlines():
        parts = line.rstrip("\n").split("\t")
        if line.strip():
            changed.append((parts[0] if len(parts) >= 3 and parts[0] in tids else tids[0], parts[-1]))

    def target_of(item) -> str:
        t = item.get("target")
        if t in tids:
            return t
        hits = [tid for tid, p in changed if item.get("file") and p == item.get("file")]
        return hits[0] if hits else tids[0]

    # Services touched by this run.
    services = sorted({module_of(troot[t], p, repo) for t, p in changed}) or [ROOT_SERVICE]
    label = "+".join(services) if len(services) <= 3 else f"{'+'.join(services[:3])}+{len(services) - 3}-more"
    label_slug = slug(label)

    # Findings as the agents reported them, each with an id ("security-1") the orchestrator can group by.
    raw = []
    for agent, out in outputs.items():
        for i, f in enumerate((out or {}).get("findings", []) or [], 1):
            f = dict(f)
            f["agent"] = agent
            f["id"] = f"{agent}-{i}"
            f["severity"] = norm_sev(f.get("severity"))
            f["status"] = f.get("status") or "code-only"
            f["target"] = target_of(f)
            raw.append(f)

    if "--list-findings" in sys.argv:
        for f in raw:
            loc = f"{f.get('file') or '-'}:{f.get('line') or '-'}"
            why = str(f.get("why") or f.get("what") or "")[:140]
            print(f"{f['id']} [{f['severity']}] {f['target']} {loc} — {f.get('title')} | {why}")
        return 0

    dup_file = run_dir / "duplicates.json"
    try:
        groups = json.loads(dup_file.read_text()) if dup_file.exists() else []
    except json.JSONDecodeError:
        groups = []
    findings = merge_duplicates(raw, groups)
    for f in findings:
        f["service"] = module_of(troot[f["target"]], f["file"], repo) if f.get("file") else label
        if f["service"] not in services:
            f["service"] = label
    findings.sort(key=lambda f: (SEVERITIES.index(f["severity"]), tids.index(f["target"]),
                                 AGENT_RANK.get(f["agent"], 9), f.get("file") or ""))
    for i, f in enumerate(findings, 1):
        f["n"] = i

    # Verdict per target; the run's verdict is the worst of them.
    arch = outputs.get("architect") or {}
    failing = failing_tests(qa)
    per_target = {}
    for t in tids:
        arch_v = (arch.get("verdicts") or {}).get(t) or (arch.get("verdict") if not multi else None)
        per_target[t] = overall_verdict([f for f in findings if f["target"] == t],
                                        [x for x in failing if target_of(x) == t], arch_v)
    verdict = worst(list(per_target.values()))

    # Compare each service with its own previous run on this branch.
    state_dir = Path.home() / ".precheck" / "state" / slug(repo)
    since = {}
    for svc in sorted({f["service"] for f in findings} | set(services)):
        last_file = state_dir / slug(svc) / f"last-findings-{slug(branch)}.json"
        mine = [f for f in findings if f["service"] == svc]
        prev_all = json.loads(last_file.read_text()).get("findings", []) if last_file.exists() else []
        # Only agents that ran this time can confirm a finding fixed; keep the others' findings as they were.
        prev = [p for p in prev_all if set(agents_of(p)) & set(expected)]
        kept = [p for p in prev_all if not set(agents_of(p)) & set(expected)]
        if last_file.exists():
            still = [f for f in mine if any(same_finding(f, p) for p in prev)]
            for f in mine:
                f["since"] = "still open" if f in still else "new"
            fixed = [p for p in prev if not any(same_finding(p, f) for f in mine)]
            since[svc] = {"previous": json.loads(last_file.read_text()).get("timestamp", "?"), "fixed": fixed,
                          "still": len(still), "new": len(mine) - len(still)}
        last_file.parent.mkdir(parents=True, exist_ok=True)
        last_file.write_text(json.dumps({"timestamp": meta["timestamp"], "findings": kept + [
            {k: f.get(k) for k in ("agent", "agents", "also", "severity", "module", "title", "file", "line", "target")}
            for f in mine]}, indent=2))

    # Per agent: the bugs it found (a merged bug counts for every agent that found it). Total: unique bugs.
    counts = {a: {s: 0 for s in SEVERITIES} for a in AGENTS}
    for f in findings:
        for a in f["agents"]:
            counts[a][f["severity"]] += 1
    total = {s: sum(1 for f in findings if f["severity"] == s) for s in SEVERITIES}
    merged_away = len(raw) - len(findings)
    tests = qa.get("tests", []) or []

    def agent_verdict(a):
        out = outputs.get(a)
        if a not in expected:
            return "Skipped"
        if out is None:
            return "Did not finish"
        if out.get("error"):
            return "Error"
        if a == "qa":
            if not tests:
                return out.get("verdict") or "No tests run"
            res = [str(t.get("result", "")).lower() for t in tests]
            p, fl = res.count("passed"), res.count("failed")
            nr = len(res) - p - fl
            return f"{p} passed, {fl} failed" + (f", {nr} not run" if nr else "")
        return out.get("verdict") or ("Issues found" if counts[a]["Critical"] + counts[a]["High"] else "No blocking issues")

    coverage = []
    for a in ["knowledge"] + AGENTS:
        out = knowledge if a == "knowledge" else outputs.get(a)
        if a != "knowledge" and a not in expected:
            coverage.append(f"{AGENT_TITLE[a]}: skipped (--only {only})")
            continue
        if not out:
            coverage.append(f"{AGENT_TITLE[a]}: did not finish")
            continue
        if out.get("error"):
            coverage.append(f"{AGENT_TITLE[a]}: {out['error']}")
        coverage += [f"{AGENT_TITLE[a]}: not checked — {x}" for x in out.get("not_checked", []) or []]
        coverage += [f"{AGENT_TITLE[a]}: checked — {x}" for x in out.get("checked", []) or []]

    # ------------------------------------------------ report HTML
    template = (Path(__file__).resolve().parent.parent / "report-template.html").read_text()
    out_dir = documents_dir() / "precheck" / slug(repo)
    report_dir = out_dir / label_slug
    report_dir.mkdir(parents=True, exist_ok=True)
    report_path = report_dir / f"{meta['timestamp']}-{slug(branch)}.html"

    def badge(s):
        return f'<span class="sev sev-{s.lower()}">{e(s)}</span>'

    agent_rows = "".join(
        f"<tr><th scope='row'>{AGENT_TITLE[a]}</th><td>{e(agent_verdict(a))}</td>"
        + "".join(f"<td>{counts[a][s]}</td>" for s in SEVERITIES) + "</tr>" for a in AGENTS)

    since_html = ""
    if since:
        blocks = []
        for svc, s in since.items():
            fixed = "".join(f"<li>{e(str(p.get('title', '')))} <small>{e(p.get('file') or '')}</small></li>" for p in s["fixed"])
            blocks.append(f"<p><strong>{e(svc)}</strong> — compared with its run of {e(s['previous'])}: "
                          f"<strong>{len(s['fixed'])}</strong> fixed · <strong>{s['still']}</strong> still open · "
                          f"<strong>{s['new']}</strong> new</p>" + (f"<ul>{fixed}</ul>" if fixed else ""))
        since_html = "<section><h2>Since last run</h2>" + "".join(blocks) + "</section>"

    cards = []
    for f in findings:
        loc = f"{f.get('file')}:{f.get('line')}" if f.get("line") else (f.get("file") or "")
        rows = "".join(f"<dt>{lbl}</dt><dd>{e(str(f[k]))}</dd>" for k, lbl in
                       (("what", "What goes wrong"), ("why", "Why"), ("example", "Example"), ("fix", "Fix")) if f.get(k))
        dev = " ".join(x for x in (loc, str(f.get("dev") or "")) if x)
        if dev:
            rows += f"<dt>For developers</dt><dd><code>{e(dev)}</code></dd>"
        if f.get("also"):
            rows += "<dt>Also reported as</dt><dd>" + "<br>".join(e(str(x)) for x in f["also"]) + "</dd>"
        found_by = "Found by " + ", ".join(AGENT_TITLE[a] for a in f["agents"])
        tags = "".join(f'<span class="tag">{e(str(x))}</span>' for x in
                       (tlabel[f["target"]].split(" — ")[0] if multi else "", found_by, f.get("module", ""),
                        f["status"], f.get("since", ""), f["service"] if len(services) > 1 else "") if x)
        cards.append(f'<article class="finding f-{f["severity"].lower()}"><h3>#{f["n"]} {e(str(f.get("title", "")))}</h3>'
                     f'<p class="meta">{badge(f["severity"])}{tags}</p><dl>{rows}</dl></article>')

    test_rows = "".join(
        f"<tr><td><code>{e(str(t.get('name', '')))}</code></td><td>{e(str(t.get('checks', '')))}</td>"
        f"<td class='r-{e(str(t.get('result', '')).lower().replace(' ', '-'))}'>{e(str(t.get('result', '')))}</td>"
        f"<td>{e('; '.join(str(x) for x in (t.get('diagnosis'), t.get('message')) if x)[:400])}</td></tr>" for t in tests)
    reg = qa.get("regression") or {}
    reg_html = ""
    if reg:
        reg_html = (f"<p>Regression: {'recommended' if reg.get('recommended') else 'not needed'}"
                    f"{' — ' + e(str(reg['reason'])) if reg.get('reason') else ''}"
                    f"{'; result: ' + e(str(reg.get('result'))) if reg.get('ran') else ''}</p>")
    if qa.get("tests_kept"):
        reg_html += "<p>Generated test files kept: " + ", ".join(f"<code>{e(x)}</code>" for x in qa["tests_kept"]) + "</p>"
    impact = "".join(
        f"<li><strong>{lbl}:</strong><ul>{''.join(f'<li>{e(str(x))}</li>' for x in (knowledge.get(k) or [])[:25])}</ul></li>"
        for k, lbl in (("changed_symbols", "Changed"), ("blast_radius", "Affects"), ("graph_gaps", "Graph gaps"))
        if knowledge.get(k))
    next_steps = [f"Fix #{f['n']}: {f.get('title')}" + (f" — {f['fix']}" if f.get("fix") else "")
                  for f in findings if f["severity"] in ("Critical", "High")]
    next_steps += [f"Make test {t.get('name')} pass (likely a code bug)" for t in failing_tests(qa)]

    def target_row(t):
        n = sum(1 for f in findings if f["target"] == t["id"])
        name = f'<a href="{e(t["url"])}">{e(tlabel[t["id"]])}</a>' if t.get("url") else e(tlabel[t["id"]])
        notes = "; ".join(t.get("notes") or [])
        return (f"<tr><td>{name}</td><td><code>{e(str(t.get('base_ref', '')))}..{e(str(t.get('head', ''))[:7])}</code></td>"
                f"<td class='v-{per_target[t['id']].lower().replace(' ', '-')}'><strong>{e(per_target[t['id']])}</strong></td>"
                f"<td>{t.get('files_changed', '')}</td><td>{n}</td><td>{e(notes)}</td></tr>")

    is_targets = meta.get("mode") == "targets"
    what_reviewed = (", ".join(tlabel[t].split(" — ")[0] for t in tids) if is_targets else "uncommitted changes")
    targets_html = ("<section><h2>What was reviewed</h2><table><thead><tr><th scope='col'>Target</th>"
                    "<th scope='col'>Compared</th><th scope='col'>Verdict</th><th scope='col'>Files</th>"
                    "<th scope='col'>Findings</th><th scope='col'>Notes</th></tr></thead><tbody>"
                    + "".join(target_row(t) for t in targets) + "</tbody></table></section>") if is_targets else ""

    body = f"""
<header>
  <p class="eyebrow">Precheck report · advisory · <a href="../index.html">all runs of {e(repo)}</a></p>
  <h1 class="verdict v-{verdict.lower().replace(' ', '-')}">{e(verdict)}</h1>
  <p class="sub"><strong>{e(label)}</strong> · {e(repo)} · {e(branch)} @ {e(meta['head'])} · {e(meta['timestamp'])} ·
  {e(what_reviewed)} · {meta['files_changed']} files changed · knowledge source: {e(str(knowledge.get('source', 'unknown')))}</p>
</header>
{targets_html}
<section><h2>Agents</h2>
<table><thead><tr><th scope="col">Agent</th><th scope="col">Verdict</th>{''.join(f'<th scope="col">{s}</th>' for s in SEVERITIES)}</tr></thead>
<tbody>{agent_rows}</tbody></table></section>
{since_html}
<section><h2>Impact</h2><p>Impact level: <strong>{e(str(knowledge.get('impact_level', 'unknown')))}</strong></p>
{'<p class="warn">' + e(str(knowledge['index_warning'])) + '</p>' if knowledge.get('index_warning') else ''}
<ul>{impact}</ul></section>
<section><h2>Findings ({len(findings)})</h2>{f'<p class="sub">{merged_away} duplicate report(s) of the same bug were merged; each finding lists the agents that found it.</p>' if merged_away else ''}{''.join(cards) or '<p>No findings.</p>'}</section>
<section><h2>Tests</h2>{'<table><thead><tr><th scope="col">Test</th><th scope="col">What it checks</th><th scope="col">Result</th><th scope="col">Notes</th></tr></thead><tbody>' + test_rows + '</tbody></table>' if tests else '<p>No tests were run.' + (' ' + e(str(qa.get('note'))) if qa.get('note') else '') + '</p>'}{reg_html}</section>
<section><h2>Next steps</h2>{'<ol>' + ''.join(f'<li>{e(s)}</li>' for s in next_steps) + '</ol>' if next_steps else '<p>Nothing blocking. Look at the Medium and Low findings when convenient.</p>'}</section>
<section><h2>Coverage</h2><ul>{''.join(f'<li>{e(c)}</li>' for c in coverage) or '<li>Everything in scope was checked.</li>'}</ul></section>
<footer>The verdict is advisory. The developer and code owner make the final decision.</footer>
"""
    report_path.write_text(template.replace("{{TITLE}}", e(f"Precheck — {label} — {verdict}")).replace("{{BODY}}", body))

    # ------------------------------------------------ index HTML
    runs_file = state_dir / "runs.json"
    runs = json.loads(runs_file.read_text()) if runs_file.exists() else []
    runs.append({"timestamp": meta["timestamp"], "branch": branch, "service": label, "verdict": verdict,
                 "reviewed": what_reviewed,
                 "counts": total, "tests": agent_verdict("qa") if tests else "",
                 "report": str(report_path.relative_to(out_dir))})
    runs = [r for r in runs if (out_dir / r["report"]).exists()]  # drop runs whose report was deleted
    runs_file.parent.mkdir(parents=True, exist_ok=True)
    runs_file.write_text(json.dumps(runs, indent=2))

    svc_names = sorted({r["service"] for r in runs})
    index_rows = "".join(
        f"<tr data-service='{e(r['service'])}'><td>{e(r['timestamp'])}</td><td>{e(r['service'])}</td><td>{e(r['branch'])}</td>"
        f"<td class='v-{r['verdict'].lower().replace(' ', '-')}'><strong>{e(r['verdict'])}</strong></td>"
        + "".join(f"<td>{r['counts'].get(s, 0)}</td>" for s in SEVERITIES)
        + f"<td>{e(r.get('tests') or '')}</td><td><a href='{e(r['report'])}'>Open</a></td></tr>"
        for r in reversed(runs))
    options = "".join(f"<option>{e(s)}</option>" for s in svc_names)
    index_body = f"""
<header><p class="eyebrow">Precheck</p><h1>{e(repo)}</h1>
<p class="sub">{len(runs)} run(s), newest first. Each report sits in a folder named after the service it covers.</p></header>
<section><label for="svc">Service </label><select id="svc"><option value="">All</option>{options}</select>
<table><thead><tr><th scope="col">Run</th><th scope="col">Service</th><th scope="col">Branch</th><th scope="col">Verdict</th>
{''.join(f'<th scope="col">{s}</th>' for s in SEVERITIES)}<th scope="col">Tests</th><th scope="col">Report</th></tr></thead>
<tbody>{index_rows}</tbody></table></section>
<script>
document.getElementById('svc').addEventListener('change', function (ev) {{
  document.querySelectorAll('tbody tr').forEach(function (tr) {{
    tr.hidden = ev.target.value !== '' && tr.dataset.service !== ev.target.value;
  }});
}});
</script>
"""
    index_path = out_dir / "index.html"
    index_path.write_text(template.replace("{{TITLE}}", e(f"Precheck — {repo}")).replace("{{BODY}}", index_body))

    # ------------------------------------------------ terminal summary
    found = ", ".join(f"{total[s]} {s}" for s in SEVERITIES if total[s]) or "no findings"
    print(f"Precheck: {verdict} (advisory) · {label} · {what_reviewed} · {found}"
          + (f" ({merged_away} duplicate report(s) merged)" if merged_away else ""))
    if multi:
        for t in tids:
            print(f"  {tlabel[t].split(' — ')[0]}: {per_target[t]}")
    if tests:
        print(f"Tests: {agent_verdict('qa')}")
    for svc, s in since.items():
        print(f"Since last {svc} run ({s['previous']}): {len(s['fixed'])} fixed, {s['still']} still open, {s['new']} new")
    for f in findings:
        if f["severity"] in ("Critical", "High"):
            print(f"  #{f['n']} [{f['severity']}] {f.get('title')}"
                  + (f" ({tlabel[f['target']].split(' — ')[0]})" if multi else ""))
    print(f"Saved:    {report_path}")
    print(f"All runs: {index_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
