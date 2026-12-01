#!/usr/bin/env bash
# Puts the official JeecgBoot source (default tag v3.9.6) into <dir> (jeecg-boot/ + jeecgboot-vue3/), for the AI to
# read (agent/skills/jeecgboot) and for the JeecgBoot gate (scripts/verify-jeecg.sh). Does nothing when it is there.
# Usage: scripts/jeecg-ref.sh <dir> [tag]
set -euo pipefail
dir="${1:?dir}"; tag="${2:-${JEECG_TAG:-v3.9.6}}"
[ -f "$dir/jeecg-boot/pom.xml" ] && exit 0
tmp=$(mktemp -d)
for i in 1 2 3; do
  if curl -fsSL --max-time 300 -o "$tmp/jb.tgz" "https://codeload.github.com/jeecgboot/JeecgBoot/tar.gz/refs/tags/$tag"; then break; fi
  [ "$i" = 3 ] && { echo "could not download JeecgBoot $tag" >&2; exit 1; }
  sleep 5
done
mkdir -p "$dir"
tar xzf "$tmp/jb.tgz" -C "$dir" --strip-components=1
rm -rf "$tmp"
echo "JeecgBoot $tag in $dir"
