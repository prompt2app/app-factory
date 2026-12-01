#!/usr/bin/env python3
"""零代码模式 gate: what a 敲敲云 run must leave behind (agent/NOCODE.md).

Usage: verify-nocode.py <work dir>     Env: QQY_API, QQY_TOKEN, QQY_TENANT_ID, QQY_APP_ID (set when changing an app)

Checks: app.json (name, slug, qqy_app_id), README.md, qqy/replay.sh (bash syntax, builds with --create-app, no
token / absolute path / server ids in it), and that the app exists in the user's own 组织 with at least one 工作表.
Prints one line per problem; exit 1 when there is any.
"""
import json
import os
import re
import subprocess
import sys
import urllib.request

work = sys.argv[1]
problems = []


def bad(msg):
    problems.append(msg)
    print(f"✗ {msg}")


try:
    app = json.load(open(os.path.join(work, "app.json"), encoding="utf-8"))
except (OSError, ValueError) as e:
    app = {}
    bad(f"app.json missing or not JSON ({e})")
app_id = str(app.get("qqy_app_id") or "")
if not re.fullmatch(r"[0-9]{1,30}", app_id):
    bad("app.json has no qqy_app_id (the 敲敲云 app id)")
if not str(app.get("name") or "").strip():
    bad("app.json has no name")
if not re.fullmatch(r"[a-z0-9-]{1,60}", str(app.get("slug") or "")):
    bad("app.json slug must be lowercase letters, digits and -")
want = os.environ.get("QQY_APP_ID") or ""
if want and app_id and app_id != want:
    bad(f"this run changes app {want}, but app.json says {app_id}")

if not os.path.isfile(os.path.join(work, "README.md")):
    bad("README.md missing")

replay = os.path.join(work, "qqy", "replay.sh")
if not os.path.isfile(replay):
    bad("qqy/replay.sh missing (the rebuild recipe, see NOCODE.md)")
else:
    text = open(replay, encoding="utf-8").read()
    if subprocess.run(["bash", "-n", replay], capture_output=True).returncode != 0:
        bad("qqy/replay.sh has a bash syntax error")
    if "--create-app" not in text:
        bad("qqy/replay.sh must create the app (build_app.py --create-app)")
    token = os.environ.get("QQY_TOKEN") or ""
    if (token and token in text) or re.search(r"eyJ[A-Za-z0-9_-]{10,}\.", text):
        bad("qqy/replay.sh contains a token")
    if re.search(r"(^|[\s\"'=])/(home|tmp|Users|root|runner)/", text):
        bad("qqy/replay.sh uses an absolute path")
    if app_id and app_id in text:
        bad("qqy/replay.sh hard-codes this server's app id (read APP_ID from app.json)")

if app_id and os.environ.get("QQY_API") and os.environ.get("QQY_TOKEN"):
    def get(path):
        req = urllib.request.Request(os.environ["QQY_API"] + path, headers={
            "X-Access-Token": os.environ["QQY_TOKEN"], "X-Tenant-Id": os.environ.get("QQY_TENANT_ID", "")})
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())
    try:
        r = get(f"/online/lowApp/queryById?id={app_id}")
        res = r.get("result") or {}
        if not r.get("success") or not res:
            bad(f"app {app_id} not found in 敲敲云")
        elif str(res.get("tenantId")) != os.environ.get("QQY_TENANT_ID"):
            bad(f"app {app_id} is not in the user's 组织")
        else:
            m = get(f"/online/lowAppMenu/queryMenus?lowAppId={app_id}")
            menus = json.dumps(m.get("result") or [], ensure_ascii=False)
            if '"desformCode"' not in menus and '"menuType"' not in menus and len(menus) < 20:
                bad(f"app {app_id} has no 工作表")
            print(f"✓ app {app_id}: {res.get('appName')}")
    except Exception as e:  # network trouble is reported, not fatal for the gate's own logic
        bad(f"could not check the app in 敲敲云: {e}")

if problems:
    print(f"{len(problems)} problem(s)")
    sys.exit(1)
print("✓ 零代码 gate passed")
