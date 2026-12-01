#!/usr/bin/env bash
# 零代码模式: fetches what this run builds with from the Worker (GET /api/factory/jobs/<id>/qqy, src/qqy.js) and
# appends it to $GITHUB_ENV: QQY_API, QQY_TOKEN (the job owner's own 敲敲云 token, masked), QQY_TENANT_ID,
# QQY_TENANT_NAME, and QQY_APP_ID when the run changes an existing app.
#
# The token is never a workflow input (inputs show on the public run page). The request is signed like the
# callbacks: HMAC-SHA256 over "<unix time>.<nonce>.GET <path>", one-time nonce, 5-minute window.
#
# Env: CALLBACK_URL, CALLBACK_SECRET, JOB_ID, GITHUB_ENV
set -euo pipefail

origin="${CALLBACK_URL%%/api/callback/*}"
path="/api/factory/jobs/${JOB_ID}/qqy"
out="$(mktemp)"
for attempt in 1 2 3; do
  ts=$(date +%s)
  nonce=$(openssl rand -hex 16)
  sig=$(printf '%s.%s.GET %s' "$ts" "$nonce" "$path" | openssl dgst -sha256 -hmac "$CALLBACK_SECRET" | awk '{print $NF}')
  echo "::add-mask::$sig"
  if curl -sS --fail --max-time 60 -o "$out" "${origin}${path}" \
      -H "X-P2A-Timestamp: $ts" -H "X-P2A-Nonce: $nonce" -H "X-P2A-Signature: sha256=$sig"; then
    break
  fi
  [ "$attempt" = 3 ] && { echo "::error::could not get the 敲敲云 credentials"; exit 1; }
  sleep 5
done

python3 - "$out" <<'PY'
import json, os, re, sys
d = json.load(open(sys.argv[1], encoding="utf-8"))
token = str(d.get("token") or "")
if not re.fullmatch(r"[A-Za-z0-9._-]{20,4000}", token):
    sys.exit("::error::no 敲敲云 token")
print(f"::add-mask::{token}")
api = str(d.get("api_base") or "")
if not re.fullmatch(r"https://[A-Za-z0-9.-]+(/[A-Za-z0-9._/-]*)?", api):
    sys.exit("::error::bad 敲敲云 api base")
tid = str(d.get("tenant_id") or "")
if not re.fullmatch(r"[0-9]{1,12}", tid):
    sys.exit("::error::bad tenant id")
name = re.sub(r"[\r\n]", "", str(d.get("tenant_name") or ""))[:60]
app = str(d.get("app_id") or "")
if app and not re.fullmatch(r"[0-9]{1,30}", app):
    sys.exit("::error::bad app id")
with open(os.environ["GITHUB_ENV"], "a", encoding="utf-8") as f:
    f.write(f"QQY_API={api}\nQQY_TOKEN={token}\nQQY_TENANT_ID={tid}\nQQY_TENANT_NAME={name}\n")
    if app:
        f.write(f"QQY_APP_ID={app}\n")
print(f"敲敲云: {api} tenant {tid}" + (f", app {app}" if app else ", new app"))
PY
rm -f "$out"
