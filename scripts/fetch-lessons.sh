#!/usr/bin/env bash
# Appends the lessons the Prompt2App team adopted (自我优化 on the admin page, prompt2app src/learn.js) to a CLAUDE.md:
# rules written after real users ran into a problem with earlier apps. Never fails the run: without the Worker, a
# signature or any lesson, the file is left as it is.
#
# Usage:  scripts/fetch-lessons.sh <CLAUDE.md> [app|nocode]
# Env:    ORIGIN (Worker origin) or CALLBACK_URL (the origin is taken from it); CALLBACK_SECRET (HMAC key)
# Signed like fetch-images.sh: HMAC-SHA256 over "<unix time>.<nonce>.GET /api/factory/lessons", one-time nonce.
set -uo pipefail

dest="${1:?usage: fetch-lessons.sh <CLAUDE.md> [app|nocode]}"
kind="${2:-app}"
origin="${ORIGIN:-}"
[ -n "$origin" ] || origin="${CALLBACK_URL%%/api/callback/*}"
if [ -z "$origin" ] || [ -z "${CALLBACK_SECRET:-}" ] || [ ! -f "$dest" ]; then
  echo "lessons: skipped (no Worker origin, secret or $dest)"
  exit 0
fi
path="/api/factory/lessons"
tmp="$(mktemp)"
for attempt in 1 2 3; do
  ts=$(date +%s)
  nonce=$(openssl rand -hex 16)
  sig=$(printf '%s.%s.GET %s' "$ts" "$nonce" "$path" | openssl dgst -sha256 -hmac "$CALLBACK_SECRET" | awk '{print $NF}')
  echo "::add-mask::$sig"
  if curl -sS --fail --max-time 20 -o "$tmp" "${origin}${path}?for=${kind}" \
      -H "X-P2A-Timestamp: $ts" -H "X-P2A-Nonce: $nonce" -H "X-P2A-Signature: sha256=$sig" 2>/dev/null; then
    if [ -s "$tmp" ]; then
      cat "$tmp" >> "$dest"
      echo "lessons: added $(grep -c '^- \[' "$tmp") adopted lessons to $dest"
    else
      echo "lessons: none adopted yet"
    fi
    rm -f "$tmp"
    exit 0
  fi
  sleep 3
done
rm -f "$tmp"
echo "::warning::lessons could not be fetched, continuing without them"
exit 0
