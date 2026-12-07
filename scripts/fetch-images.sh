#!/usr/bin/env bash
# Downloads the user's private uploads from the prompt2app Worker into a directory:
# reference images as ref-<n>.<ext>, requirement documents as requirements/doc-<n>.<ext>, and then tells the Worker it has them (which closes the endpoint).
#
# Usage:  scripts/fetch-images.sh <dest-dir>
# Env:    CALLBACK_URL     the job's callback URL; the Worker origin is taken from it
#         CALLBACK_SECRET  HMAC key shared with the Worker
#         JOB_ID, IMAGE_COUNT (at most 12 for APP_KIND=video, 5 for every other kind; more is cut to the limit)
#         APP_KIND
#
# There is no image URL or token anywhere in the workflow inputs or logs: every request is signed here
# with HMAC-SHA256 over "<unix time>.<nonce>.GET <path>" (same scheme and replay protection as callbacks),
# so a signature works once, for one image of one job, within 5 minutes. The signature is also masked
# in the Actions log. The images are never uploaded as artifacts or release assets.
set -uo pipefail

dest="${1:?usage: fetch-images.sh <dest-dir>}"
count="${IMAGE_COUNT:-0}"
case "$count" in ''|*[!0-9]*) count=0 ;; esac
[ "${#count}" -gt 3 ] && count=999
count=$((10#$count))
# The Worker's limits (src/video.js: 12 uploads for an AI生剧 job; 5 for the rest), so a bad input cannot make this
# loop ask for hundreds of files.
max=5; [ "${APP_KIND:-}" = video ] && max=12
if [ "$count" -gt "$max" ]; then echo "::warning::$count uploads announced, only $max are allowed for this kind"; count=$max; fi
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
        image/png) ext=png; pre=ref ;; image/jpeg) ext=jpg; pre=ref ;; image/webp) ext=webp; pre=ref ;; image/gif) ext=gif; pre=ref ;;
        text/plain*) ext=txt; pre=doc ;; text/markdown*) ext=md; pre=doc ;; text/csv*) ext=csv; pre=doc ;;
        application/pdf) ext=pdf; pre=doc ;;
        application/vnd.openxmlformats-officedocument.wordprocessingml.document) ext=docx; pre=doc ;;
        application/vnd.openxmlformats-officedocument.spreadsheetml.sheet) ext=xlsx; pre=doc ;;
        *) ext=""; pre="" ;;
      esac
      if [ -n "$ext" ] && [ -s "$tmp" ]; then
        if [ "$pre" = doc ]; then mkdir -p "$dest/requirements"; mv "$tmp" "$dest/requirements/doc-$n.$ext"; else mv "$tmp" "$dest/ref-$n.$ext"; fi
        ok=true
        break
      fi
    fi
    rm -f "$tmp"
    sleep 3
  done
  if $ok; then got=$((got + 1)); else echo "::warning::upload $n could not be downloaded, continuing without it"; fi
done
echo "Downloaded $got of $count uploads"

# Close the endpoint: the Worker refuses further downloads for this job.
"$(dirname "$0")/callback.sh" '{"images_fetched":true}'
