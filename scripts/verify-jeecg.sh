#!/usr/bin/env bash
# The JeecgBoot gate (agent/skills/jeecgboot/SKILL.md): runs only when the project has a jeecg-module-*/pom.xml.
#
# Usage:  scripts/verify-jeecg.sh <project dir>        (prints what failed; exit 1 on any failure)
# Env:    JEECG_REF   the official JeecgBoot source (jeecg-boot/ + jeecgboot-vue3/); fetched by scripts/jeecg-ref.sh
#                     into ../jeecgboot-ref when unset
#         JEECG_RUNTIME=0  skip the database / start-up part (static check + compile only)
#         JEECG_DB_PORT / JEECG_REDIS_PORT / JEECG_APP_PORT  local ports (default 3306 / 6379 / 8080)
#
#   1. static check (scripts/jeecg-check.py): menus <-> pages <-> permission codes, admin grants, pom coordinates
#   2. merge the module, as written, into a copy of the official source (jeecg-full.py --strict) and package it
#      with Maven (jeecg-system-start, so the module is compiled with everything it needs)
#   3. MySQL 8 + Redis in Docker: the official jeecgboot-mysql-5.7.sql, then the project's SQL files in name order
#   4. start the backend, log in as admin (/sys/mLogin), check the module's top menu is in admin's menu and call
#      GET <controller>/list for every controller of the module: each must answer success
set -uo pipefail

proj="$(cd "${1:?project dir}" && pwd)"
here="$(cd "$(dirname "$0")" && pwd)"
has=false
for f in "$proj"/jeecg-boot/jeecg-boot-module/jeecg-module-*/pom.xml "$proj"/jeecg-boot/jeecg-module-*/pom.xml "$proj"/server/jeecg-module-*/pom.xml; do
  [ -f "$f" ] && has=true
done
$has || { echo "no JeecgBoot module: nothing to check"; exit 0; }

fail() { echo "JEECGBOOT CHECK FAILED: $1"; [ -n "${2:-}" ] && tail -c "${3:-6000}" "$2"; cleanup; exit 1; }
tmp=$(mktemp -d)
cid_db=""; cid_redis=""; app_pid=""
cleanup() {
  [ -n "$app_pid" ] && kill "$app_pid" 2>/dev/null
  [ -n "$cid_db" ] && docker rm -f "$cid_db" >/dev/null 2>&1
  [ -n "$cid_redis" ] && docker rm -f "$cid_redis" >/dev/null 2>&1
  rm -rf "$tmp"
}

echo "== 1/4 static check"
python3 "$here/jeecg-check.py" "$proj" > "$tmp/static.log" 2>&1 || fail "the module does not follow the jeecgboot skill rules:" "$tmp/static.log"
cat "$tmp/static.log"

ref="${JEECG_REF:-$proj/../jeecgboot-ref}"
[ -f "$ref/jeecg-boot/pom.xml" ] || bash "$here/jeecg-ref.sh" "$ref" >/dev/null || fail "could not fetch the official JeecgBoot source (infrastructure, not the app)"

echo "== 2/4 merge into the official source and package"
python3 "$here/jeecg-full.py" --strict "$proj" "$ref" "$tmp/out" > "$tmp/merge.log" 2>&1 || fail "merging the module into JeecgBoot failed:" "$tmp/merge.log"
tree=$(ls -d "$tmp"/out/*-jeecgboot | head -1)
export JAVA_HOME="${JAVA_HOME_17_X64:-${JAVA_HOME:-}}"
[ -n "$JAVA_HOME" ] && export PATH="$JAVA_HOME/bin:$PATH"
( cd "$tree/jeecg-boot" && mvn -B -q -DskipTests -pl jeecg-module-system/jeecg-system-start -am package ) > "$tmp/mvn.log" 2>&1 \
  || { grep -E '^\[ERROR\]' "$tmp/mvn.log" | grep -v -E 'Help 1|re-run|Re-run|full stack|For more information|After correcting|resume the build|^\[ERROR\] *$' \
         | sed -E "s#$tree/##g" | head -60 > "$tmp/mvn-errors.log"; fail "the backend does not compile inside JeecgBoot 3.9.6:" "$tmp/mvn-errors.log"; }
jar=$(ls "$tree"/jeecg-boot/jeecg-module-system/jeecg-system-start/target/jeecg-system-start-*.jar 2>/dev/null | head -1)
[ -f "$jar" ] || fail "Maven did not produce jeecg-system-start.jar"

if [ "${JEECG_RUNTIME:-1}" = "0" ] || ! command -v docker >/dev/null 2>&1; then
  echo "== runtime part skipped (JEECG_RUNTIME=0 or no Docker)"; cleanup; echo "JEECGBOOT CHECK PASSED (static + compile)"; exit 0
fi

echo "== 3/4 database"
# Containers of an earlier run of this gate that did not clean up (killed) would hold the ports.
old=$(docker ps -aq --filter label=p2a-jeecg-gate 2>/dev/null); [ -n "$old" ] && docker rm -f $old >/dev/null 2>&1
dbp="${JEECG_DB_PORT:-3306}"; rp="${JEECG_REDIS_PORT:-6379}"; ap="${JEECG_APP_PORT:-8080}"
for port in "$dbp" "$rp" "$ap"; do
  if (exec 3<>"/dev/tcp/127.0.0.1/$port") 2>/dev/null; then fail "port $port is already in use on this machine (infrastructure, not the app)"; fi
done
cid_db=$(docker run -d --rm --label p2a-jeecg-gate -e MYSQL_ROOT_PASSWORD=root -e TZ=Asia/Shanghai -p "127.0.0.1:$dbp:3306" mysql:8.0 \
  --character-set-server=utf8mb4 --collation-server=utf8mb4_general_ci --lower_case_table_names=1 --max_allowed_packet=128M) \
  || fail "could not start MySQL (infrastructure, not the app)"
cid_redis=$(docker run -d --rm --label p2a-jeecg-gate -p "127.0.0.1:$rp:6379" redis:7-alpine) || fail "could not start Redis (infrastructure, not the app)"
# The image first runs a temporary server without networking for its init, then restarts: only a TCP ping means
# the real server is up.
db_up=false
for i in $(seq 1 120); do
  if docker exec "$cid_db" mysqladmin ping -h127.0.0.1 --protocol=TCP -uroot -proot --silent >/dev/null 2>&1; then db_up=true; break; fi
  sleep 2
done
$db_up || { docker logs "$cid_db" 2>&1 | tail -30 > "$tmp/db.log"; fail "MySQL did not start (infrastructure, not the app):" "$tmp/db.log"; }
loaded=false
for i in 1 2 3; do
  if docker exec -i "$cid_db" mysql -h127.0.0.1 --protocol=TCP -uroot -proot < "$tree/jeecg-boot/db/jeecgboot-mysql-5.7.sql" > "$tmp/sql-base.log" 2>&1; then loaded=true; break; fi
  sleep 5
done
$loaded || fail "loading the official JeecgBoot database failed (infrastructure, not the app):" "$tmp/sql-base.log"
: > "$tmp/sql.log"
while IFS= read -r f; do
  echo "-- $f" >> "$tmp/sql.log"
  { echo 'SET NAMES utf8mb4;'; cat "$f"; } | docker exec -i "$cid_db" mysql -h127.0.0.1 --protocol=TCP -uroot -proot --default-character-set=utf8mb4 jeecg-boot >> "$tmp/sql.log" 2>&1 \
    || { grep -v "Using a password" "$tmp/sql.log" | sed -E "s#$proj/##g" > "$tmp/sql-err.log"; fail "the SQL file ${f#$proj/} fails on a fresh JeecgBoot 3.9.6 database:" "$tmp/sql-err.log"; }
done < <(find "$proj" -name '*.sql' -not -path '*/node_modules/*' -not -path '*/uniapp/*' -not -path '*/jeecgboot-ref/*' -not -path '*/target/*' \
           | awk -F/ '{print $NF"\t"$0}' | sort | cut -f2)

echo "== 4/4 start the backend and call the module's APIs"
( cd "$tmp" && exec java -Xmx1536m -jar "$jar" --spring.profiles.active=dev --server.port="$ap" \
    --spring.datasource.dynamic.datasource.master.url="jdbc:mysql://127.0.0.1:$dbp/jeecg-boot?characterEncoding=UTF-8&useUnicode=true&useSSL=false&tinyInt1isBit=false&allowPublicKeyRetrieval=true&serverTimezone=Asia/Shanghai" \
    --spring.data.redis.port="$rp" > "$tmp/app.log" 2>&1 ) & app_pid=$!
started=false
for i in $(seq 1 120); do
  if grep -q "Started JeecgSystemApplication" "$tmp/app.log" 2>/dev/null; then started=true; break; fi
  kill -0 "$app_pid" 2>/dev/null || break
  sleep 2
done
$started || { grep -E "ERROR|Exception|Caused by|APPLICATION FAILED" "$tmp/app.log" | head -40 > "$tmp/app-err.log"; fail "the backend did not start with the module:" "$tmp/app-err.log"; }
python3 "$here/jeecg-smoke.py" "$proj" "http://127.0.0.1:$ap/jeecg-boot" > "$tmp/smoke.log" 2>&1 \
  || { cat "$tmp/smoke.log" > "$tmp/smoke-err.log"; grep -E "ERROR|Exception" "$tmp/app.log" | tail -20 >> "$tmp/smoke-err.log"; fail "the module's APIs do not work:" "$tmp/smoke-err.log"; }
cat "$tmp/smoke.log"
cleanup
echo "JEECGBOOT CHECK PASSED"
