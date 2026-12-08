#!/usr/bin/env bash
# Restores the factory's warm build cache from the release factory-warm-cache (made by .github/workflows/warm-caches.yml
# from this repository's code only, scripts/warm-cache.sh). Restore only: no job that runs app code ever saves a cache.
#
# Usage:  GH_TOKEN=<read-only token> scripts/fetch-warm-cache.sh <gen-linux|android|windows> <target-dir> [parts]
#   parts   space-separated subset of "target cargo pnpm npm" (default: all the platform has)
#           target -> <target-dir> (cargo's target dir), cargo -> $CARGO_HOME (registry index / cache, git db),
#           pnpm -> `pnpm store path`, npm -> `npm config get cache`
# Picks, per part, the newest asset of the platform (largest run id); target and cargo only when built by this
# runner's exact rustc (`rustc -V`; artifacts of another compiler are never reused). Every file is checked against
# its "sha256 <hex> <asset>" line in the release body before it is unpacked.
# Never fails the build: any problem is a warning and the job goes on without (that part of) the cache.
set -uo pipefail

platform="${1:?usage: fetch-warm-cache.sh <platform> <target-dir> [parts]}"
dest="${2:?usage: fetch-warm-cache.sh <platform> <target-dir> [parts]}"
parts="${3:-target cargo pnpm npm}"
repo="${GITHUB_REPOSITORY:-prompt2app/app-factory}"
TAG=factory-warm-cache

warn() { echo "::warning::warm cache: $*"; }
unix() { if command -v cygpath >/dev/null 2>&1; then cygpath -u "$1"; else printf '%s\n' "$1"; fi; }

command -v zstd >/dev/null 2>&1 || { warn "no zstd on this runner, building without it"; exit 0; }
command -v gh >/dev/null 2>&1 || { warn "no gh on this runner, building without it"; exit 0; }
rkey=""
if command -v rustc >/dev/null 2>&1; then
  rkey=$(rustc -V | sed -n 's/^rustc \([0-9][0-9.]*\)[^ ]* (\([0-9a-f]\{1,\}\) .*/rustc-\1-\2/p')
fi
tmp="$(unix "${RUNNER_TEMP:-${TMPDIR:-/tmp}}")/warm-fetch"
rm -rf "$tmp"; mkdir -p "$tmp"

assets=$(gh api "repos/$repo/releases/tags/$TAG" --jq '.assets[] | "\(.state) \(.name)"' 2>"$tmp/err") || {
  warn "release $TAG not readable ($(head -c 200 "$tmp/err")), building without it"; exit 0; }
body=$(gh api "repos/$repo/releases/tags/$TAG" --jq '.body' 2>/dev/null) || body=""

# warm-<platform>-rustc-<ver>-<hash>-<week>-r<run id>.<part>.tar.zst[.NN] -> the newest archive per part (its name
# without .NN; a big one is split into .00, .01, ... by scripts/warm-cache.sh).
pick() {  # <part> <rust key or empty>
  printf '%s\n' "$assets" | awk '$1=="uploaded"{print $2}' |
    grep -E "^warm-$platform-${2:-rustc-[0-9.]+-[0-9a-f]+}-[0-9]{4}W[0-9]{2}-r[0-9]+\.$1\.tar\.zst(\.[0-9]{2})?\$" |
    sed -E 's/\.[0-9]{2}$//; s/^(.*-r)([0-9]+)(\..*)$/\2 \1\2\3/' | sort -n | tail -1 | cut -d' ' -f2
}
free_mb() { df -Pm "$1" 2>/dev/null | awk 'NR==2{print $4}'; }

for part in $parts; do
  case "$part" in
    target|cargo)
      [ -n "$rkey" ] || { warn "no rustc here, $part skipped"; continue; }
      name=$(pick "$part" "$rkey")
      [ -n "$name" ] || { echo "warm cache: no $part for $platform built by $rkey (the weekly build makes one), building without it"; continue; } ;;
    pnpm|npm)
      command -v "$part" >/dev/null 2>&1 || { warn "no $part here, $part skipped"; continue; }
      name=$(pick "$part" "")
      [ -n "$name" ] || { echo "warm cache: no $part for $platform"; continue; } ;;
    *) warn "unknown part $part"; continue ;;
  esac
  esc=$(printf '%s' "$name" | sed 's/\./\\./g')
  files=$(printf '%s\n' "$assets" | awk '$1=="uploaded"{print $2}' | grep -E "^$esc(\.[0-9]{2})?\$" | sort)
  t0=$(date +%s)
  ok=true; got_files=()
  for a in $files; do
    want=$(printf '%s\n' "$body" | tr -d '\r' | awk -v n="$a" '$1=="sha256" && $3==n {print $2; exit}')
    [ -n "$want" ] || { warn "no sha256 line for $a in the release body, $part skipped"; ok=false; break; }
    dl=false
    for i in 1 2 3; do
      gh release download "$TAG" -R "$repo" -p "$a" -D "$tmp" --clobber 2>"$tmp/err" && { dl=true; break; }
      sleep $((i * 5))
    done
    $dl || { warn "download of $a failed ($(head -c 200 "$tmp/err")), $part skipped"; ok=false; break; }
    got=$(sha256sum < "$tmp/$a" | cut -d' ' -f1)  # stdin: Git Bash prefixes "\" when a file name has a backslash
    if [ "$got" != "$want" ]; then
      warn "sha256 mismatch for $a (got $got, release body says $want), $part skipped"; ok=false; break
    fi
    echo "warm cache: sha256 OK $got $a ($(( $(wc -c < "$tmp/$a") / 1048576 )) MB)"
    got_files+=("$tmp/$a")
  done
  if ! $ok || [ ${#got_files[@]} -eq 0 ]; then rm -f "$tmp"/warm-*; continue; fi
  mb=$(( $(cat "${got_files[@]}" | wc -c) / 1048576 ))
  echo "warm cache: $part downloaded in $(( $(date +%s) - t0 ))s ($mb MB)"
  case "$part" in
    target) to=$(unix "$dest") ;;
    cargo) to=$(unix "${CARGO_HOME:-$HOME/.cargo}") ;;
    pnpm) to=$(unix "$(pnpm store path 2>/dev/null)") ;;
    npm) to=$(unix "$(npm config get cache 2>/dev/null)") ;;
  esac
  if [ -z "$to" ] || [ "$to" = / ]; then warn "no destination for $part"; rm -f "${got_files[@]}"; continue; fi
  mkdir -p "$to"
  # Unpacked it is up to ~8x the download; leave the build at least 8 GB besides.
  free=$(free_mb "$to")
  if [ -n "$free" ] && [ "$free" -lt $((mb * 8 + 8192)) ]; then
    warn "only $free MB free on the disk of $to, $part ($mb MB packed) skipped"; rm -f "${got_files[@]}"; continue
  fi
  t1=$(date +%s)
  # Windows: its own bsdtar (System32\tar.exe) writes the many small files of a target dir much faster than Git
  # Bash's tar, which goes through the MSYS layer for every file.
  untar=(tar -xf - -C "$to")
  if command -v cygpath >/dev/null 2>&1 && [ -x /c/Windows/System32/tar.exe ]; then
    untar=(/c/Windows/System32/tar.exe -xf - -C "$(cygpath -w "$to")")
  fi
  if cat "${got_files[@]}" | zstd -dc | "${untar[@]}"; then
    echo "warm cache: $part unpacked into $to in $(( $(date +%s) - t1 ))s ($(free_mb "$to") MB free left)"
  else
    warn "unpacking $name into $to failed (the build goes on; cargo / pnpm rebuild what is missing)"
  fi
  rm -f "${got_files[@]}"
done
rm -rf "$tmp"
exit 0
