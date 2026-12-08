#!/usr/bin/env bash
# Type-checks a Tauri app's Rust code for Android (cargo check --target aarch64-linux-android, nothing is linked).
#
# Usage:  scripts/android-rust-check.sh <project-dir>
# Exit:   0  passed, or nothing to check (no Android-only Rust code), or the toolchain could not be set up (a
#            warning: the factory's own trouble must never fail the user's change)
#         1  the code does not compile for Android; the compiler errors are on stdout
#
# Why: the factory builds and tests on Linux, where `#[cfg(target_os = "android")]` code (JNI through the `jni`
# crate, Android-only dependencies) is never compiled, and a 修改 compiles no Rust at all. It then fails first when
# the user packages the APK (2026-12-06: app.get_webview() that does not exist and a borrow error in android.rs
# failed 2 packs in a row; the app's Android plugin check, scripts/android-check.sh, only compiles Kotlin / Java).
#
# Cheap on purpose: apps without Android-only Rust code (most; the template's
# `#[cfg_attr(mobile, tauri::mobile_entry_point)]` does not count) are skipped at once. Otherwise the first check
# fills cargo's cache for the target (about a minute), a check after a small change takes seconds.
#
# One check at a time (flock): a dev session warms the cache in the background while its first round may already
# want to check.
set -uo pipefail

dir="${1:?usage: android-rust-check.sh <project-dir>}"
src="$dir/src-tauri"
[ -f "$src/Cargo.toml" ] || { echo "android-rust-check: no src-tauri/Cargo.toml, nothing to check"; exit 0; }
target=aarch64-linux-android

# Android-only Rust: a cfg naming android / mobile in the app's own sources (not the template's mobile entry
# point), or dependencies for an Android / mobile target in Cargo.toml.
if ! grep -rqsE 'target_os *= *"android"|cfg\((any\(|all\(|not\()?[^)]*\b(mobile|android)\b' "$src/Cargo.toml" && \
   ! grep -rsE --include='*.rs' 'target_os *= *"android"|cfg\((any\(|all\(|not\()?[^)]*\bmobile\b' "$src/src" \
     | grep -vq 'mobile_entry_point'; then
  echo "android-rust-check: no Android-only Rust code, nothing to check"
  exit 0
fi

warn() { echo "::warning::android-rust-check: $*, check skipped"; exit 0; }

lock="${TMPDIR:-/tmp}/p2a-android-rust-check.lock"
exec 9>"$lock"
flock 9 2>/dev/null || true  # macOS has no flock: run unlocked

# --- toolchain: the Rust target and an NDK clang for crates with C parts (their build.rs compile for Android)
sdk="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-}}"
[ -n "$sdk" ] || for d in /usr/local/lib/android/sdk "$HOME/Library/Android/sdk" "$HOME/Android/Sdk"; do [ -d "$d" ] && { sdk="$d"; break; }; done
ndk="${NDK_HOME:-}"
[ -n "$ndk" ] && [ -d "$ndk" ] || ndk="${ANDROID_NDK_LATEST_HOME:-}"
[ -n "$ndk" ] && [ -d "$ndk" ] || ndk=$(ls -d "$sdk"/ndk/* 2>/dev/null | sort -V | tail -1)
[ -n "$ndk" ] && [ -d "$ndk" ] || warn "no Android NDK"
bin=$(ls -d "$ndk"/toolchains/llvm/prebuilt/*/bin 2>/dev/null | head -1)
[ -n "$bin" ] || warn "no NDK toolchain in $ndk"
cc=$(ls "$bin"/aarch64-linux-android2[4-9]-clang "$bin"/aarch64-linux-android3[0-9]-clang 2>/dev/null | head -1)
[ -n "$cc" ] || warn "no aarch64 clang in the NDK"
if ! rustup target list --installed 2>/dev/null | grep -qx "$target"; then
  ok=false
  for i in 1 2 3; do rustup target add "$target" >/dev/null 2>&1 && { ok=true; break; }; sleep $((i * 5)); done
  $ok || warn "could not add the Rust target $target"
fi
export CC_aarch64_linux_android="$cc" CXX_aarch64_linux_android="$cc++" AR_aarch64_linux_android="$bin/llvm-ar" \
  CARGO_TARGET_AARCH64_LINUX_ANDROID_LINKER="$cc" ANDROID_NDK_HOME="$ndk" NDK_HOME="$ndk"

cd "$src" || exit 0
# tauri::generate_context!() needs the front end's dist folder (frontendDist) to exist; the real build makes it.
dist=$(python3 -c "import json;print(json.load(open('tauri.conf.json',encoding='utf-8')).get('build',{}).get('frontendDist') or '')" 2>/dev/null || true)
case "$dist" in
  ""|http:*|https:*|/*) ;;
  *) if [ ! -e "$dist" ]; then mkdir -p "$dist" && printf '<!doctype html>\n' > "$dist/index.html"; fi ;;
esac

out=""
for i in 1 2; do
  out=$(cargo check --lib --target "$target" --message-format short 2>&1); rc=$?
  [ $rc -eq 0 ] && break
  # Network trouble (crates.io): once more. A compile error fails the same way again, so it is not retried.
  printf '%s\n' "$out" | grep -qE 'failed to (download|fetch|get)|spurious network error|timed out|Connection reset' || break
  sleep 15
done
if [ $rc -eq 0 ]; then
  echo "android-rust-check: passed (cargo check --target $target)"
  exit 0
fi
# A failure of the toolchain itself (network, a C dependency the NDK cannot build) is not the code's fault: only
# compile errors in the app's own crate fail the check.
crate=$(sed -n 's/^name *= *"\(.*\)"/\1/p' Cargo.toml | head -1)
if [ -z "$crate" ] || ! printf '%s\n' "$out" | grep -q "^error: could not compile \`$crate\`"; then
  echo "::warning::android-rust-check: cargo check failed outside the app's own code, check skipped"
  printf '%s\n' "$out" | tail -n 30
  exit 0
fi
echo "GATE FAILED: the Rust code does not compile for Android (cargo check --target $target in src-tauri)."
echo "Code behind #[cfg(target_os = \"android\")] / #[cfg(mobile)] and Android-only dependencies is compiled only for"
echo "the APK: check every tauri / jni API name, signature and borrow against the exact crate versions in Cargo.lock."
printf '%s\n' "$out" | grep -vE '^\s+(Compiling|Checking|Downloaded|Downloading|Updating|Locking|Adding|Blocking) ' | tail -n 80
exit 1
