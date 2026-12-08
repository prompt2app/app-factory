#!/usr/bin/env bash
# Generates one picture with AI through the prompt2app Worker (it holds the image service key; nothing here does).
#
# Usage:  gen-image.sh "<prompt>" <out.png> [1024x1024|1536x1024|1024x1536|auto] [reference.png|.jpg] [engine]
# Env:    CALLBACK_URL, JOB_ID and CALLBACK_SECRET (build-app.yml) or GEN_IMAGE_TOKEN (dev session and the AI step of
#         AI生剧: a token that only works for generating pictures for this one job; the AI there never sees
#         CALLBACK_SECRET). With both set, CALLBACK_SECRET signs.
#
# Writes a PNG (about 1-1.6k px, the exact size can differ from the one asked for: resize / crop it with Pillow
# to what you need). Takes 15-40 s. Exit 0 = written; otherwise the reason is printed and nothing is written:
# draw the picture yourself instead (Pillow / SVG / CSS). Each job may generate a limited number of pictures.
# Exit 4 = HTTP 402, the user's balance is used up (AI生剧 charges per picture): the Worker's message is printed;
# do not try again and generate no more pictures or AI clips in this run (reuse what exists, see the job's rules).
# The optional reference picture (PNG or JPEG; larger ones are shrunk with Pillow) is sent as image_b64 so the new
# picture keeps its look (the same character in every shot). Only some job kinds accept it; others answer 400.
# Engine: the 5th argument or GEN_IMAGE_ENGINE (the argument wins); empty = the site's default image service. It is
# sent as "engine" and the Worker decides which job kinds may use which engine (others answer 400). With an engine set,
# the size may also be an aspect: 16:9, 9:16, 1:1, 4:3 or 3:4. A JPEG answer is saved as PNG (Pillow).
# Signed like scripts/callback.sh: HMAC-SHA256 over "<unix time>.<nonce>.<body>".
set -uo pipefail

prompt="${1:-}"
out="${2:-}"
size="${3:-1024x1024}"
ref="${4:-}"
engine="${5:-${GEN_IMAGE_ENGINE:-}}"
if [ -z "$prompt" ] || [ -z "$out" ]; then
  echo "usage: gen-image.sh \"<prompt>\" <out.png> [1024x1024|1536x1024|1024x1536|auto] [reference.png|.jpg] [engine]" >&2; exit 2
fi
case "$engine" in ""|[a-z0-9]*) ;; *) echo "engine must be a lowercase name" >&2; exit 2 ;; esac
case "$size" in
  1024x1024|1536x1024|1024x1536|auto) ;;
  16:9|9:16|1:1|4:3|3:4) [ -n "$engine" ] || { echo "an aspect as size needs an engine; use 1024x1024, 1536x1024 or 1024x1536" >&2; exit 2; } ;;
  *) echo "size must be 1024x1024, 1536x1024 or 1024x1536" >&2; exit 2 ;;
esac
if [ -n "$ref" ] && [ ! -f "$ref" ]; then echo "reference picture not found: $ref" >&2; exit 2; fi
if [ -z "${CALLBACK_URL:-}" ] || [ -z "${JOB_ID:-}" ] || { [ -z "${CALLBACK_SECRET:-}" ] && [ -z "${GEN_IMAGE_TOKEN:-}" ]; }; then
  echo "image generation is not available here (no job context): draw it yourself" >&2; exit 3
fi

origin="${CALLBACK_URL%%/api/callback/*}"
url="${origin}/api/factory/jobs/${JOB_ID}/gen-image"
mkdir -p "$(dirname "$out")"
tmp="${out}.part"
err=$(mktemp)
# The body goes through a file: with a reference picture it is megabytes, too big for one command-line argument.
bodyf=$(mktemp)
trap 'rm -f "$bodyf"' EXIT
python3 - "$prompt" "$size" "$ref" "$bodyf" "$engine" <<'PY' || { rm -f "$err"; exit 2; }
import base64, io, json, sys
prompt, size, ref, dest, engine = sys.argv[1:6]
body = {"prompt": prompt, "size": size}
if engine:
    body["engine"] = engine
if ref:
    data = open(ref, "rb").read()
    is_png, is_jpg = data[:8] == b"\x89PNG\r\n\x1a\n", data[:3] == b"\xff\xd8\xff"
    if not (is_png or is_jpg) or len(data) > 4_000_000:
        # Other formats or big files: re-encode as a JPEG of at most 1536 px (the Worker takes up to 6 MB).
        try:
            from PIL import Image
            im = Image.open(io.BytesIO(data)).convert("RGB")
            im.thumbnail((1536, 1536))
            buf = io.BytesIO(); im.save(buf, "JPEG", quality=90); data = buf.getvalue()
        except Exception as e:
            sys.exit(f"reference picture must be a PNG or JPEG under 4 MB (could not convert it: {type(e).__name__})")
    body["image_b64"] = base64.b64encode(data).decode("ascii")
with open(dest, "w", encoding="utf-8") as f:
    json.dump(body, f, ensure_ascii=False)
PY

for attempt in 1 2; do
  if [ -n "${CALLBACK_SECRET:-}" ]; then
    ts=$(date +%s)
    nonce=$(openssl rand -hex 16)
    sig=$({ printf '%s.%s.' "$ts" "$nonce"; cat "$bodyf"; } | openssl dgst -sha256 -hmac "$CALLBACK_SECRET" | awk '{print $NF}')
    auth=(-H "X-P2A-Timestamp: $ts" -H "X-P2A-Nonce: $nonce" -H "X-P2A-Signature: sha256=$sig")
  else
    auth=(-H "X-P2A-Image-Token: $GEN_IMAGE_TOKEN")
  fi
  code=$(curl -sS --max-time 300 -o "$tmp" -w '%{http_code}' -X POST "$url" \
    -H "content-type: application/json" "${auth[@]}" \
    --data-binary @"$bodyf" 2>"$err") || code=000
  # A JPEG answer (some engines make only JPEG) becomes a PNG, so <out.png> is always a PNG.
  if [ "$code" = 200 ] && head -c 3 "$tmp" | od -An -tx1 | tr -d ' \n' | grep -q '^ffd8ff$'; then
    python3 -c 'import sys
from PIL import Image
im = Image.open(sys.argv[1]); im.load(); im.convert("RGB").save(sys.argv[1] + ".png", "PNG")' "$tmp" 2>>"$err" && mv "$tmp.png" "$tmp" || rm -f "$tmp.png"
  fi
  if [ "$code" = 200 ] && head -c 8 "$tmp" | od -An -tx1 | tr -d ' \n' | grep -q '^89504e470d0a1a0a$'; then
    mv "$tmp" "$out"; rm -f "$err"
    # Drop text / metadata chunks now, so the AI生剧 source clean (video-clean.py) finds the same bytes later.
    python3 "$(dirname "$0")/video-clean.py" png "$out" || true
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
if [ "$code" = 402 ]; then
  echo "image not generated (HTTP 402): ${msg:-余额不足，已停止生成新的画面/视频}" >&2
  echo "the balance is used up: stop. Do not try again and do not generate more pictures or AI clips in this run;" >&2
  echo "reuse the pictures you already have (the nearest keyframe or a character sheet)." >&2
  exit 4
fi
echo "image not generated (HTTP $code): ${msg:-no answer}" >&2
echo "draw this picture yourself instead (Pillow / SVG / CSS)." >&2
exit 1
