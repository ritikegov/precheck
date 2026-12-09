#!/usr/bin/env python3
"""Prepare pull requests and commits for one Precheck run.

Usage: prepare_targets.py <repo_root> <run_dir> [--pr LIST] [--commit LIST]
  LIST is comma separated. A PR is a GitHub URL (https://github.com/<owner>/<repo>/pull/<n>) or a
  number (#123 / 123) of this repo's GitHub remote. A commit is any commit id git can resolve.

For every target it:
  - checks the code out into its own temporary worktree, <run_dir>/wt/<id> (detached, hooks off),
    so the user's working folder is never touched and agents read and test the target's own code;
  - writes <run_dir>/targets/<id>/diff.patch and changed-files.txt
    (PR: merge-base(base, head)..head; commit: first parent..commit; root commit: empty tree..commit);
Then it writes the combined <run_dir>/diff.patch, <run_dir>/changed-files.txt
("<target>\\t<status>\\t<path>") and <run_dir>/targets.json.

Exit codes: 0 ok, 4 a target could not be prepared (reason on stderr; nothing is left behind).

Pull request hosts are pluggable: add a resolver to PR_HOSTS (see resolve_github). Only GitHub for now.
"""
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
EXCLUDES = [":(exclude,glob)**/graphify-out/**", ":(exclude,glob)graphify-out/**",
            ":(exclude,glob)**/Precheck_*", ":(exclude,glob)**/precheck.*",
            ":(exclude,glob)**/test_precheck_*.py", ":(exclude,glob)**/precheck_*_test.go"]
LOCKFILES = ("package-lock.json", "yarn.lock", "pnpm-lock.yaml", "npm-shrinkwrap.json", "Gemfile.lock",
             "pubspec.lock", "go.sum", "poetry.lock", "Cargo.lock", "composer.lock")
EXCLUDES += [f":(exclude,glob)**/{n}" for n in LOCKFILES]
# Folders of installed dependencies that a fresh checkout lacks; linked from the user's repo so QA can run tests.
DEP_DIRS = ("node_modules", ".venv", "venv")


class TargetError(Exception):
    pass


def git(root, *args, check=True, timeout=300):
    r = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=timeout)
    if check and r.returncode != 0:
        raise TargetError(f"git {' '.join(args[:3])} failed: {(r.stderr or r.stdout).strip()[:300]}")
    return r


def is_tool_output(p: str) -> bool:
    return p.startswith(("graphify-out/", ".precheck/", ".codebase-memory/")) or "/graphify-out/" in p


def is_precheck_test(p: str) -> bool:
    b = os.path.basename(p)
    return (b.startswith(("Precheck_", "precheck.")) or (b.startswith("test_precheck_") and b.endswith(".py"))
            or (b.startswith("precheck_") and b.endswith("_test.go")))


# ---------------------------------------------------------------- pull request hosts
def github_remotes(root):
    """[(remote, 'owner/repo')] for every remote that points at github.com."""
    out = []
    for line in git(root, "remote", "-v").stdout.splitlines():
        parts = line.split()
        if len(parts) < 2 or parts[0] in {r for r, _ in out}:
            continue
        m = re.search(r"github\.com[:/]+([^/]+)/([^/\s]+?)(?:\.git)?/?$", parts[1], re.I)
        if m:
            out.append((parts[0], f"{m.group(1)}/{m.group(2)}"))
    return out


def github_pr_meta(slug_, number):
    """Base branch, head sha and title of a PR: gh if installed and logged in, else the public API."""
    try:
        r = subprocess.run(["gh", "pr", "view", str(number), "--repo", slug_, "--json",
                            "baseRefName,headRefOid,title,state"], capture_output=True, text=True, timeout=30)
        if r.returncode == 0:
            d = json.loads(r.stdout)
            return {"base": d["baseRefName"], "head": d["headRefOid"], "title": d.get("title", ""),
                    "state": d.get("state", "")}
    except (OSError, subprocess.SubprocessError, ValueError, KeyError):
        pass
    try:
        req = urllib.request.Request(f"https://api.github.com/repos/{slug_}/pulls/{number}",
                                     headers={"Accept": "application/vnd.github+json", "User-Agent": "precheck"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            d = json.loads(resp.read().decode())
            return {"base": d["base"]["ref"], "head": d["head"]["sha"], "title": d.get("title", ""),
                    "state": d.get("state", "")}
    except (OSError, urllib.error.URLError, ValueError, KeyError):
        return None


def fetch_sha(root, remote, ref):
    git(root, "fetch", "--no-tags", "--quiet", remote, ref, timeout=600)
    return git(root, "rev-parse", "FETCH_HEAD").stdout.strip()


def resolve_github(root, spec):
    """Return a target dict for a GitHub PR spec, or None if the spec is not a GitHub PR."""
    m = re.match(r"^https?://(?:www\.)?github\.com/([^/]+)/([^/]+?)(?:\.git)?/pull/(\d+)(?:[/?#].*)?$", spec, re.I)
    n = re.match(r"^#?(\d+)$", spec)
    if not m and not n:
        return None
    remotes = github_remotes(root)
    if m:
        want, number = f"{m.group(1)}/{m.group(2)}", int(m.group(3))
        match = [(r, s) for r, s in remotes if s.lower() == want.lower()]
        if not match:
            have = ", ".join(s for _, s in remotes) or "no GitHub remote"
            raise TargetError(f"PR {spec} belongs to {want}, but this repo's remotes point at {have}. "
                              f"Run precheck inside a clone of {want} (or add it as a remote).")
        remote, slug_ = match[0]
    else:
        number = int(n.group(1))
        if not remotes:
            raise TargetError(f"PR #{number}: this repo has no GitHub remote; give the full PR URL.")
        remote, slug_ = next(((r, s) for r, s in remotes if r == "origin"), remotes[0])

    info = github_pr_meta(slug_, number)
    try:
        head = fetch_sha(root, remote, f"refs/pull/{number}/head")
    except TargetError as err:
        raise TargetError(f"PR #{number} of {slug_}: could not fetch it from remote '{remote}' ({err})")
    notes = []
    if info:
        base_name = info["base"]
    else:
        sym = git(root, "ls-remote", "--symref", remote, "HEAD", check=False, timeout=120).stdout
        mm = re.search(r"ref: refs/heads/(\S+)\s+HEAD", sym)
        base_name = mm.group(1) if mm else "main"
        notes.append(f"could not read the PR's base branch (install and log in to gh for private repos); "
                     f"compared with the default branch '{base_name}'")
    try:
        base = fetch_sha(root, remote, f"refs/heads/{base_name}")
    except TargetError as err:
        raise TargetError(f"PR #{number}: could not fetch base branch '{base_name}' ({err})")
    mb = git(root, "merge-base", base, head, check=False).stdout.strip()
    if not mb:
        raise TargetError(f"PR #{number}: no common history between '{base_name}' and the PR head.")
    if info and info.get("state", "").lower() not in ("", "open"):
        notes.append(f"PR state is {info['state'].lower()}")
    return {"id": f"pr-{number}", "kind": "pr", "url": f"https://github.com/{slug_}/pull/{number}",
            "label": f"PR #{number}" + (f" — {info['title']}" if info and info.get("title") else ""),
            "base_ref": base_name, "base": mb, "head": head, "notes": notes}


PR_HOSTS = [resolve_github]  # add resolvers for other hosts here


def resolve_pr(root, spec):
    for resolver in PR_HOSTS:
        t = resolver(root, spec)
        if t:
            return t
    raise TargetError(f"'{spec}' is not a supported pull request. Only GitHub PRs are supported for now "
                      f"(https://github.com/<owner>/<repo>/pull/<number>, or #<number>).")


def resolve_commit(root, spec):
    sha = git(root, "rev-parse", "-q", "--verify", f"{spec}^{{commit}}", check=False).stdout.strip()
    if not sha and re.match(r"^[0-9a-fA-F]{7,40}$", spec):  # not in the local clone yet: try the remotes
        for remote in git(root, "remote").stdout.split():
            if git(root, "fetch", "--no-tags", "--quiet", remote, spec, check=False, timeout=600).returncode == 0:
                sha = git(root, "rev-parse", "-q", "--verify", f"{spec}^{{commit}}", check=False).stdout.strip()
            if sha:
                break
    if not sha:
        raise TargetError(f"commit {spec} was not found in this repo or its remotes.")
    parents = git(root, "rev-list", "--parents", "-n", "1", sha).stdout.split()[1:]
    notes = []
    if len(parents) > 1:
        notes.append("merge commit: compared with its first parent")
    subject = git(root, "log", "-1", "--format=%s", sha).stdout.strip()
    return {"id": f"commit-{sha[:7]}", "kind": "commit", "url": "",
            "label": f"commit {sha[:7]}" + (f" — {subject[:80]}" if subject else ""),
            "base_ref": parents[0][:7] if parents else "(first commit)",
            "base": parents[0] if parents else EMPTY_TREE, "head": sha, "notes": notes}


# ---------------------------------------------------------------- checkout and diff
def link_dependencies(root: Path, wt: Path, head: str):
    """Link installed dependency folders (node_modules, .venv) from the user's repo into the worktree."""
    tracked = git(root, "ls-tree", "-r", "--name-only", head).stdout.splitlines()
    folders = {"."} | {os.path.dirname(p) or "." for p in tracked
                       if os.path.basename(p) in ("package.json", "pyproject.toml", "setup.py", "requirements.txt")}
    for folder in folders:
        for d in DEP_DIRS:
            src, dst = root / folder / d, wt / folder / d
            if src.is_dir() and not dst.exists() and dst.parent.is_dir():
                try:
                    dst.symlink_to(src, target_is_directory=True)
                except OSError:
                    pass


def remove_worktree(root, path):
    git(root, "worktree", "remove", "--force", str(path), check=False)
    git(root, "worktree", "prune", check=False)


def prepare(root: Path, run_dir: Path, t: dict):
    tdir = run_dir / "targets" / t["id"]
    tdir.mkdir(parents=True, exist_ok=True)
    wt = run_dir / "wt" / t["id"]
    git(root, "-c", "core.hooksPath=/dev/null", "worktree", "add", "--detach", "--quiet", str(wt), t["head"],
        timeout=900)
    t["root"] = str(wt)
    t["worktree"] = True
    link_dependencies(root, wt, t["head"])

    diff = git(root, "diff", "--no-color", "--no-ext-diff", "-M", t["base"], t["head"], "--", ".", *EXCLUDES).stdout
    changed, locks = [], []
    for line in git(root, "diff", "--name-status", "-M", t["base"], t["head"]).stdout.splitlines():
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        path = parts[-1]
        if is_precheck_test(path) or is_tool_output(path):
            continue
        changed.append((parts[0], path))
        if os.path.basename(path) in LOCKFILES:
            locks.append(path)
    diff += "".join(f"\n# precheck: lock file {p} changed (content not inlined)\n" for p in locks)
    (tdir / "diff.patch").write_text(diff)
    (tdir / "changed-files.txt").write_text("".join(f"{s}\t{p}\n" for s, p in changed))
    t["files_changed"] = len(changed)
    t["diff_lines"] = diff.count("\n")
    return diff, changed


def main() -> int:
    if len(sys.argv) < 3:
        print(__doc__)
        return 1
    root, run_dir = Path(sys.argv[1]).resolve(), Path(sys.argv[2])
    args = sys.argv[3:]
    specs = []
    for flag, kind in (("--pr", "pr"), ("--commit", "commit")):
        for i, a in enumerate(args):
            if a == flag and i + 1 < len(args):
                specs += [(kind, s.strip()) for s in args[i + 1].split(",") if s.strip()]
    if not specs:
        print("prepare_targets: give --pr and/or --commit", file=sys.stderr)
        return 1

    targets, created = [], []
    try:
        for kind, spec in specs:
            t = resolve_pr(root, spec) if kind == "pr" else resolve_commit(root, spec)
            if any(x["id"] == t["id"] for x in targets):
                continue
            t["spec"] = spec
            targets.append(t)
        combined, all_changed = [], []
        for t in targets:
            created.append(run_dir / "wt" / t["id"])
            diff, changed = prepare(root, run_dir, t)
            combined.append(f"# ===== precheck target {t['id']}: {t['label']} | "
                            f"compared {t['base_ref']}..{t['head'][:7]} | code at {t['root']} =====\n{diff}")
            all_changed += [f"{t['id']}\t{s}\t{p}" for s, p in changed]
    except (TargetError, subprocess.SubprocessError, OSError) as err:
        for path in created:
            remove_worktree(root, path)
        print(f"precheck: {err}", file=sys.stderr)
        return 4

    (run_dir / "diff.patch").write_text("\n".join(combined))
    (run_dir / "changed-files.txt").write_text("".join(f"{x}\n" for x in sorted(set(all_changed))))
    (run_dir / "targets.json").write_text(json.dumps(targets, indent=2))
    for t in targets:
        print(f"precheck: {t['id']}: {t['label']} — {t['files_changed']} files changed "
              f"({t['base_ref']}..{t['head'][:7]})" + "".join(f"; note: {n}" for n in t["notes"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
