#!/usr/bin/env bash
# Runs every verification gate from agent/CLAUDE.md on a generated project.
#
# Usage:  PLATFORMS=<csv> scripts/verify-app.sh <project-dir> <log-file>
# Env:    ONLY_JEECG=1  run only the JeecgBoot gate (a revision: the other gates run when the user packages)
#         PLATFORMS  requested platforms (windows,macos,android,h5,weixin). Desktop/Android ids select the
#                    Tauri gates, h5/weixin select the uni-app gates. Unset means the three desktop/mobile ones.
# Exit 0 only when all gates pass. On failure the log holds the failing gate and its output,
# which the workflow feeds back to Claude Code for one repair attempt.
set -uo pipefail

dir="${1:?project dir}"
log="${2:?log file}"
platforms=",${PLATFORMS:-windows,macos,android},"
: > "$log"
cd "$dir" || { echo "no such directory: $dir" > "$log"; exit 1; }

want_tauri=false
want_h5=false
want_weixin=false
case "$platforms" in *,windows,*|*,macos,*|*,android,*) want_tauri=true ;; esac
case "$platforms" in *,h5,*) want_h5=true ;; esac
case "$platforms" in *,weixin,*) want_weixin=true ;; esac

missing() { echo "MISSING deliverable: $1" >> "$log"; exit 1; }
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
has_jeecg=false
for f in jeecg-boot/jeecg-boot-module/jeecg-module-*/pom.xml jeecg-boot/jeecg-module-*/pom.xml server/jeecg-module-*/pom.xml; do
  [ -f "$f" ] && has_jeecg=true
done
if [ "${ONLY_JEECG:-}" = "1" ]; then
  $has_jeecg || { echo "ALL GATES PASSED (no JeecgBoot module)" >> "$log"; exit 0; }
  out=$(bash "$here/verify-jeecg.sh" "$PWD" 2>&1); status=$?
  if [ $status -ne 0 ]; then { echo "GATE FAILED: JeecgBoot check (exit $status)"; echo "$out" | tail -c 12000; } > "$log"; exit 1; fi
  echo "ALL GATES PASSED" >> "$log"; exit 0
fi

# Deliverables that the website and the publish step rely on.
for f in app.json README.md LICENSE; do [ -f "$f" ] || missing "$f"; done
if $want_tauri; then
  for f in src-tauri/tauri.conf.json src-tauri/src/lib.rs; do [ -f "$f" ] || missing "$f"; done
fi
if $want_h5 || $want_weixin; then
  for f in uniapp/package.json uniapp/README.md uniapp/src/manifest.json uniapp/src/pages.json; do [ -f "$f" ] || missing "$f"; done
  # The AppID must stay a placeholder: the user brings their own.
  grep -q '"touristappid"' uniapp/src/manifest.json || missing "uniapp/src/manifest.json must keep mp-weixin appid \"touristappid\""
fi

# 业务系统 (APP_KIND=business): the backend and its database are deliverables too.
if [ "${APP_KIND:-}" = "business" ]; then
  [ -d server ] || ls -d jeecg-boot/jeecg-boot-module/jeecg-module-* jeecg-boot/jeecg-module-* >/dev/null 2>&1 || missing "server/ (the backend)"
  for f in docs/ARCHITECTURE.md docs/DEVELOPMENT.md docs/DEPLOYMENT.md; do [ -f "$f" ] || missing "$f"; done
  schema=false
  for f in db/*.sql server/sql/*.sql server/db/*.sql jeecg-boot/sql/*.sql jeecg-boot/db/*.sql; do [ -f "$f" ] && schema=true; done
  $schema || missing "the database schema (db/schema.sql)"
fi

# A JeecgBoot module (any app type): its Vue3 pages are the real front end and must be there.
for m in jeecg-boot/jeecg-boot-module/jeecg-module-* jeecg-boot/jeecg-module-* server/jeecg-module-*; do
  [ -d "$m" ] || continue
  ls jeecgboot-vue3/src/views/*/*List.vue >/dev/null 2>&1 || missing "jeecgboot-vue3/src/views/<module>/<Name>List.vue (JeecgBoot's own Vue3 pages)"
  ls jeecgboot-vue3/src/views/*/*.api.ts >/dev/null 2>&1 || missing "jeecgboot-vue3/src/views/<module>/<Name>.api.ts"
  ls jeecgboot-vue3/src/views/*/*.data.ts >/dev/null 2>&1 || missing "jeecgboot-vue3/src/views/<module>/<Name>.data.ts"
  ls "$m"/src/main/java/org/jeecg/modules/*/controller/*.java >/dev/null 2>&1 || missing "$m/src/main/java/org/jeecg/modules/<slug>/controller/"
done

gates=()
if $want_tauri; then
  gates+=(
    "pnpm install --no-frozen-lockfile"
    "pnpm build"
    "cd src-tauri && cargo build"
    "cd src-tauri && cargo test"
    "cd src-tauri && cargo clippy -- -D warnings"
  )
fi
if $want_h5 || $want_weixin; then
  gates+=("cd uniapp && npm install --no-audit --no-fund")
  if $want_h5; then
    gates+=("cd uniapp && npm run build:h5 && test -f dist/build/h5/index.html")
  fi
  if $want_weixin; then
    gates+=("cd uniapp && npm run build:mp-weixin && test -f dist/build/mp-weixin/app.json && test -f dist/build/mp-weixin/project.config.json")
  fi
  # Unit tests for the pure logic, when the project defines them.
  gates+=("cd uniapp && if node -e 'process.exit(require(\"./package.json\").scripts?.test ? 0 : 1)'; then npm test; fi")
fi

# A Node.js backend must install, build and pass its own tests (which must not need a running database).
if [ -f server/package.json ]; then
  gates+=(
    "cd server && npm install --no-audit --no-fund"
    "cd server && npm run build --if-present"
    "cd server && if node -e 'process.exit(require(\"./package.json\").scripts?.test ? 0 : 1)'; then npm test; fi"
  )
fi

# A JeecgBoot module: merged into the official source, compiled, SQL run, started, APIs called (verify-jeecg.sh).
if $has_jeecg; then
  gates+=("bash '$here/verify-jeecg.sh' \"\$PWD\"")
fi

for gate in ${gates[@]+"${gates[@]}"}; do
  out=$(bash -c "$gate" 2>&1)
  status=$?
  if [ $status -ne 0 ]; then
    {
      echo "GATE FAILED: $gate (exit $status)"
      echo "$out" | tail -c 12000
    } > "$log"
    exit 1
  fi
done
echo "ALL GATES PASSED" >> "$log"
exit 0
