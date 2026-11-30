#!/usr/bin/env bash
# Downloads the source zip (<slug>-<version>-source.zip) of one job.
#
# Usage:  scripts/fetch-source.sh <job_id> <out.zip>
# Env:    GITHUB_REPOSITORY, GH_TOKEN   for the release download (gh CLI)
#         ORIGIN                        Worker origin (e.g. https://prompt2app.dev); when empty it is taken
#                                       from CALLBACK_URL, like scripts/fetch-images.sh does
#         CALLBACK_SECRET               HMAC key shared with the Worker
#
# 1. Release job-<job_id> (the normal place once a job is published).
# 2. Fallback: GET /api/factory/jobs/<job_id>/source on the Worker. A dev-session round keeps its files on the
#    Worker until the session's publish job has put them into the release, so a rebuild or a normal revise
#    started in between still finds the source there. The request is signed with HMAC-SHA256 over
#    "<unix time>.<nonce>.GET <path>" (same scheme and replay protection as callbacks and fetch-images.sh).
set -uo pipefail

id="${1:?usage: fetch-source.sh <job_id> <out.zip>}"
out="${2:?usage: fetch-source.sh <job_id> <out.zip>}"
printf '%s' "$id" | grep -Eq '^[0-9a-f-]{36}$' || { echo "::error::bad job id"; exit 1; }

is_zip() { [ -s "$1" ] && [ "$(head -c 2 "$1")" = "PK" ]; }

rm -f "$out"
if [ -n "${GITHUB_REPOSITORY:-}" ] && command -v gh >/dev/null 2>&1; then
  if gh release download "job-$id" --repo "$GITHUB_REPOSITORY" --pattern '*-source.zip' --output "$out" 2>/dev/null && is_zip "$out"; then
    echo "source of $id: from release job-$id"
    exit 0
  fi
  rm -f "$out"
fi

origin="${ORIGIN:-}"
if [ -z "$origin" ] && [ -n "${CALLBACK_URL:-}" ]; then origin="${CALLBACK_URL%%/api/callback/*}"; fi
if [ -z "$origin" ] || [ -z "${CALLBACK_SECRET:-}" ]; then
  echo "::error::source of $id is not in the release, and ORIGIN/CALLBACK_URL or CALLBACK_SECRET is missing for the Worker fallback"
  exit 1
fi

path="/api/factory/jobs/${id}/source"
for attempt in 1 2 3 4; do
  ts=$(date +%s)
  nonce=$(openssl rand -hex 16)
  sig=$(printf '%s.%s.GET %s' "$ts" "$nonce" "$path" | openssl dgst -sha256 -hmac "$CALLBACK_SECRET" | awk '{print $NF}')
  echo "::add-mask::$sig"
  code=$(curl -sS --max-time 120 -o "$out" -w '%{http_code}' "${origin}${path}" \
    -H "X-P2A-Timestamp: $ts" -H "X-P2A-Nonce: $nonce" -H "X-P2A-Signature: sha256=$sig" 2>/dev/null || echo 000)
  if [ "$code" = 200 ] && is_zip "$out"; then
    echo "source of $id: from the Worker"
    exit 0
  fi
  rm -f "$out"
  case "$code" in 4??) break ;; esac  # not there / not allowed: retrying will not help
  sleep $((attempt * 3))
done
echo "::error::could not download the source of $id (release and Worker both failed, last HTTP $code)"
exit 1
