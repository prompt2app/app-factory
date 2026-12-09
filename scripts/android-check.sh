#!/usr/bin/env bash
# Compiles the app's own Android plugin modules (Kotlin / Java under src-tauri/**/android/) without building the app
# (no APK), after a type check of its Android-only Rust code (scripts/android-rust-check.sh).
#
# Usage:  scripts/android-check.sh <project-dir>
# Exit:   0  passed, or nothing to check (no Android module of the app's own), or the toolchain / network failed (a
#            warning: the factory's own trouble must never fail the user's change)
#         1  an Android module or the Android-only Rust code of the app does not compile; the errors are on stdout
#
# Why: the factory builds and tests on Linux and a 修改 compiles no Android code at all; a Tauri plugin's Kotlin is
# compiled first when the user packages the APK (2026-12-07: CameraPlugin.kt used an undefined `chooseLocation`, the
# Android pack failed 3 times in a row while Windows / Mac were fine).
#
# How: `tauri android init --ci` in a copy of the project (src-tauri/gen/android of the real project is never
# touched) gives the exact Gradle project the real build uses (AGP / Kotlin versions, gradle.properties). Its
# settings then include only `:tauri-android` (the tauri crate's mobile/android, as tauri-build does) and the app's
# own modules, and each module is built with assembleRelease (Kotlin, Java, manifest, resources).
# The generated project and Gradle's caches are kept (TMPDIR) for the next round: ~3 min the first time, then
# well under a minute.
#
# One check at a time (flock): a dev session warms the cache in the background while its first round may already
# want to check.
set -uo pipefail

dir="${1:?usage: android-check.sh <project-dir>}"
dir="$(cd "$dir" && pwd)"
src="$dir/src-tauri"
[ -f "$src/Cargo.toml" ] && [ -f "$src/tauri.conf.json" ] || { echo "android-check: no Tauri project, nothing to check"; exit 0; }

# First the app's Android-only Rust code (#[cfg(target_os = "android")], JNI): scripts/android-rust-check.sh, which
# returns at once for an app without any.
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# File export / save code that fails on a phone (download folders, Android paths, std::fs on a picked file):
# scripts/android-file-check.py (fast, standard library only; agent/CLAUDE.md "Android (Tauri)").
if command -v python3 >/dev/null 2>&1; then
  file_out=$(python3 "$here/android-file-check.py" "$dir" 2>&1); file_rc=$?
  printf '%s\n' "$file_out"
  [ $file_rc -eq 0 ] || exit 1
else
  echo "::warning::android-file-check: no python3, check skipped"
fi

rust_out=$(bash "$here/android-rust-check.sh" "$dir" 2>&1); rust_rc=$?
printf '%s\n' "$rust_out"
[ $rust_rc -eq 0 ] || exit 1

# The app's own Android modules: <somewhere under src-tauri>/android/build.gradle(.kts), never the generated app.
mods=()
while IFS= read -r f; do mods+=("$(dirname "$f")"); done < <(
  find "$src" \( -path "$src/gen" -o -path "$src/target" -o -name node_modules -o -name .tauri -o -name build \) -prune -o \
    -type f \( -name build.gradle.kts -o -name build.gradle \) -path '*/android/build.gradle*' -print | sort)
[ ${#mods[@]} -gt 0 ] || { echo "android-check: no Android module of the app's own, nothing to check"; exit 0; }

warn() { echo "::warning::android-check: $*, check skipped"; exit 0; }

cache="${TMPDIR:-/tmp}/p2a-android-check"
mkdir -p "$cache"
exec 9>"$cache/lock"
flock 9 2>/dev/null || true  # macOS has no flock: run unlocked

# --- toolchain: JDK 17+, Android SDK (+ platform 36), an NDK for `tauri android init`
sdk="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-}}"
[ -n "$sdk" ] || for d in /usr/local/lib/android/sdk "$HOME/Library/Android/sdk" "$HOME/Android/Sdk"; do [ -d "$d" ] && { sdk="$d"; break; }; done
[ -n "$sdk" ] && [ -d "$sdk" ] || warn "no Android SDK"
export ANDROID_HOME="$sdk" ANDROID_SDK_ROOT="$sdk"
if [ -z "${NDK_HOME:-}" ] || [ ! -d "${NDK_HOME:-}" ]; then
  NDK_HOME="${ANDROID_NDK_LATEST_HOME:-}"
  [ -n "$NDK_HOME" ] && [ -d "$NDK_HOME" ] || NDK_HOME=$(ls -d "$sdk"/ndk/* 2>/dev/null | sort -V | tail -1)
  [ -n "$NDK_HOME" ] || warn "no Android NDK"
  export NDK_HOME
fi
if [ -n "${JAVA_HOME_17_X64:-}" ] && ! java -version 2>&1 | grep -qE 'version "(1[7-9]|2[0-9])'; then
  export JAVA_HOME="$JAVA_HOME_17_X64" PATH="$JAVA_HOME_17_X64/bin:$PATH"
fi
command -v java >/dev/null 2>&1 || warn "no Java"
if [ ! -d "$sdk/platforms/android-36" ]; then
  sdkm="$sdk/cmdline-tools/latest/bin/sdkmanager"; [ -x "$sdkm" ] || sdkm=$(command -v sdkmanager || true)
  if [ -n "$sdkm" ]; then
    yes | "$sdkm" --sdk_root="$sdk" --licenses >/dev/null 2>&1 || true
    "$sdkm" --sdk_root="$sdk" --install "platforms;android-36" "build-tools;35.0.0" >/dev/null 2>&1 || true
  fi
fi

# --- the tauri crate's Android library (what tauri-build includes as :tauri-android)
tauri_android=$(cd "$src" && cargo metadata --format-version 1 2>/dev/null | python3 -c '
import json, os, sys
for p in json.load(sys.stdin)["packages"]:
    if p["name"] == "tauri":
        print(os.path.join(os.path.dirname(p["manifest_path"]), "mobile", "android")); break
' 2>/dev/null)
[ -n "$tauri_android" ] && [ -d "$tauri_android" ] || warn "the tauri crate's mobile/android not found (cargo metadata)"

# --- the generated Gradle project, made once per tauri / CLI version and kept
cli=$(node -p 'require(process.argv[1]).version' "$dir/node_modules/@tauri-apps/cli/package.json" 2>/dev/null || true)
if [ -z "$cli" ]; then
  cli=$(node -p 'const p=require(process.argv[1]);((p.devDependencies||{})["@tauri-apps/cli"]||(p.dependencies||{})["@tauri-apps/cli"]||"2").replace(/^[\^~]/,"")' "$dir/package.json" 2>/dev/null || echo 2)
fi
key=$(printf '%s|%s' "$cli" "$tauri_android" | cksum | cut -d' ' -f1)
proj="$cache/proj-$key"
gen="$proj/src-tauri/gen/android"
if [ ! -f "$gen/build.gradle.kts" ]; then
  rm -rf "$proj"; mkdir -p "$proj/src-tauri"
  cp "$dir/package.json" "$proj/" 2>/dev/null || echo '{"name":"app","version":"1.0.0"}' > "$proj/package.json"
  # init reads tauri.conf.json (identifier, product name) and Cargo.toml (lib name); the source is not compiled.
  (cd "$src" && tar cf - --exclude=./target --exclude=./gen --exclude=node_modules .) | (cd "$proj/src-tauri" && tar xf -)
  init_log="$cache/init.log"
  if [ -x "$dir/node_modules/.bin/tauri" ]; then
    (cd "$proj" && "$dir/node_modules/.bin/tauri" android init --ci) >"$init_log" 2>&1
  else
    (cd "$proj" && npx -y "@tauri-apps/cli@$cli" android init --ci) >"$init_log" 2>&1
  fi
  if [ ! -f "$gen/build.gradle.kts" ]; then
    tail -n 20 "$init_log"; rm -rf "$proj"; warn "tauri android init failed"
  fi
  rm -rf "$gen/buildSrc" "$gen/app"  # only the root project's plugin versions and properties are used
fi

# Settings: :tauri-android + the app's modules (absolute paths into the project: the current code every time).
names=()
{
  echo "rootProject.name = 'p2a-android-check'"
  echo "include ':tauri-android'"
  echo "project(':tauri-android').projectDir = new File('$tauri_android')"
  for m in "${mods[@]}"; do
    rel="${m#"$src"/}"
    name="app-$(printf '%s' "$rel" | tr -c 'A-Za-z0-9\n' '-' | sed 's/-*$//')"
    names+=("$name")
    echo "include ':$name'"
    echo "project(':$name').projectDir = new File('$m')"
  done
} > "$gen/settings.gradle"

# Same Gradle setup as the APK build (build-app.yml): Google's Maven Central mirror first (repo.maven.apache.org
# answers 429 to runner IPs) and compileSdk >= 36 for library modules.
cat > "$cache/mirror.gradle" <<'GRADLE'
def mirror = 'https://maven-central.storage-download.googleapis.com/maven2/'
beforeSettings { s -> s.pluginManagement.repositories { maven { url mirror }; gradlePluginPortal(); google() } }
allprojects { buildscript.repositories { maven { url mirror } }; repositories { maven { url mirror } } }
GRADLE
cat > "$cache/compile-sdk.gradle" <<'GRADLE'
allprojects { p ->
  p.afterEvaluate {
    if (!p.plugins.hasPlugin('com.android.library')) return
    def a = p.extensions.findByName('android')
    if (a != null && (a.compileSdk == null || a.compileSdk < 36)) a.compileSdk = 36
  }
}
GRADLE
# Build output goes to the cache, never into the user's source (src-tauri/**/android/build would land in the zip).
cat > "$cache/build-dir.gradle" <<GRADLE
allprojects { p -> p.layout.buildDirectory = new File('$cache/out', p.name) }
GRADLE
init_args=(--init-script "$cache/build-dir.gradle")
for s in mirror compile-sdk; do [ -f "$HOME/.gradle/init.d/$s.gradle" ] || init_args+=(--init-script "$cache/$s.gradle"); done

tasks=()
for n in "${names[@]}"; do tasks+=(":$n:assembleRelease"); done
cd "$gen" || warn "no generated project"
out=""
for i in 1 2; do
  # Kotlin in Gradle's own JVM: a separate Kotlin daemon ran out of memory next to the session's other builds.
  out=$(./gradlew --console=plain -q -Dorg.gradle.jvmargs=-Xmx3g -Pkotlin.compiler.execution.strategy=in-process \
    "${init_args[@]}" "${tasks[@]}" 2>&1); rc=$?
  [ $rc -eq 0 ] && break
  # Network trouble: once more. A compile error fails the same way again, so it is not retried.
  printf '%s\n' "$out" | grep -qE 'Could not (resolve|download|GET|HEAD)|status code (429|5[0-9][0-9])|timed out|Connection reset' || break
  sleep 20
done
if [ $rc -eq 0 ]; then
  echo "android-check: passed (${#names[@]} module(s): ${names[*]})"
  exit 0
fi

# Only problems in the app's own files fail the change: Kotlin / Java errors, manifest / resource errors, kapt,
# or a dependency that does not exist ("Could not find group:artifact:version" is a 404, not the network).
errs=$(printf '%s\n' "$out" | grep -E "^e: (file://)?$src/|$src/.*(error|ERROR)|^ERROR:.*$src/|kapt|Could not find [A-Za-z0-9_.-]+:[A-Za-z0-9_.-]+:" || true)
if [ -z "$errs" ]; then
  echo "::warning::android-check: gradle failed outside the app's own code, check skipped"
  printf '%s\n' "$out" | tail -n 30
  exit 0
fi
echo "GATE FAILED: the app's Android plugin code does not compile (the APK build would fail when the user packages)."
echo "Fix the Kotlin / Java / Gradle files under src-tauri/**/android/: every name used must be defined or imported,"
echo "and every method must exist in the exact library version declared. Do not use kapt / KSP / Room."
printf '%s\n' "$out" | grep -vE '^\s*$|^> Task |^w: ' | sed "s#file://##; s#$src/#src-tauri/#g" | head -n 80
exit 1
