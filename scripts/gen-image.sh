#!/usr/bin/env bash
# Generates one picture with AI through the prompt2app Worker (it holds the image service key; nothing here does).
#
# Usage:  gen-image.sh "<prompt>" <out.png> [1024x1024|1536x1024|1024x1536]
# Env:    CALLBACK_URL, JOB_ID and CALLBACK_SECRET (build-app.yml) or GEN_IMAGE_TOKEN (dev session: a token that only
#         works for generating pictures for this one job; the AI there never sees CALLBACK_SECRET)
#
# Writes a PNG (about 1-1.6k px, the exact size can differ from the one asked for: resize / crop it with Pillow
# to what you need). Takes 15-40 s. Exit 0 = written; otherwise the reason is printed and nothing is written:
# draw the picture yourself instead (Pillow / SVG / CSS). Each job may generate a limited number of pictures.
# Signed like scripts/callback.sh: HMAC-SHA256 over "<unix time>.<nonce>.<body>".
set -uo pipefail

prompt="${1:-}"
out="${2:-}"
size="${3:-1024x1024}"
if [ -z "$prompt" ] || [ -z "$out" ]; then
  echo "usage: gen-image.sh \"<prompt>\" <out.png> [1024x1024|1536x1024|1024x1536]" >&2; exit 2
fi
case "$size" in 1024x1024|1536x1024|1024x1536|auto) ;; *) echo "size must be 1024x1024, 1536x1024 or 1024x1536" >&2; exit 2 ;; esac
if [ -z "${CALLBACK_URL:-}" ] || [ -z "${JOB_ID:-}" ] || { [ -z "${CALLBACK_SECRET:-}" ] && [ -z "${GEN_IMAGE_TOKEN:-}" ]; }; then
  echo "image generation is not available here (no job context): draw it yourself" >&2; exit 3
fi

origin="${CALLBACK_URL%%/api/callback/*}"
url="${origin}/api/factory/jobs/${JOB_ID}/gen-image"
body=$(python3 -c 'import json,sys; print(json.dumps({"prompt": sys.argv[1], "size": sys.argv[2]}, ensure_ascii=False))' "$prompt" "$size")
mkdir -p "$(dirname "$out")"
tmp="${out}.part"
err=$(mktemp)

for attempt in 1 2; do
  if [ -n "${CALLBACK_SECRET:-}" ]; then
    ts=$(date +%s)
    nonce=$(openssl rand -hex 16)
    sig=$(printf '%s.%s.%s' "$ts" "$nonce" "$body" | openssl dgst -sha256 -hmac "$CALLBACK_SECRET" | awk '{print $NF}')
    auth=(-H "X-P2A-Timestamp: $ts" -H "X-P2A-Nonce: $nonce" -H "X-P2A-Signature: sha256=$sig")
  else
    auth=(-H "X-P2A-Image-Token: $GEN_IMAGE_TOKEN")
  fi
  code=$(curl -sS --max-time 300 -o "$tmp" -w '%{http_code}' -X POST "$url" \
    -H "content-type: application/json" "${auth[@]}" \
    --data-binary "$body" 2>"$err") || code=000
  if [ "$code" = 200 ] && head -c 8 "$tmp" | od -An -tx1 | tr -d ' \n' | grep -q '^89504e470d0a1a0a$'; then
    mv "$tmp" "$out"; rm -f "$err"
    python3 -c 'import sys
try:
    from PIL import Image; w, h = Image.open(sys.argv[1]).size; print(f"saved {sys.argv[1]} ({w}x{h})")
except Exception: print(f"saved {sys.argv[1]}")' "$out"
    exit 0
  fi
  msg=$(head -c 400 "$tmp" 2>/dev/null; cat "$err")
  rm -f "$tmp"
  # Only network errors and a busy service are worth one more try; a limit, a refusal or "turned off" is final.
  case "$code" in 000|502|503|504) [ "$attempt" = 1 ] && [ "$code" != 503 ] && { sleep 5; continue; } ;; esac
  break
done
rm -f "$err"
echo "image not generated (HTTP $code): ${msg:-no answer}" >&2
echo "draw this picture yourself instead (Pillow / SVG / CSS)." >&2
exit 1
