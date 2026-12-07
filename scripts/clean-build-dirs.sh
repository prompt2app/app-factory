#!/usr/bin/env bash
# Removes Gradle / CMake build output from an app folder: <module>/build next to a build.gradle(.kts), and every
# .gradle, .cxx, .externalNativeBuild folder (src-tauri/target, gen and node_modules are removed elsewhere).
# Used before the source zip is made and after it is unpacked for 打包: an extra Gradle module of the app (e.g. a
# Rust JNI engine built by a Gradle Exec task) keeps its cargo / CMake cache in <module>/build; a cache made on
# another machine breaks the next build there ("ninja: error: loading 'CMakeFiles/rules.ninja'", 2026-12-07 dashlink).
set -euo pipefail
dir=${1:?usage: clean-build-dirs.sh <app dir>}
[ -d "$dir" ] || exit 0
find "$dir" -type d \( -name node_modules -o -name target \) -prune -o \
  -type d \( -name .gradle -o -name .cxx -o -name .externalNativeBuild \) -print -prune 2>/dev/null |
  while IFS= read -r d; do rm -rf -- "$d"; done
find "$dir" -type d \( -name node_modules -o -name target \) -prune -o \
  -type f \( -name build.gradle -o -name build.gradle.kts \) -print 2>/dev/null |
  while IFS= read -r f; do
    b="$(dirname -- "$f")/build"
    if [ -d "$b" ]; then rm -rf -- "$b"; fi
  done
exit 0
