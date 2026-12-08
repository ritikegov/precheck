#!/usr/bin/env bash
# Delete the test files QA generated in this run, keeping any that existed before it.
#
# Usage: cleanup_tests.sh <run_dir> [--keep]
# Reads root and pre_existing_precheck_tests from <run_dir>/meta.json.
# Only untracked files named Precheck_*, precheck.*, test_precheck_*.py or precheck_*_test.go are removed.
# With --keep nothing is removed; the files are listed so the developer can find them.
set -euo pipefail

run_dir="$1"; keep="${2:-}"
meta="$run_dir/meta.json"
[ -f "$meta" ] || { echo "cleanup: no meta.json in $run_dir" >&2; exit 1; }

root=$(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1]))["root"])' "$meta")
cd "$root"

before=()   # bash 3.2 (macOS) has no mapfile
while IFS= read -r line; do
  [ -n "$line" ] && before+=("$line")
done < <(python3 -I -c 'import json,sys; [print(p) for p in json.load(open(sys.argv[1]))["pre_existing_precheck_tests"]]' "$meta")

removed=0; kept=0
while IFS= read -r -d '' f; do
  case "$(basename "$f")" in Precheck_*|precheck.*|test_precheck_*.py|precheck_*_test.go) ;; *) continue;; esac
  skip=0
  for b in "${before[@]+"${before[@]}"}"; do [ "$b" = "$f" ] && skip=1 && break; done
  [ "$skip" = 1 ] && continue
  if [ "$keep" = "--keep" ]; then
    echo "kept: $f"; kept=$((kept + 1))
  else
    rm -f -- "$f"; removed=$((removed + 1))
  fi
done < <(git ls-files --others --exclude-standard -z)

# Remove compiled leftovers of generated Java tests (Maven/Gradle build output).
if [ "$keep" != "--keep" ]; then
  find "$root" \( -path '*/target/test-classes/*' -o -path '*/build/classes/*' \) -name 'Precheck_*.class' -delete 2>/dev/null || true
  find "$root" -path '*/target/surefire-reports/*' -name '*Precheck_*' -delete 2>/dev/null || true
  find "$root" -path '*/__pycache__/*' -name 'test_precheck_*.pyc' -delete 2>/dev/null || true
fi

echo "cleanup: removed $removed generated test file(s), kept $kept"
