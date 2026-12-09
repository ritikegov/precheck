#!/usr/bin/env bash
# Finish a Precheck run: delete the temporary worktrees of its PR/commit targets and mark it done.
#
# Usage: end_run.sh <run_dir>
# Writes <run_dir>/run.done. A run without it is treated as stopped halfway, and the next run in the
# same repo cleans up after it (see collect_changes.sh). Safe to run more than once.
set -euo pipefail

run_dir="${1%/}"
meta="$run_dir/meta.json"
[ -f "$meta" ] || { echo "end_run: no meta.json in $run_dir" >&2; exit 1; }

root=$(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1]))["root"])' "$meta")
removed=0
while IFS= read -r wt; do
  [ -n "$wt" ] || continue
  case "$wt" in "$run_dir"/wt/*) ;; *) continue;; esac   # only ever delete this run's own checkouts
  if [ -d "$wt" ]; then
    git -C "$root" worktree remove --force "$wt" 2>/dev/null || rm -rf -- "$wt"
    removed=$((removed + 1))
  fi
done < <(python3 -I -c '
import json, sys
for t in json.load(open(sys.argv[1])).get("targets") or []:
    if t.get("worktree") and t.get("root"):
        print(t["root"])
' "$meta")
[ -d "$root" ] && git -C "$root" worktree prune 2>/dev/null || true

touch "$run_dir/run.done"
echo "end_run: removed $removed temporary checkout(s)"
