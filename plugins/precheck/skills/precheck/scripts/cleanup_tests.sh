#!/usr/bin/env bash
# Delete the test files QA generated in this run, keeping any that existed before it.
#
# Usage: cleanup_tests.sh <run_dir> [--keep]
# Reads root, targets and pre_existing_precheck_tests from <run_dir>/meta.json.
# Only untracked files named Precheck_*, precheck.*, test_precheck_*.py or precheck_*_test.go are removed.
# With --keep nothing is removed from the user's repo; the files are listed so the developer can find them.
#   PR/commit targets live in temporary worktrees that end_run.sh deletes, so with --keep their tests
#   are copied to ~/.precheck/kept-tests/<run>/<target>/ first.
# Writes <run_dir>/tests.done when finished, so a later run knows this clean-up happened.
set -euo pipefail

run_dir="${1%/}"; keep="${2:-}"
meta="$run_dir/meta.json"
[ -f "$meta" ] || { echo "cleanup: no meta.json in $run_dir" >&2; exit 1; }

root=$(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1]))["root"])' "$meta")

before=()   # bash 3.2 (macOS) has no mapfile
while IFS= read -r line; do
  [ -n "$line" ] && before+=("$line")
done < <(python3 -I -c 'import json,sys; [print(p) for p in json.load(open(sys.argv[1])).get("pre_existing_precheck_tests", [])]' "$meta")

is_precheck_test() { case "$(basename "$1")" in Precheck_*|precheck.*|test_precheck_*.py|precheck_*_test.go) return 0;; *) return 1;; esac; }

removed=0; kept=0
# One line per target: <id>\t<root>\t<worktree 0|1>. Runs from before targets existed have just the repo.
while IFS=$'\t' read -r tid troot twt; do
  [ -d "$troot" ] || continue
  while IFS= read -r -d '' f; do
    is_precheck_test "$f" || continue
    if [ "$twt" = 1 ]; then
      if [ "$keep" = "--keep" ]; then
        dest="$HOME/.precheck/kept-tests/$(basename "$run_dir")/$tid/$f"
        mkdir -p "$(dirname "$dest")" && cp -- "$troot/$f" "$dest"
        echo "kept: $dest"; kept=$((kept + 1))
      else
        rm -f -- "$troot/$f"; removed=$((removed + 1))
      fi
      continue
    fi
    skip=0
    for b in "${before[@]+"${before[@]}"}"; do [ "$b" = "$f" ] && skip=1 && break; done
    [ "$skip" = 1 ] && continue
    if [ "$keep" = "--keep" ]; then
      echo "kept: $f"; kept=$((kept + 1))
    else
      rm -f -- "$troot/$f"; removed=$((removed + 1))
    fi
  done < <(git -C "$troot" ls-files --others --exclude-standard -z)

  # Remove compiled leftovers of generated tests (Maven/Gradle build output, Python bytecode).
  if [ "$keep" != "--keep" ] || [ "$twt" = 1 ]; then
    find "$troot" \( -path '*/target/test-classes/*' -o -path '*/build/classes/*' \) -name 'Precheck_*.class' -delete 2>/dev/null || true
    find "$troot" -path '*/target/surefire-reports/*' -name '*Precheck_*' -delete 2>/dev/null || true
    find "$troot" -path '*/__pycache__/*' -name 'test_precheck_*.pyc' -delete 2>/dev/null || true
  fi
done < <(python3 -I -c '
import json, sys
m = json.load(open(sys.argv[1]))
for t in m.get("targets") or [{"id": "local", "root": m["root"], "worktree": False}]:
    print("\t".join([t["id"], t["root"], "1" if t.get("worktree") else "0"]))
' "$meta")

touch "$run_dir/tests.done"
echo "cleanup: removed $removed generated test file(s), kept $kept"
