#!/usr/bin/env bash
# Before the warm Rust build cache is packed (scripts/warm-cache.sh, warm-caches.yml): keeps only what the next app can
# reuse (compiled dependencies: deps/, build/, .fingerprint/ of every profile dir) and drops this app's own outputs
# (bundles, installers, the app's binaries and .so files, incremental data). Prints save=true when the rest is small
# enough to cache (under $2 GB), for $GITHUB_OUTPUT.
#   scripts/cargo-cache-trim.sh <target dir> <max GB>
set -u
t="$1"; max_gb="${2:-3}"
[ -d "$t" ] || { echo "save=false"; exit 0; }
# Profile dirs: target/release and target/<triple>/release (and debug, if any).
find "$t" -mindepth 1 -maxdepth 3 -type d \( -name release -o -name debug \) 2>/dev/null | while read -r p; do
  find "$p" -mindepth 1 -maxdepth 1 ! -name deps ! -name build ! -name .fingerprint -exec rm -rf {} + 2>/dev/null
done
find "$t" -type d -name incremental -prune -exec rm -rf {} + 2>/dev/null
rm -rf "$t"/*/release/bundle "$t"/release/bundle 2>/dev/null
kb=$(du -sk "$t" 2>/dev/null | cut -f1); kb=${kb:-0}
echo "rust cache: $((kb / 1024)) MB after trimming" >&2
if [ "$kb" -gt 0 ] && [ "$kb" -lt $((max_gb * 1024 * 1024)) ]; then echo "save=true"; else echo "save=false"; fi
