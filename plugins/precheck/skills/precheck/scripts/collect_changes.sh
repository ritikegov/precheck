#!/usr/bin/env bash
# Collect the change to review in the git repo that contains the current directory:
# by default its uncommitted changes; with --pr / --commit, one or more pull requests and commits.
#
# Usage: collect_changes.sh [--pr LIST] [--commit LIST] [repo_dir]
#   LIST is comma separated: GitHub PR URLs or numbers (--pr), commit ids (--commit).
# Prints the run folder path on the last line ("RUN_DIR=<path>").
# Exit codes: 0 = changes found, 2 = not a git repo, 3 = nothing to review,
#             4 = a PR or commit could not be prepared (reason printed).
#
# Writes into the run folder (~/.precheck/tmp/<repo>-<timestamp>/):
#   diff.patch        the change (uncommitted: git diff HEAD plus new untracked files; PR/commit: see
#                     prepare_targets.py, one block per target)
#   changed-files.txt one line per changed file: <target>\t<status>\t<path relative to the repo root>
#   meta.json         repo, root, branch, head, timestamp, counts, targets, pre-existing Precheck test files
#   targets/, wt/     PR/commit mode only: per-target diff and a temporary checkout (worktree) of each target
#
# Before collecting, it cleans up after any earlier run in this repo that was stopped halfway
# (no run.done marker): its generated tests are removed and its worktrees deleted.
set -euo pipefail

script_dir="$(cd "$(dirname "$0")" && pwd)"
prs=""; commits=""; start_dir="$PWD"
while [ $# -gt 0 ]; do
  case "$1" in
    --pr) prs="${2:-}"; shift 2 || shift;;
    --commit) commits="${2:-}"; shift 2 || shift;;
    *) start_dir="$1"; shift;;
  esac
done
cd "$start_dir"

if ! root=$(git rev-parse --show-toplevel 2>/dev/null); then
  echo "precheck: not inside a git repository ($start_dir)" >&2
  exit 2
fi
cd "$root"

repo=$(basename "$root")
branch=$(git symbolic-ref --short -q HEAD 2>/dev/null || echo "detached")
if head=$(git rev-parse --short HEAD 2>/dev/null); then has_head=1; else head="none"; has_head=0; fi
ts=$(date +%Y-%m-%d-%H%M%S)

# Clean up after earlier runs of this repo that were stopped halfway (no run.done marker). Their
# generated tests would otherwise be taken for the developer's own files and never removed.
for d in "$HOME/.precheck/tmp"/*/; do
  [ -f "$d/meta.json" ] && [ ! -f "$d/run.done" ] || continue
  python3 -I -c 'import json,sys; m=json.load(open(sys.argv[1])); sys.exit(0 if m.get("run_format")==2 and m.get("root")==sys.argv[2] else 1)' \
    "$d/meta.json" "$root" 2>/dev/null || continue
  echo "precheck: cleaning up after an earlier run that did not finish ($(basename "$d"))"
  [ -f "$d/tests.done" ] || bash "$script_dir/cleanup_tests.sh" "$d" | sed 's/^/precheck:   /' || true
  bash "$script_dir/end_run.sh" "$d" | sed 's/^/precheck:   /' || true
done

run_dir="$HOME/.precheck/tmp/${repo}-${ts}-$$"
mkdir -p "$run_dir"
# Working folders older than 7 days are removed once their run has finished (or after 30 days anyway).
find "$HOME/.precheck/tmp" -mindepth 1 -maxdepth 1 -type d -mtime +7 -exec sh -c \
  'for d; do if [ -f "$d/run.done" ] || [ ! -f "$d/meta.json" ] || [ -n "$(find "$d" -maxdepth 0 -mtime +30)" ]; then rm -rf "$d"; fi; done' sh {} + 2>/dev/null || true
git worktree prune 2>/dev/null || true

write_meta() { # files_changed untracked diff_lines mode [pre-existing tests...]
  python3 -I - "$run_dir/meta.json" "$repo" "$root" "$branch" "$head" "$ts" "$@" <<'PY'
import json, sys, os
out, repo, root, branch, head, ts, files, untracked, lines, mode, *pre = sys.argv[1:]
targets_file = os.path.join(os.path.dirname(out), "targets.json")
if mode == "targets":
    targets = json.load(open(targets_file))
    branch = "+".join(t["id"] for t in targets) if len(targets) <= 3 else \
        "+".join(t["id"] for t in targets[:3]) + f"+{len(targets) - 3}-more"
    head = targets[0]["head"][:7] if len(targets) == 1 else "multiple"
else:
    targets = [{"id": "local", "kind": "local", "label": "uncommitted changes", "root": root,
                "worktree": False, "files_changed": int(files)}]
json.dump({
    "run_format": 2, "mode": mode,
    "repo": repo, "root": root, "branch": branch, "head": head, "timestamp": ts,
    "files_changed": int(files), "untracked_files": int(untracked), "diff_lines": int(lines),
    "targets": targets, "pre_existing_precheck_tests": sorted(set(pre)),
}, open(out, "w"), indent=2)
PY
}

# ---- Pull requests and commits: each one is checked out into its own temporary worktree.
if [ -n "$prs$commits" ]; then
  set +e
  python3 -I "$script_dir/prepare_targets.py" "$root" "$run_dir" ${prs:+--pr "$prs"} ${commits:+--commit "$commits"}
  rc=$?
  set -e
  if [ "$rc" != 0 ]; then rm -rf "$run_dir"; exit 4; fi
  files_changed=$(wc -l < "$run_dir/changed-files.txt" | tr -d ' ')
  diff_lines=$(wc -l < "$run_dir/diff.patch" | tr -d ' ')
  write_meta "$files_changed" 0 "$diff_lines" targets
  if [ "$files_changed" = 0 ]; then
    echo "precheck: the given PRs/commits change no files"
    bash "$script_dir/end_run.sh" "$run_dir" >/dev/null || true
    rm -rf "$run_dir"
    exit 3
  fi
  echo "precheck: $repo: $files_changed files changed across $(python3 -I -c 'import json,sys; print(len(json.load(open(sys.argv[1]))["targets"]))' "$run_dir/meta.json") target(s), $diff_lines diff lines"
  if [ "$files_changed" -gt 20 ]; then
    echo "precheck: WARNING more than 20 files changed; the review will be slower and shallower. Consider fewer PRs/commits per run."
  fi
  echo "RUN_DIR=$run_dir"
  exit 0
fi

# Leftover or user-kept generated tests are never part of the change under review.
is_precheck_test() { case "$(basename "$1")" in Precheck_*|precheck.*|test_precheck_*.py|precheck_*_test.go) return 0;; *) return 1;; esac; }
# Output of code-graph tools is never part of the change, even when a repo forgets to ignore it.
is_tool_output() { case "$1" in graphify-out/*|*/graphify-out/*|.precheck/*|.codebase-memory/*) return 0;; *) return 1;; esac; }
# Lock files are listed as changed but their (huge, generated) content is not put in the patch.
is_lockfile() {
  case "$(basename "$1")" in
    package-lock.json|yarn.lock|pnpm-lock.yaml|npm-shrinkwrap.json|Gemfile.lock|pubspec.lock|go.sum|poetry.lock|Cargo.lock|composer.lock) return 0;;
    *) return 1;;
  esac
}
EXCLUDES=(':(exclude,glob)**/graphify-out/**' ':(exclude,glob)graphify-out/**' ':(exclude,glob)**/Precheck_*' ':(exclude,glob)**/precheck.*' ':(exclude,glob)**/test_precheck_*.py' ':(exclude,glob)**/precheck_*_test.go'
  ':(exclude,glob)**/package-lock.json' ':(exclude,glob)**/yarn.lock' ':(exclude,glob)**/pnpm-lock.yaml' ':(exclude,glob)**/npm-shrinkwrap.json'
  ':(exclude,glob)**/Gemfile.lock' ':(exclude,glob)**/pubspec.lock' ':(exclude,glob)**/go.sum' ':(exclude,glob)**/poetry.lock'
  ':(exclude,glob)**/Cargo.lock' ':(exclude,glob)**/composer.lock')

: > "$run_dir/diff.patch"
: > "$run_dir/changed-files.txt"

add_changed() { # status path
  is_precheck_test "$2" && return 0
  is_tool_output "$2" && return 0
  printf 'local\t%s\t%s\n' "$1" "$2" >> "$run_dir/changed-files.txt"
  if is_lockfile "$2"; then
    printf '\n# precheck: lock file %s changed (content not inlined)\n' "$2" >> "$run_dir/lockfiles.note"
  fi
}

# Tracked changes (staged + unstaged) against HEAD; before the first commit, staged and unstaged.
if [ "$has_head" = 1 ]; then
  git diff HEAD --no-color --no-ext-diff -M -- . "${EXCLUDES[@]}" >> "$run_dir/diff.patch" || true
  while IFS=$'\t' read -r st p1 p2; do add_changed "$st" "${p2:-$p1}"; done < <(git diff HEAD --name-status -M)
else
  git diff --cached --no-color --no-ext-diff -- . "${EXCLUDES[@]}" >> "$run_dir/diff.patch" || true
  git diff --no-color --no-ext-diff -- . "${EXCLUDES[@]}" >> "$run_dir/diff.patch" || true
  while IFS=$'\t' read -r st p1 p2; do add_changed "$st" "${p2:-$p1}"; done < <(git diff --cached --name-status; git diff --name-status)
fi

# New untracked files (respecting .gitignore). Text files up to 200 KB are added to the patch.
untracked_count=0
pre_existing_tests=()
while IFS= read -r -d '' f; do
  if is_precheck_test "$f"; then pre_existing_tests+=("$f"); continue; fi
  is_tool_output "$f" && continue
  untracked_count=$((untracked_count + 1))
  add_changed A "$f"
  is_lockfile "$f" && continue
  size=$(wc -c < "$f" 2>/dev/null || echo 0)
  if [ "$size" -le 204800 ] && grep -Iq . "$f" 2>/dev/null; then
    git diff --no-index --no-color -- /dev/null "$f" >> "$run_dir/diff.patch" || true
  else
    printf '\n# precheck: new file %s not inlined (binary or larger than 200 KB)\n' "$f" >> "$run_dir/diff.patch"
  fi
done < <(git ls-files --others --exclude-standard -z)
[ -f "$run_dir/lockfiles.note" ] && cat "$run_dir/lockfiles.note" >> "$run_dir/diff.patch" && rm -f "$run_dir/lockfiles.note"

# Precheck test files that exist from an earlier kept run must survive cleanup.
while IFS= read -r -d '' f; do
  is_precheck_test "$f" && pre_existing_tests+=("$f")
done < <(git ls-files -z)

sort -u -o "$run_dir/changed-files.txt" "$run_dir/changed-files.txt"
files_changed=$(wc -l < "$run_dir/changed-files.txt" | tr -d ' ')
diff_lines=$(wc -l < "$run_dir/diff.patch" | tr -d ' ')

write_meta "$files_changed" "$untracked_count" "$diff_lines" local "${pre_existing_tests[@]+"${pre_existing_tests[@]}"}"

if [ "$files_changed" = 0 ]; then
  echo "precheck: no uncommitted changes in $repo ($branch)"
  touch "$run_dir/run.done"
  rm -rf "$run_dir"
  exit 3
fi

echo "precheck: $repo ($branch @ $head): $files_changed files changed, $untracked_count new, $diff_lines diff lines"
if [ "$files_changed" -gt 20 ]; then
  echo "precheck: WARNING more than 20 files changed; the review will be slower and shallower. Consider reviewing per module."
fi
echo "RUN_DIR=$run_dir"
