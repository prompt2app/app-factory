#!/usr/bin/env bash
# Runs every verification gate from agent/CLAUDE.md on a generated project.
#
# Usage:  scripts/verify-app.sh <project-dir> <log-file>
# Exit 0 only when all gates pass. On failure the log holds the failing gate and its output,
# which the workflow feeds back to Claude Code for one repair attempt.
set -uo pipefail

dir="${1:?project dir}"
log="${2:?log file}"
: > "$log"
cd "$dir" || { echo "no such directory: $dir" > "$log"; exit 1; }

# Deliverables that the website and the publish step rely on.
for f in app.json README.md LICENSE src-tauri/tauri.conf.json src-tauri/src/lib.rs; do
  if [ ! -f "$f" ]; then
    echo "MISSING deliverable: $f" >> "$log"
    exit 1
  fi
done

gates=(
  "pnpm install --no-frozen-lockfile"
  "pnpm build"
  "cd src-tauri && cargo build"
  "cd src-tauri && cargo test"
  "cd src-tauri && cargo clippy -- -D warnings"
)
for gate in "${gates[@]}"; do
  out=$(bash -c "$gate" 2>&1)
  status=$?
  if [ $status -ne 0 ]; then
    {
      echo "GATE FAILED: $gate (exit $status)"
      echo "$out" | tail -c 12000
    } > "$log"
    exit 1
  fi
done
echo "ALL GATES PASSED" >> "$log"
exit 0
