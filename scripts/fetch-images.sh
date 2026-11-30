#!/usr/bin/env bash
# Downloads the user's private reference images from the prompt2app Worker into a directory
# as ref-1.<ext>, ref-2.<ext> ... and then tells the Worker it has them (which closes the endpoint).
#
# Usage:  scripts/fetch-images.sh <dest-dir>
# Env:    CALLBACK_URL     the job's callback URL; the Worker origin is taken from it
#         CALLBACK_SECRET  HMAC key shared with the Worker
#         JOB_ID, IMAGE_COUNT
#
# There is no image URL or token anywhere in the workflow inputs or logs: every request is signed here
# with HMAC-SHA256 over "<unix time>.<nonce>.GET <path>" (same scheme and replay protection as callbacks),
# so a signature works once, for one image of one job, within 5 minutes. The signature is also masked
# in the Actions log. The images are never uploaded as artifacts or release assets.
set -uo pipefail

dest="${1:?usage: fetch-images.sh <dest-dir>}"
count="${IMAGE_COUNT:-0}"
case "$count" in ''|*[!0-9]*) count=0 ;; esac
[ "$count" -gt 0 ] || exit 0
if [ -z "${CALLBACK_URL:-}" ] || [ -z "${CALLBACK_SECRET:-}" ] || [ -z "${JOB_ID:-}" ]; then
  echo "::warning::reference images were announced but CALLBACK_URL / CALLBACK_SECRET / JOB_ID is missing"
  exit 0
fi

origin="${CALLBACK_URL%%/api/callback/*}"
mkdir -p "$dest"
got=0
for n in $(seq 1 "$count"); do
  path="/api/factory/jobs/${JOB_ID}/images/${n}"
  ok=false
  for attempt in 1 2 3; do
    ts=$(date +%s)
    nonce=$(openssl rand -hex 16)
    sig=$(printf '%s.%s.GET %s' "$ts" "$nonce" "$path" | openssl dgst -sha256 -hmac "$CALLBACK_SECRET" | awk '{print $NF}')
    echo "::add-mask::$sig"
    tmp="$dest/.ref-$n.tmp"
    if ctype=$(curl -sS --fail --max-time 60 -o "$tmp" -w '%{content_type}' "${origin}${path}" \
        -H "X-P2A-Timestamp: $ts" -H "X-P2A-Nonce: $nonce" -H "X-P2A-Signature: sha256=$sig" 2>/dev/null); then
      case "$ctype" in
        image/png) ext=png ;; image/jpeg) ext=jpg ;; image/webp) ext=webp ;; image/gif) ext=gif ;;
        *) ext="" ;;
      esac
      if [ -n "$ext" ] && [ -s "$tmp" ]; then
        mv "$tmp" "$dest/ref-$n.$ext"
        ok=true
        break
      fi
    fi
    rm -f "$tmp"
    sleep 3
  done
  if $ok; then got=$((got + 1)); else echo "::warning::reference image $n could not be downloaded, continuing without it"; fi
done
echo "Downloaded $got of $count reference images"

# Close the endpoint: the Worker refuses further downloads for this job.
"$(dirname "$0")/callback.sh" '{"images_fetched":true}'
