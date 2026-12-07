#!/usr/bin/env bash
# Type-checks a Tauri app's Rust code for Windows on a Linux runner (cargo check, nothing is linked).
#
# Usage:  scripts/win-check.sh <project-dir>
# Exit:   0  passed, or nothing to check (no src-tauri/Cargo.toml), or the toolchain could not be set up (a warning:
#            the factory's own trouble must never fail the user's change)
#         1  the code does not compile for Windows; the compiler errors are on stdout
#
# Why: the factory builds and tests on Linux, where `#[cfg(windows)]` code is never compiled, and a 修改 compiles no
# Rust at all. Code that only exists for Windows (Windows APIs through the `windows` crate) then fails first when
# the user packages it (2026-12-07: a wrong method name of windows::Data::Pdf::PdfPage failed 6 packs in a row).
# Target x86_64-pc-windows-gnu with mingw-w64: crates with C parts (ring, ...) build their C for Windows with mingw,
# and the Windows APIs are the same as on the msvc target the real build uses. Measured on ubuntu: toolchain ~20 s,
# first check ~65 s, a check after a small change a few seconds.
#
# One check at a time (flock): a dev session warms the cache in the background while its first round may already
# want to check.
set -uo pipefail

dir="${1:?usage: win-check.sh <project-dir>}"
[ -f "$dir/src-tauri/Cargo.toml" ] || { echo "win-check: no src-tauri/Cargo.toml, nothing to check"; exit 0; }
target=x86_64-pc-windows-gnu

exec 9>"${TMPDIR:-/tmp}/p2a-win-check.lock"
flock 9

setup() {
  if ! command -v x86_64-w64-mingw32-gcc >/dev/null 2>&1; then
    for i in 1 2 3; do
      sudo -n apt-get update -qq >/dev/null 2>&1 && \
        sudo -n DEBIAN_FRONTEND=noninteractive apt-get install -y -qq gcc-mingw-w64-x86-64 >/dev/null 2>&1 && break
      sleep $((i * 5))
    done
    command -v x86_64-w64-mingw32-gcc >/dev/null 2>&1 || return 1
  fi
  rustup target list --installed 2>/dev/null | grep -qx "$target" && return 0
  for i in 1 2 3; do rustup target add "$target" >/dev/null 2>&1 && return 0; sleep $((i * 5)); done
  return 1
}
if ! setup; then
  echo "::warning::win-check: could not set up the Windows toolchain, check skipped"
  exit 0
fi

cd "$dir/src-tauri" || exit 0
# tauri::generate_context!() needs the front end's dist folder (frontendDist) to exist; the real build makes it.
dist=$(python3 -c "import json;print(json.load(open('tauri.conf.json',encoding='utf-8')).get('build',{}).get('frontendDist') or '')" 2>/dev/null || true)
case "$dist" in
  ""|http:*|https:*|/*) ;;
  *) if [ ! -e "$dist" ]; then mkdir -p "$dist" && printf '<!doctype html>\n' > "$dist/index.html"; fi ;;
esac

out=$(cargo check --target "$target" --message-format short 2>&1); rc=$?
if [ $rc -eq 0 ]; then
  echo "win-check: passed (cargo check --target $target)"
  exit 0
fi
# A failure of the toolchain itself (network for crates.io, a C dependency mingw cannot build) is not the code's
# fault: only compile errors in the app's own crate fail the check.
crate=$(sed -n 's/^name *= *"\(.*\)"/\1/p' Cargo.toml | head -1)
if [ -z "$crate" ] || ! printf '%s\n' "$out" | grep -q "^error: could not compile \`$crate\`"; then
  echo "::warning::win-check: cargo check failed outside the app's own code, check skipped"
  printf '%s\n' "$out" | tail -n 30
  exit 0
fi
echo "GATE FAILED: the Rust code does not compile for Windows (cargo check --target $target in src-tauri)."
echo "Code behind #[cfg(windows)] / [target.'cfg(windows)'.dependencies] is compiled only for Windows: check every"
echo "Windows API name and signature against the exact crate version in Cargo.toml."
printf '%s\n' "$out" | grep -vE '^\s+(Compiling|Checking|Downloaded|Downloading|Updating|Locking|Adding|Blocking) ' | tail -n 80
exit 1
