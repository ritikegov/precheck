#!/usr/bin/env python3
"""Build the Precheck HTML report from one run's agent outputs.

Usage: render_report.py <run_dir> [--only architect|qa|security]

Reads from <run_dir>:
  meta.json, changed-files.txt   written by collect_changes.sh
  knowledge.json                 Knowledge Agent summary            (required)
  architect.json, qa.json, security.json                            (optional with --only)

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


def same_finding(a: dict, b: dict) -> bool:
    if a.get("agent") != b.get("agent") or (a.get("file") or "") != (b.get("file") or ""):
        return False
    wa, wb = words(a.get("title")), words(b.get("title"))
    return bool(wa and wb) and len(wa & wb) / len(wa | wb) >= 0.4


def failing_tests(qa: dict) -> list:
    return [t for t in (qa or {}).get("tests", []) if str(t.get("result", "")).lower() == "failed"
            and "test issue" not in str(t.get("diagnosis", "")).lower()]


def overall_verdict(findings: list, qa: dict, architect: dict) -> str:
    sev = {f["severity"] for f in findings}
    if "Critical" in sev or failing_tests(qa):
        return "Not ready"
    arch = str((architect or {}).get("verdict", "Approve")).strip().lower()
    base = {"approve": "Ready", "approve with comments": "Ready with comments",
            "changes required": "Not ready"}.get(arch, "Ready")
    return "Ready with comments" if ("High" in sev and base == "Ready") else base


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
    knowledge = load(run_dir, "knowledge.json") or {}
    outputs = {a: load(run_dir, f"{a}.json") for a in AGENTS}
    qa = outputs.get("qa") or {}

    # Services touched by this run.
    changed = [line.rstrip("\n").split("\t")[-1] for line in (run_dir / "changed-files.txt").read_text().splitlines() if line.strip()]
    services = sorted({module_of(root, p, repo) for p in changed}) or [ROOT_SERVICE]
    label = "+".join(services) if len(services) <= 3 else f"{'+'.join(services[:3])}+{len(services) - 3}-more"
    label_slug = slug(label)

    # Findings, with the service each belongs to.
    findings = []
    for agent, out in outputs.items():
        for f in (out or {}).get("findings", []) or []:
            f = dict(f)
            f["agent"] = agent
            f["severity"] = norm_sev(f.get("severity"))
            f["status"] = f.get("status") or "code-only"
            f["service"] = module_of(root, f["file"], repo) if f.get("file") else label
            if f["service"] not in services:
                f["service"] = label
            findings.append(f)
    findings.sort(key=lambda f: (SEVERITIES.index(f["severity"]), f["agent"], f.get("file") or ""))
    for i, f in enumerate(findings, 1):
        f["n"] = i
    verdict = overall_verdict(findings, qa, outputs.get("architect"))

    # Compare each service with its own previous run on this branch.
    state_dir = Path.home() / ".precheck" / "state" / slug(repo)
    since = {}
    for svc in sorted({f["service"] for f in findings} | set(services)):
        last_file = state_dir / slug(svc) / f"last-findings-{slug(branch)}.json"
        mine = [f for f in findings if f["service"] == svc]
        prev_all = json.loads(last_file.read_text()).get("findings", []) if last_file.exists() else []
        # Only agents that ran this time can confirm a finding fixed; keep the others' findings as they were.
        prev = [p for p in prev_all if p.get("agent") in expected]
        kept = [p for p in prev_all if p.get("agent") not in expected]
        if last_file.exists():
            still = [f for f in mine if any(same_finding(f, p) for p in prev)]
            for f in mine:
                f["since"] = "still open" if f in still else "new"
            fixed = [p for p in prev if not any(same_finding(p, f) for f in mine)]
            since[svc] = {"previous": json.loads(last_file.read_text()).get("timestamp", "?"), "fixed": fixed,
                          "still": len(still), "new": len(mine) - len(still)}
        last_file.parent.mkdir(parents=True, exist_ok=True)
        last_file.write_text(json.dumps({"timestamp": meta["timestamp"], "findings": kept + [
            {k: f.get(k) for k in ("agent", "severity", "module", "title", "file", "line")} for f in mine]}, indent=2))

    counts = {a: {s: 0 for s in SEVERITIES} for a in AGENTS}
    for f in findings:
        counts[f["agent"]][f["severity"]] += 1
    total = {s: sum(counts[a][s] for a in AGENTS) for s in SEVERITIES}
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
        tags = "".join(f'<span class="tag">{e(str(x))}</span>' for x in
                       (AGENT_TITLE[f["agent"]], f.get("module", ""), f["status"], f.get("since", ""),
                        f["service"] if len(services) > 1 else "") if x)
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

    body = f"""
<header>
  <p class="eyebrow">Precheck report · advisory · <a href="../index.html">all runs of {e(repo)}</a></p>
  <h1 class="verdict v-{verdict.lower().replace(' ', '-')}">{e(verdict)}</h1>
  <p class="sub"><strong>{e(label)}</strong> · {e(repo)} · {e(branch)} @ {e(meta['head'])} · {e(meta['timestamp'])} ·
  {meta['files_changed']} files changed · knowledge source: {e(str(knowledge.get('source', 'unknown')))}</p>
</header>
<section><h2>Agents</h2>
<table><thead><tr><th scope="col">Agent</th><th scope="col">Verdict</th>{''.join(f'<th scope="col">{s}</th>' for s in SEVERITIES)}</tr></thead>
<tbody>{agent_rows}</tbody></table></section>
{since_html}
<section><h2>Impact</h2><p>Impact level: <strong>{e(str(knowledge.get('impact_level', 'unknown')))}</strong></p>
{'<p class="warn">' + e(str(knowledge['index_warning'])) + '</p>' if knowledge.get('index_warning') else ''}
<ul>{impact}</ul></section>
<section><h2>Findings ({len(findings)})</h2>{''.join(cards) or '<p>No findings.</p>'}</section>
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
    print(f"Precheck: {verdict} (advisory) · {label} · {found}")
    if tests:
        print(f"Tests: {agent_verdict('qa')}")
    for svc, s in since.items():
        print(f"Since last {svc} run ({s['previous']}): {len(s['fixed'])} fixed, {s['still']} still open, {s['new']} new")
    for f in findings:
        if f["severity"] in ("Critical", "High"):
            print(f"  #{f['n']} [{f['severity']}] {f.get('title')}")
    print(f"Saved:    {report_path}")
    print(f"All runs: {index_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
