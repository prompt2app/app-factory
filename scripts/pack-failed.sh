#!/usr/bin/env bash
# Tells the Worker that one platform of 打包 failed, with the compiler's errors (scripts/build-error.py) when the
# build log has any. Falls back to the plain "failed" callback, so the platform is always reported.
#
# Usage:  scripts/pack-failed.sh <platform> <build-log>
set -uo pipefail
platform="${1:?usage: pack-failed.sh <platform> <build-log>}"
logf="${2:-pack.log}"
here="$(cd "$(dirname "$0")" && pwd)"
py=$(command -v python3 || command -v python || true)
body=""
if [ -n "$py" ] && [ -f "$logf" ]; then body=$("$py" "$here/build-error.py" "$platform" "$logf" 2>/dev/null || true); fi
if [ -z "$body" ]; then body="{\"status\":\"building\",\"platform\":\"$platform\",\"platform_status\":\"failed\"}"; fi
"$here/callback.sh" "$body"
