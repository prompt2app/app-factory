#!/usr/bin/env bash
# Sends one signed status update to the prompt2app Worker.
#
# Usage:  scripts/callback.sh '<json body>'
# Env:    CALLBACK_URL     Worker endpoint for this job (required, else the call is skipped)
#         CALLBACK_SECRET  HMAC key shared with the Worker (required, else the call is skipped)
#
# Signature: HMAC-SHA256 over "<unix time>.<nonce>.<body>", sent as X-P2A-Signature: sha256=<hex>.
# The Worker rejects timestamps older than 5 minutes and any nonce it has already seen,
# so a captured request cannot be replayed. A failed callback is a warning, never a build failure.
set -euo pipefail

body="${1:?usage: callback.sh '<json body>'}"
if [ -z "${CALLBACK_URL:-}" ] || [ -z "${CALLBACK_SECRET:-}" ]; then
  echo "::warning::CALLBACK_URL or CALLBACK_SECRET is not set, skipping callback"
  exit 0
fi

ts=$(date +%s)
nonce=$(openssl rand -hex 16)
sig=$(printf '%s.%s.%s' "$ts" "$nonce" "$body" | openssl dgst -sha256 -hmac "$CALLBACK_SECRET" | awk '{print $NF}')

# Retries cover network errors and 5xx only; a 4xx (bad signature, replay) fails at once.
if ! curl -sS --fail-with-body --retry 3 --retry-delay 5 --max-time 30 \
  -X POST "$CALLBACK_URL" \
  -H "content-type: application/json" \
  -H "X-P2A-Timestamp: $ts" \
  -H "X-P2A-Nonce: $nonce" \
  -H "X-P2A-Signature: sha256=$sig" \
  --data-binary "$body" -o /dev/null; then
  echo "::warning::callback to Worker failed (body starts: ${body:0:120})"
fi
